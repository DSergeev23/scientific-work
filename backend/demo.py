"""Read-only demo outputs. No inference, calibration, or history writes."""

import json
from functools import lru_cache
from io import BytesIO
from typing import Literal

import nibabel as nib
import numpy as np
from fastapi import APIRouter
from fastapi.responses import FileResponse, Response
from PIL import Image

from .config import settings
from .errors import AppError
from .imaging import display_window, render_mask, render_slice
from .surfaces import mask_surface

router = APIRouter(prefix="/api/demo/cases")
Layer = Literal["ct", "pancreas", "lesion", "probability"]
CASES = {
    "PanTS_00000003": "Выделенная область",
    "PanTS_00000001": "Пустая маска поражения",
    "PanTS_00000018": "Известное ложное срабатывание",
    "PanTS_00000224": "Известный пропуск",
}
FILES = {
    "ct": "ct.nii.gz", "pancreas": "predictions/pancreas.nii.gz",
    "lesion": "predictions/pancreatic_lesion.nii.gz",
    "probability": "predictions_raw/pancreatic_lesion.nii.gz",
}


def case_folder(case_id: str):
    if case_id not in CASES:
        raise AppError("DEMO_NOT_FOUND", "Демонстрационное исследование не найдено.", 404)
    folder = settings.demo_dir / "cases" / case_id
    if not (folder / "case.json").is_file() or not all((folder / p).is_file() for p in FILES.values()):
        raise AppError("DEMO_MISSING", "Демо-данные недоступны. Подключите набор демонстрационных исследований.", 404)
    return folder


@lru_cache(maxsize=4)
def case_info(root: str, case_id: str):
    # The installed demo bundle is immutable for the lifetime of the server.
    folder = case_folder(case_id)
    meta = json.loads((folder / "case.json").read_text())
    ct = nib.as_closest_canonical(nib.load(folder / "ct.nii.gz"))
    for path in FILES.values():
        img = nib.as_closest_canonical(nib.load(folder / path))
        if img.shape != ct.shape or not np.allclose(img.affine, ct.affine, atol=1e-3):
            raise AppError("DEMO_ALIGNMENT", "Геометрия демо-масок не совпадает с КТ. Восстановите набор данных.", 422)
    probability = np.asarray(nib.as_closest_canonical(nib.load(folder / FILES["probability"])).dataobj)
    if not np.isfinite(probability).all() or np.any((probability < 0) | (probability > 1)):
        raise AppError("DEMO_PROBABILITY", "Карта вероятности содержит некорректные значения.", 422)
    initial_slice = int(np.unravel_index(probability.argmax(), probability.shape)[2])
    return {
        "id": case_id, "phase": {"Venous": "venous", "Arterial": "arterial", "Non-contrast": "noncontrast"}.get(meta["ct_phase"], "unknown"),
        "slices": ct.shape[2], "width": ct.shape[0], "height": ct.shape[1],
        "initial_slice": initial_slice, "scenario": CASES[case_id],
        "model": "MedFormerPanTS", "mode": "Заранее рассчитанный результат",
        "lesion_volume_mm3": meta["lesion"]["predicted_volume_mm3"],
        "lesion_voxels": meta["lesion"]["predicted_voxels"],
        "max_probability": float(probability.max()),
    }


@router.get("")
def demo_cases():
    items = []
    for case_id in CASES:
        if (settings.demo_dir / "cases" / case_id / "case.json").is_file():
            case_folder(case_id)
            items.append(case_info(str(settings.demo_dir), case_id))
    return items


@lru_cache(maxsize=96)
def render_demo(root: str, case_id: str, layer: Layer, index: int, window: tuple[float, float] = (-200, 300)) -> bytes:
    folder = case_folder(case_id)
    path = folder / FILES[layer]
    if layer == "ct":
        return render_slice(path, index, window)
    if layer in ("pancreas", "lesion"):
        return render_mask(path, index, (60, 200, 160) if layer == "pancreas" else (225, 100, 220))
    image = nib.as_closest_canonical(nib.load(path))
    if not 0 <= index < image.shape[2]:
        raise AppError("SLICE_OUT_OF_RANGE", "Срез с таким номером не существует.", 404)
    values = np.rot90(np.asarray(image.dataobj[:, :, index], dtype=np.float32))
    if not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
        raise AppError("DEMO_PROBABILITY", "Карта вероятности содержит некорректные значения.", 422)
    # Continuous scale, not a thresholded decision: zero is transparent.
    rgba = np.zeros((*values.shape, 4), dtype=np.uint8)
    rgba[..., 0] = (32 + 223 * values).astype(np.uint8)
    rgba[..., 1] = (80 + 150 * values).astype(np.uint8)
    rgba[..., 2] = (255 - 215 * values).astype(np.uint8)
    rgba[..., 3] = (255 * values).astype(np.uint8)
    output = BytesIO()
    Image.fromarray(rgba).save(output, format="PNG")
    return output.getvalue()


@router.get("/{case_id}/slices/{index}")
def demo_slice(case_id: str, index: int, layer: Layer = "ct", window_level: float | None = None, window_width: float | None = None):
    case_folder(case_id)
    window = display_window((-200, 300), window_level, window_width)
    return Response(render_demo(str(settings.demo_dir), case_id, layer, index, window if layer == "ct" else (-200, 300)), media_type="image/png")


@router.get("/{case_id}/surfaces/{layer}")
def demo_surface(case_id: str, layer: Literal["pancreas", "lesion"]):
    return mask_surface(case_folder(case_id) / FILES[layer])


@router.get("/{case_id}/files/{layer}")
def demo_download(case_id: str, layer: Layer):
    folder = case_folder(case_id)
    return FileResponse(folder / FILES[layer], media_type="application/gzip", filename=f"{case_id}-{layer}.nii.gz")
