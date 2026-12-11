"""NIfTI validation and aligned 2D PNG rendering for the browser viewer."""

import gzip
from io import BytesIO
import math
from pathlib import Path

import nibabel as nib
import numpy as np
from PIL import Image

from .config import settings
from .errors import AppError


def inspect_volume(path: Path) -> tuple[tuple[int, int, int], tuple[float, float]]:
    decoded_bytes = 0
    try:
        with gzip.open(path, "rb") as stream:
            while chunk := stream.read(1024 * 1024):
                decoded_bytes += len(chunk)
                if decoded_bytes > settings.max_voxels * 8 + 16 * 1024 * 1024:
                    raise AppError("VOLUME_TOO_LARGE", "Распакованный объём слишком велик для локального просмотра.", 413)
        image = nib.load(str(path))
        if not isinstance(image, (nib.Nifti1Image, nib.Nifti2Image)) or len(image.shape) != 3:
            raise AppError("NOT_3D_NIFTI", "Нужен трёхмерный том NIfTI в файле .nii.gz.", 422)
        canonical = nib.as_closest_canonical(image)
        shape = tuple(int(value) for value in canonical.shape)
        if min(shape) < 2 or int(np.prod(shape)) > settings.max_voxels:
            raise AppError("INVALID_VOLUME_SHAPE", "Размеры КТ не подходят для просмотра.", 422)
        if not np.isfinite(image.affine).all():
            raise AppError("INVALID_AFFINE", "Не удалось прочитать ориентацию КТ.", 422)
        strides = tuple(max(1, side // 64) for side in shape)
        sample = np.asarray(canonical.dataobj[::strides[0], ::strides[1], ::strides[2]], dtype=np.float32)
        finite = sample[np.isfinite(sample)]
        if finite.size == 0:
            raise AppError("EMPTY_VOLUME", "В КТ нет доступных значений для просмотра.", 422)
        low, high = (float(value) for value in np.percentile(finite, [1, 99]))
        if high <= low:
            high = low + 1.0
        return shape, (low, high)
    except AppError:
        raise
    except (OSError, EOFError, ValueError, TypeError, nib.filebasedimages.ImageFileError) as exc:
        raise AppError("UNREADABLE_NIFTI", "Файл .nii.gz повреждён или не содержит читаемое КТ.", 422) from exc


def validate_masks(volume_path: Path, high_path: Path, review_path: Path) -> bool:
    try:
        source = nib.load(str(volume_path))
        high = nib.load(str(high_path))
        review = nib.load(str(review_path))
        for mask in (high, review):
            if len(mask.shape) != 3 or mask.shape != source.shape or not np.allclose(mask.affine, source.affine, atol=1e-3):
                raise AppError("MASK_ALIGNMENT", "Размеры или координаты маски не совпадают с исходным КТ.", 422)
        high_data = np.asarray(high.dataobj)
        review_data = np.asarray(review.dataobj)
        if not np.isin(high_data, [0, 1]).all() or not np.isin(review_data, [0, 1]).all():
            raise AppError("MASK_VALUES", "Ожидаются бинарные маски со значениями 0 и 1.", 422)
        if np.any((high_data == 1) & (review_data == 1)):
            raise AppError("MASK_OVERLAP", "Красная и жёлтая маски не должны перекрываться.", 422)
        return bool(np.any(high_data) or np.any(review_data))
    except AppError:
        raise
    except (OSError, EOFError, ValueError, TypeError, nib.filebasedimages.ImageFileError) as exc:
        raise AppError("UNREADABLE_MASK", "Не удалось прочитать результат внешнего модуля.", 422) from exc


def display_window(default: tuple[float, float], level: float | None, width: float | None) -> tuple[float, float]:
    if level is None and width is None:
        return default
    if level is None or width is None or not math.isfinite(level) or not math.isfinite(width) or width <= 0:
        raise AppError("INVALID_WINDOW", "Укажите конечные значения уровня и положительной ширины окна КТ. Сбросьте настройки отображения.", 422)
    low, high = level - width / 2, level + width / 2
    if not math.isfinite(low) or not math.isfinite(high) or high <= low or not math.isfinite(high - low):
        raise AppError("INVALID_WINDOW", "Диапазон окна КТ некорректен. Сбросьте настройки отображения.", 422)
    return low, high


def render_slice(path: Path, index: int, window: tuple[float, float]) -> bytes:
    image = nib.as_closest_canonical(nib.load(str(path)))
    if not 0 <= index < image.shape[2]:
        raise AppError("SLICE_OUT_OF_RANGE", "Срез с таким номером не существует.", 404)
    data = np.rot90(np.asarray(image.dataobj[:, :, index], dtype=np.float64))
    low, high = window
    values = np.nan_to_num(data, nan=low, posinf=high, neginf=low)
    pixels = (np.clip((values - low) / (high - low), 0, 1) * 255).astype(np.uint8)
    output = BytesIO()
    Image.fromarray(pixels, mode="L").save(output, format="PNG")
    return output.getvalue()


def render_mask(path: Path, index: int, color: tuple[int, int, int]) -> bytes:
    image = nib.as_closest_canonical(nib.load(str(path)))
    if not 0 <= index < image.shape[2]:
        raise AppError("SLICE_OUT_OF_RANGE", "Срез с таким номером не существует.", 404)
    mask = np.rot90(np.asarray(image.dataobj[:, :, index]) > 0)
    rgba = np.zeros((*mask.shape, 4), dtype=np.uint8)
    rgba[:, :, :3] = color
    rgba[:, :, 3] = np.where(mask, 255, 0).astype(np.uint8)
    output = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(output, format="PNG")
    return output.getvalue()
