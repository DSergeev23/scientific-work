"""Display-only surfaces from immutable binary masks, in NIfTI RAS millimetres."""

from functools import lru_cache
from pathlib import Path

import nibabel as nib
import numpy as np
from skimage.measure import marching_cubes


def mask_surface(path: Path) -> dict:
    return _mask_surface(str(path.resolve()), path.stat().st_mtime_ns)


@lru_cache(maxsize=12)
def _mask_surface(path: str, modified: int) -> dict:
    image = nib.load(path)
    data = np.asarray(image.dataobj) > 0
    occupied = np.nonzero(data)
    if not occupied[0].size:
        return {"vertices": [], "faces": [], "space": "RAS", "units": "mm", "empty": True}
    low = np.array([axis.min() for axis in occupied])
    high = np.array([axis.max() + 1 for axis in occupied])
    crop = data[tuple(slice(int(a), int(b)) for a, b in zip(low, high))]
    # Padding closes surfaces at image edges. No smoothing or mask changes.
    padded = np.pad(crop, 1).astype(np.uint8)
    vertices, faces, _, _ = marching_cubes(padded, level=.5, allow_degenerate=False)
    vertices = nib.affines.apply_affine(image.affine, vertices + low - 1)
    if np.linalg.det(image.affine[:3, :3]) < 0:
        faces = faces[:, ::-1]
    return {"vertices": vertices.ravel().tolist(), "faces": faces.ravel().tolist(), "space": "RAS", "units": "mm", "empty": False}
