"""Convert one spatial CT series from DICOM LPS coordinates to a NIfTI RAS volume."""
from pathlib import Path

import nibabel as nib
import numpy as np
import pydicom
from pydicom.pixels import iter_pixels

from .config import settings
from .errors import AppError


def reject(detail: str, code: str = "INVALID_DICOM_SERIES"):
    raise AppError(code, detail, 422)


def vector(value, length):
    result = np.asarray(value, dtype=float)
    if result.shape != (length,) or not np.isfinite(result).all():
        reject("В DICOM отсутствует корректная пространственная геометрия.")
    return result


def attribute(ds, per_frame, shared, sequence, attribute):
    for group in (per_frame, shared):
        values = getattr(group, sequence, None)
        if values:
            value = getattr(values[0], attribute, None)
            if value is not None:
                return value
    return getattr(ds, attribute, None)


def convert_series(paths: list[Path], destination: Path):
    try:
        return _convert(paths, destination)
    except AppError:
        raise
    except (pydicom.errors.InvalidDicomError, AttributeError, ValueError, TypeError, KeyError, OSError, EOFError) as exc:
        reject("Не удалось прочитать DICOM. Проверьте файлы и полноту пространственных данных.", "UNREADABLE_DICOM")


def _convert(paths, destination):
    frames = []
    datasets = []
    series = set()
    study_uids = set()
    reference_uids = set()
    instances = set()
    total_voxels = 0
    for path in paths:
        ds = pydicom.dcmread(path, stop_before_pixels=True)
        if str(getattr(ds, "Modality", "")) != "CT":
            reject("Выберите пространственную КТ-серию DICOM. Другие модальности пока не поддерживаются.")
        if str(getattr(ds, "SOPClassUID", "")) not in ("1.2.840.10008.5.1.4.1.1.2", "1.2.840.10008.5.1.4.1.1.2.1"):
            reject("Поддерживаются CT Image Storage и Enhanced CT Image Storage.")
        if not all(getattr(ds, name, None) for name in ("SeriesInstanceUID", "StudyInstanceUID", "FrameOfReferenceUID", "SOPInstanceUID")):
            reject("В серии отсутствуют идентификаторы исследования или системы координат.")
        series.add(str(ds.SeriesInstanceUID))
        study_uids.add(str(ds.StudyInstanceUID))
        reference_uids.add(str(ds.FrameOfReferenceUID))
        if len(series) > 1:
            reject("Выбраны файлы нескольких DICOM-серий. Выберите файлы только одной серии.", "MULTIPLE_DICOM_SERIES")
        if len(study_uids) > 1 or len(reference_uids) > 1:
            reject("Файлы имеют разные исследования или системы координат.")
        uid = str(ds.SOPInstanceUID)
        if uid in instances:
            reject("В выборе есть повторные DICOM-изображения.")
        instances.add(uid)
        if getattr(ds, "AnatomicalOrientationType", "BIPED") != "BIPED":
            reject("Поддерживается геометрия DICOM с ориентацией BIPED.")
        if int(getattr(ds, "SamplesPerPixel", 0)) != 1 or getattr(ds, "PhotometricInterpretation", "") not in ("MONOCHROME1", "MONOCHROME2"):
            reject("Для объёма требуется монохромная КТ-серия.")
        count = int(getattr(ds, "NumberOfFrames", 1))
        rows, columns = int(ds.Rows), int(ds.Columns)
        if count < 1 or min(rows, columns) < 2:
            reject("Некорректные размеры DICOM.")
        total_voxels += rows * columns * count
        if total_voxels > settings.max_voxels:
            raise AppError("VOLUME_TOO_LARGE", "Серия превышает допустимый размер объёма.", 413)
        per = getattr(ds, "PerFrameFunctionalGroupsSequence", [])
        shared_values = getattr(ds, "SharedFunctionalGroupsSequence", [])
        shared = shared_values[0] if shared_values else None
        if count > 1 and len(per) != count:
            reject("Для многокадрового DICOM нужны координаты каждого кадра Enhanced CT.")
        for index in range(count):
            group = per[index] if per else None
            pos = vector(attribute(ds, group, shared, "PlanePositionSequence", "ImagePositionPatient"), 3)
            orient = vector(attribute(ds, group, shared, "PlaneOrientationSequence", "ImageOrientationPatient"), 6)
            spacing = vector(attribute(ds, group, shared, "PixelMeasuresSequence", "PixelSpacing"), 2)
            slope = float(attribute(ds, group, shared, "PixelValueTransformationSequence", "RescaleSlope") or 0)
            intercept_value = attribute(ds, group, shared, "PixelValueTransformationSequence", "RescaleIntercept")
            intercept = float(intercept_value) if intercept_value is not None else float("nan")
            if not np.isfinite([slope, intercept]).all() or slope == 0 or np.any(spacing <= 0):
                reject("Некорректный масштаб интенсивности или размер пикселя DICOM.")
            if (not np.allclose([np.linalg.norm(orient[:3]), np.linalg.norm(orient[3:])], 1, atol=1e-4)
                    or abs(np.dot(orient[:3], orient[3:])) > 1e-4):
                reject("Некорректные направления осей DICOM.")
            frames.append((path, index, pos, orient, spacing, slope, intercept, rows, columns))
        datasets.append((path, count))
    if len(frames) < 2:
        reject("Для 3D нужны как минимум два среза одной пространственной КТ-серии.")
    first = frames[0]
    normal = np.cross(first[3][:3], first[3][3:])
    for frame in frames:
        if frame[7:] != first[7:] or not np.allclose(frame[3], first[3], atol=1e-4) or not np.allclose(frame[4], first[4], atol=1e-4):
            reject("Срезы имеют несовместимые размеры, ориентацию или шаг пикселя.")
    frames.sort(key=lambda f: np.dot(f[2], normal))
    positions = np.array([f[2] for f in frames])
    steps = np.diff(positions, axis=0)
    distances = steps @ normal
    if np.min(distances) < .001:
        reject("Серия содержит совпадающие позиции срезов. Выберите одну пространственную серию.")
    step = steps.mean(axis=0)
    if not np.allclose(steps, step, rtol=0, atol=max(.01, np.linalg.norm(step)*.01)):
        reject("Срезы расположены неравномерно. Возможны пропуски или смешение серий.")
    # The current 3D renderer requires orthogonal voxel axes. Reject gantry shear.
    if not np.allclose(step, normal * np.dot(step, normal), atol=.01, rtol=0):
        reject("Серия с наклоном гентри требует ресэмплинга и пока не поддерживается.")
    output = np.empty((first[8], first[7], len(frames)), dtype=np.float32)
    indices = {(f[0], f[1]): i for i, f in enumerate(frames)}
    for path, count in datasets:
        try:
            decoded = 0
            for index, pixels in enumerate(iter_pixels(path)):
                slot = indices[(path, index)]
                frame = frames[slot]
                if pixels.shape != (frame[7], frame[8]):
                    reject("Размер декодированных пикселей не совпадает с заголовком DICOM.")
                values = pixels.astype(np.float32) * frame[5] + frame[6]
                if not np.isfinite(values).all():
                    reject("Интенсивности DICOM выходят за допустимый диапазон.")
                output[:, :, slot] = values.T
                decoded += 1
            if decoded != count:
                reject("Число кадров DICOM не совпадает с заголовком.")
        except (RuntimeError, NotImplementedError) as exc:
            raise AppError("DICOM_CODEC", "Не удалось декодировать сжатие DICOM. Экспортируйте серию без сжатия или в поддерживаемом lossless-формате.", 422) from exc
    affine = np.eye(4)
    affine[:3, 0] = first[3][:3] * first[4][1]
    affine[:3, 1] = first[3][3:] * first[4][0]
    affine[:3, 2] = step
    affine[:3, 3] = positions[0]
    # DICOM coordinates are LPS. NIfTI world coordinates are RAS.
    affine = np.diag([-1., -1., 1., 1.]) @ affine
    image = nib.Nifti1Image(output, affine)
    image.header.set_xyzt_units("mm")
    image.set_sform(affine, code=1)
    image.set_qform(affine, code=1)
    nib.save(image, destination)
