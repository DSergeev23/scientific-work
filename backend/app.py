"""Local API and built Vue site. Analysis is performed by a separate module."""

import json
import logging
import shutil
import time
from starlette.concurrency import run_in_threadpool
from .dicom import convert_series
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal

from .config import ROOT, settings
from .demo import router as demo_router
from .surfaces import mask_surface
from .errors import AppError
from .imaging import display_window, inspect_volume, render_mask, render_slice, validate_masks
from .storage import (
    claim_run, complete_run, create_run, create_study, fail_run, get_run, get_study,
    init_db, list_studies, study_dir, study_file, waiting_runs,
)


logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("ct-workspace")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="CT Workspace API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def request_guard(request: Request, call_next):
    request_id = uuid4().hex[:12]
    started = time.monotonic()
    origin = request.headers.get("origin")
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        if origin and origin not in settings.allowed_origins:
            return JSONResponse({"code": "ORIGIN_DENIED", "detail": "Источник запроса не разрешён."}, status_code=403)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(json.dumps({"event": "request_failed", "request_id": request_id, "path": request.url.path}))
        raise
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    logger.info(json.dumps({
        "event": "request", "request_id": request_id, "method": request.method,
        "path": request.url.path, "status": response.status_code,
        "duration_ms": round((time.monotonic() - started) * 1000),
    }))
    return response


@app.exception_handler(AppError)
async def app_error(_: Request, error: AppError):
    return JSONResponse({"code": error.code, "detail": error.detail}, status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, error: RequestValidationError):
    return JSONResponse({"code": "INVALID_REQUEST", "detail": "Проверьте параметры запроса."}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    logger.exception(json.dumps({"event": "unexpected_error", "path": request.url.path}))
    return JSONResponse({"code": "INTERNAL_ERROR", "detail": "Внутренняя ошибка сервера. Повторите действие или обратитесь к разработчику."}, status_code=500)


async def save_upload(upload: UploadFile, destination: Path) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    size = 0
    try:
        with destination.open("wb") as output:
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise AppError("FILE_TOO_LARGE", "Файл превышает допустимый размер загрузки.", 413)
                output.write(chunk)
        destination.chmod(0o600)
        if not size:
            raise AppError("EMPTY_FILE", "Файл пуст. Выберите другое исследование.", 422)
        return size
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/studies")
def studies():
    return list_studies()


@app.post("/api/studies", status_code=201)
async def upload_study(file: UploadFile | None = File(None), files: list[UploadFile] | None = File(None)):
    uploads = ([file] if file else []) + (files or [])
    study_id = str(uuid4())
    destination = study_file(study_id)
    temporary = study_dir(study_id) / "dicom"
    try:
        if not uploads or len(uploads) > 1000:
            raise AppError("INVALID_FILE_COUNT", "Выберите один .nii.gz или до 1000 файлов одной DICOM-серии.", 422)
        if any((u.filename or "").lower().endswith((".png", ".jpg", ".jpeg", ".webp")) for u in uploads):
            raise AppError("UNSUPPORTED_FORMAT", "Для 3D нужен .nii.gz или пространственная КТ-серия DICOM. PNG и JPG не содержат геометрию объёма.", 415)
        nifti = [u for u in uploads if (u.filename or "").lower().endswith(".nii.gz")]
        if nifti:
            if len(uploads) != 1:
                raise AppError("MIXED_FORMATS", "Загружайте один .nii.gz или одну DICOM-серию за раз.", 422)
            filename = (nifti[0].filename or "").replace("\\", "/").split("/")[-1]
            if len(filename) > 255:
                raise AppError("INVALID_FILENAME", "Имя файла слишком длинное.", 422)
            size = await save_upload(nifti[0], destination)
        else:
            size = 0
            paths = []
            for index, upload in enumerate(uploads):
                path = temporary / str(index)
                size += await save_upload(upload, path)
                if size > settings.max_upload_bytes:
                    raise AppError("FILE_TOO_LARGE", "Общий размер DICOM-серии превышает лимит загрузки.", 413)
                paths.append(path)
            await run_in_threadpool(convert_series, paths, destination)
            destination.chmod(0o600)
            size = destination.stat().st_size
            filename = "dicom-volume.nii.gz"
        shape, window = await run_in_threadpool(inspect_volume, destination)
        return create_study(study_id, filename, size, shape, window)
    except Exception:
        shutil.rmtree(study_dir(study_id), ignore_errors=True)
        raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
        for upload in uploads:
            await upload.close()


@app.get("/api/studies/{study_id}")
def study_detail(study_id: str):
    return get_study(study_id)


@app.get("/api/studies/{study_id}/file")
def study_download(study_id: str):
    study = get_study(study_id)
    return FileResponse(study_file(study_id), media_type="application/gzip", filename=study["filename"])


@app.get("/api/studies/{study_id}/slices/{index}")
def slice_png(study_id: str, index: int, window_level: float | None = None, window_width: float | None = None):
    study = get_study(study_id)
    window = display_window((study["window_low"], study["window_high"]), window_level, window_width)
    data = render_slice(study_file(study_id), index, window)
    return Response(data, media_type="image/png")


class RunRequest(BaseModel):
    phase: Literal["venous", "arterial", "noncontrast", "unknown"]


@app.post("/api/studies/{study_id}/runs", status_code=201)
def start_run(study_id: str, body: RunRequest):
    return create_run(str(uuid4()), study_id, body.phase)


@app.get("/api/runs/waiting")
def pending_runs():
    return waiting_runs()


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str):
    return get_run(run_id)


