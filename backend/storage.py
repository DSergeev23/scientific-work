"""Small SQLite repository for studies and immutable analysis runs."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .config import settings
from .errors import AppError


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(settings.data_dir / "studies.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with connection() as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise RuntimeError(f"Unsupported database schema version: {version}")
        if version == 0:
            db.executescript("""
                CREATE TABLE studies (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    slices INTEGER NOT NULL,
                    window_low REAL NOT NULL,
                    window_high REAL NOT NULL
                );
                CREATE TABLE runs (
                    id TEXT PRIMARY KEY,
                    study_id TEXT NOT NULL REFERENCES studies(id),
                    phase TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    mode TEXT,
                    error TEXT,
                    high_mask TEXT,
                    review_mask TEXT,
                    has_areas INTEGER
                );
                CREATE INDEX runs_study_created ON runs(study_id, created_at DESC);
                PRAGMA user_version=1;
            """)


def study_dir(study_id: str) -> Path:
    return settings.data_dir / "studies" / study_id


def study_file(study_id: str) -> Path:
    return study_dir(study_id) / "input.nii.gz"


def create_study(study_id: str, filename: str, size_bytes: int, shape: tuple[int, int, int], window: tuple[float, float]) -> dict:
    with connection() as db:
        db.execute(
            "INSERT INTO studies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (study_id, filename, now(), size_bytes, *shape, *window),
        )
    return get_study(study_id)


def _study(row: sqlite3.Row) -> dict:
    return dict(row)


def _run(row: sqlite3.Row) -> dict:
    result = dict(row)
    high_mask = result.pop("high_mask")
    review_mask = result.pop("review_mask")
    result["has_result"] = bool(high_mask and review_mask)
    result["has_areas"] = bool(result["has_areas"]) if result["has_areas"] is not None else None
    result["requested_adapter_phase"] = None if result["phase"] == "unknown" else result["phase"]
    return result


def list_studies() -> list[dict]:
    with connection() as db:
        rows = db.execute("SELECT id, created_at FROM studies ORDER BY created_at DESC").fetchall()
        return [{**_study(row), "latest_run": latest_run(row["id"], db)} for row in rows]


def latest_run(study_id: str, db: sqlite3.Connection) -> dict | None:
    row = db.execute("SELECT * FROM runs WHERE study_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1", (study_id,)).fetchone()
    return _run(row) if row else None


def get_study(study_id: str) -> dict:
    with connection() as db:
        row = db.execute("SELECT * FROM studies WHERE id=?", (study_id,)).fetchone()
        if not row:
            raise AppError("STUDY_NOT_FOUND", "Исследование не найдено.", 404)
        runs = [_run(run) for run in db.execute("SELECT * FROM runs WHERE study_id=? ORDER BY created_at DESC, rowid DESC", (study_id,))]
        return {**_study(row), "runs": runs, "latest_run": runs[0] if runs else None}


def get_run(run_id: str) -> dict:
    with connection() as db:
        row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise AppError("RUN_NOT_FOUND", "Запуск анализа не найден.", 404)
        return _run(row)


def create_run(run_id: str, study_id: str, phase: str) -> dict:
    get_study(study_id)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT * FROM runs WHERE study_id=? AND status IN ('waiting','processing') ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (study_id,),
        ).fetchone()
        if existing:
            if existing["phase"] == phase:
                return _run(existing)
            raise AppError(
                "ANALYSIS_ACTIVE",
                "Для этого КТ уже выполняется анализ другой фазы. Дождитесь его завершения и запустите новый анализ.",
                409,
            )
        db.execute(
            "INSERT INTO runs (id, study_id, phase, status, created_at) VALUES (?, ?, ?, 'waiting', ?)",
            (run_id, study_id, phase, now()),
        )
    return get_run(run_id)


def claim_run(run_id: str) -> dict:
    with connection() as db:
        cursor = db.execute("UPDATE runs SET status='processing' WHERE id=? AND status='waiting'", (run_id,))
        if cursor.rowcount != 1:
            raise AppError("RUN_NOT_WAITING", "Этот запуск уже взят в обработку или завершён.", 409)
    return get_run(run_id)


def complete_run(run_id: str, mode: str, temporary_high: Path, temporary_review: Path, has_areas: bool) -> dict:
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT study_id, status FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row or row["status"] not in ("waiting", "processing"):
            raise AppError("RUN_NOT_WAITING", "Этот запуск уже завершён или недоступен для результата.", 409)
        folder = study_dir(row["study_id"]) / "runs" / run_id
        high_mask = folder / "high.nii.gz"
        review_mask = folder / "review.nii.gz"
        os.replace(temporary_high, high_mask)
        os.replace(temporary_review, review_mask)
        db.execute(
            "UPDATE runs SET status='complete', completed_at=?, mode=?, error=NULL, high_mask=?, review_mask=?, has_areas=? WHERE id=?",
            (now(), mode, str(high_mask), str(review_mask), int(has_areas), run_id),
        )
    return get_run(run_id)


def fail_run(run_id: str, detail: str) -> dict:
    with connection() as db:
        cursor = db.execute(
            "UPDATE runs SET status='error', error=? WHERE id=? AND status IN ('waiting','processing')",
            (detail, run_id),
        )
        if cursor.rowcount != 1:
            raise AppError("RUN_NOT_WAITING", "Этот запуск уже завершён.", 409)
    return get_run(run_id)


def waiting_runs() -> list[dict]:
    with connection() as db:
        return [_run(row) for row in db.execute("SELECT * FROM runs WHERE status='waiting' ORDER BY created_at ASC")]
