"""Configuration for local operation. Do not bind this app to a public interface."""

import os
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    demo_dir: Path
    max_upload_bytes: int
    max_voxels: int
    allowed_origins: frozenset[str]


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("CT_DATA_DIR", ROOT / "data")).expanduser().resolve()
    max_upload_bytes = int(os.environ.get("CT_MAX_UPLOAD_BYTES", str(512 * 1024 * 1024)))
    max_voxels = int(os.environ.get("CT_MAX_VOXELS", "100000000"))
    if max_upload_bytes <= 0 or max_voxels <= 0:
        raise ValueError("CT_MAX_UPLOAD_BYTES and CT_MAX_VOXELS must be positive")
    origins = frozenset(
        part.strip()
        for part in os.environ.get(
            "CT_ALLOWED_ORIGINS",
            "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://localhost:5173",
        ).split(",")
        if part.strip()
    )
    demo_dir = Path(os.environ.get("CT_DEMO_DIR", ROOT / "data" / "demo")).expanduser().resolve()
    return Settings(data_dir, demo_dir, max_upload_bytes, max_voxels, origins)


settings = load_settings()