@app.post("/api/runs/{run_id}/claim")
def take_run(run_id: str):
    get_run(run_id)
    return claim_run(run_id)


class RunFailure(BaseModel):
    detail: str = Field(min_length=1, max_length=400)


@app.post("/api/runs/{run_id}/fail")
def report_failure(run_id: str, body: RunFailure):
    get_run(run_id)
    return fail_run(run_id, body.detail)


@app.post("/api/runs/{run_id}/result")
async def import_result(
    run_id: str,
    high_mask: UploadFile = File(...),
    review_mask: UploadFile = File(...),
    mode: str = Form(min_length=1, max_length=100),
):
    run = get_run(run_id)
    if run["status"] not in ("waiting", "processing"):
        raise AppError("RUN_NOT_WAITING", "Этот запуск уже завершён.", 409)
    volume = study_file(run["study_id"])
    folder = study_dir(run["study_id"]) / "runs" / run_id
    upload_id = uuid4().hex
    temporary_high = folder / f"high.{upload_id}.upload.nii.gz"
    temporary_review = folder / f"review.{upload_id}.upload.nii.gz"
    try:
        await save_upload(high_mask, temporary_high)
        await save_upload(review_mask, temporary_review)
        has_areas = validate_masks(volume, temporary_high, temporary_review)
        return complete_run(run_id, mode, temporary_high, temporary_review, has_areas)
    finally:
        temporary_high.unlink(missing_ok=True)
        temporary_review.unlink(missing_ok=True)


@app.get("/api/runs/{run_id}/masks/{layer}/{index}")
def mask_png(run_id: str, layer: Literal["high", "review"], index: int):
    path = result_mask_path(run_id, layer)
    color = (235, 67, 55) if layer == "high" else (249, 191, 55)
    return Response(render_mask(path, index, color), media_type="image/png")


def result_mask_path(run_id: str, layer: Literal["high", "review"]) -> Path:
    run = get_run(run_id)
    if run["status"] != "complete":
        raise AppError("RESULT_NOT_READY", "Результат ещё не готов.", 409)
    path = study_dir(run["study_id"]) / "runs" / run_id / f"{layer}.nii.gz"
    if not path.exists():
        raise AppError("RESULT_MISSING", "Файл результата отсутствует.", 404)
    return path


@app.get("/api/runs/{run_id}/files/{layer}")
def download_mask(run_id: str, layer: Literal["high", "review"]):
    path = result_mask_path(run_id, layer)
    return FileResponse(path, media_type="application/gzip", filename=f"mask-{layer}-{run_id}.nii.gz")


@app.get("/api/runs/{run_id}/surfaces/{layer}")
def result_surface(run_id: str, layer: Literal["high", "review"]):
    return mask_surface(result_mask_path(run_id, layer))


app.include_router(demo_router)

dist = ROOT / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="site")
