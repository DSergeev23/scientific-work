"""Synthetic DICOM geometry, intensity and API workflow regression tests."""
import importlib
import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import nibabel as nib
import numpy as np
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset, Dataset
from pydicom.uid import CTImageStorage, EnhancedCTImageStorage, ExplicitVRLittleEndian, RLELossless, generate_uid
from fastapi.testclient import TestClient
from backend import dicom, storage
from backend.errors import AppError


def make_slice(z, series, study, reference, *, orientation=(1, 0, 0, 0, 1, 0)):
    meta = FileMetaDataset()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.MediaStorageSOPClassUID = CTImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    ds = FileDataset(None, {}, file_meta=meta, preamble=b'\0' * 128)
    ds.SOPClassUID = CTImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Modality = 'CT'
    ds.SeriesInstanceUID, ds.StudyInstanceUID, ds.FrameOfReferenceUID = series, study, reference
    ds.Rows, ds.Columns = 3, 4
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = 'MONOCHROME2'
    ds.BitsAllocated = ds.BitsStored = 16
    ds.HighBit, ds.PixelRepresentation = 15, 1
    ds.ImageOrientationPatient = list(orientation)
    ds.ImagePositionPatient = [10, 20, z]
    ds.PixelSpacing = [2, 3]
    ds.RescaleSlope, ds.RescaleIntercept = 2, -1024
    ds.InstanceNumber = 100 - int(z)  # Deliberately misleading slice numbers.
    ds.PatientName = 'Synthetic^Private'
    ds.PixelData = (np.arange(12, dtype=np.int16).reshape(3, 4) + int(z)).tobytes()
    return ds


def encoded(ds):
    out = BytesIO()
    ds.save_as(out, enforce_file_format=True)
    return out.getvalue()


class DicomImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.series, self.study, self.reference = generate_uid(), generate_uid(), generate_uid()
        self.slices = [make_slice(z, self.series, self.study, self.reference) for z in (4, 0, 2)]

    def tearDown(self):
        self.temp.cleanup()

    def convert(self, datasets):
        paths = []
        for i, ds in enumerate(datasets):
            path = self.root / str(i)
            path.write_bytes(encoded(ds))
            paths.append(path)
        dest = self.root / 'out.nii.gz'
        dicom.convert_series(paths, dest)
        return nib.load(dest)

    def test_sorting_rescale_and_lps_to_ras(self):
        image = self.convert(self.slices)
        self.assertEqual(image.shape, (4, 3, 3))
        np.testing.assert_allclose(image.affine, [[-3,0,0,-10], [0,-2,0,-20], [0,0,2,0], [0,0,0,1]])
        np.testing.assert_array_equal(image.get_fdata()[:, :, 0], np.arange(12).reshape(3,4).T * 2 - 1024)
        self.assertEqual(image.get_fdata()[0,0,2], -1016)
        self.assertEqual(image.header.get_xyzt_units()[0], 'mm')
        self.assertNotIn(b'Synthetic', image.header.binaryblock)

    def test_oblique_orientation_preserves_world_coordinates(self):
        t = 2 ** -.5
        normal = np.array([0, -t, t])
        for i, ds in enumerate(self.slices):
            ds.ImageOrientationPatient = [1,0,0,0,t,t]
            ds.ImagePositionPatient = list(np.array([10,20,30]) + normal * i * 2)
        image = self.convert(self.slices)
        np.testing.assert_allclose(image.affine[:3,2], [0,2*t,2*t], atol=1e-5)
        np.testing.assert_allclose(image.affine @ [1,1,1,1], [-13, -20-2*t+2*t, 30+2*t+2*t, 1], atol=1e-5)

    def test_rle_pixels_equal_uncompressed(self):
        raw = self.convert(self.slices).get_fdata().copy()
        for ds in self.slices:
            ds.compress(RLELossless)
        np.testing.assert_array_equal(self.convert(self.slices).get_fdata(), raw)

    def test_enhanced_ct_per_frame_geometry_and_rescale(self):
        ds = self.slices[0]
        ds.SOPClassUID = ds.file_meta.MediaStorageSOPClassUID = EnhancedCTImageStorage
        ds.NumberOfFrames = 3
        shared = Dataset()
        orientation = Dataset(); orientation.ImageOrientationPatient = [1,0,0,0,1,0]
        measures = Dataset(); measures.PixelSpacing = [2,3]
        shared.PlaneOrientationSequence = [orientation]; shared.PixelMeasuresSequence = [measures]
        ds.SharedFunctionalGroupsSequence = [shared]
        groups = []
        for i, z in enumerate([4,0,2]):
            group = Dataset(); pos = Dataset(); pos.ImagePositionPatient = [10,20,z]
            transform = Dataset(); transform.RescaleSlope = i+1; transform.RescaleIntercept = -100
            group.PlanePositionSequence = [pos]; group.PixelValueTransformationSequence = [transform]
            groups.append(group)
        ds.PerFrameFunctionalGroupsSequence = groups
        ds.PixelData = np.full((3,3,4), 10, dtype=np.int16).tobytes()
        image = self.convert([ds])
        np.testing.assert_array_equal(image.get_fdata()[0,0,:], [-80,-70,-90])

    def test_reject_invalid_geometry_or_mixed_series(self):
        mutations = {
            'series': lambda d: setattr(d, 'SeriesInstanceUID', generate_uid()),
            'reference': lambda d: setattr(d, 'FrameOfReferenceUID', generate_uid()),
            'orientation': lambda d: setattr(d, 'ImageOrientationPatient', [0,1,0,1,0,0]),
            'spacing': lambda d: setattr(d, 'PixelSpacing', [2,4]),
            'gap': lambda d: setattr(d, 'ImagePositionPatient', [10,20,10]),
            'duplicate position': lambda d: setattr(d, 'ImagePositionPatient', [10,20,0]),
            'shear': lambda d: setattr(d, 'ImagePositionPatient', [11,20,4]),
            'missing geometry': lambda d: delattr(d, 'ImageOrientationPatient'),
            'modality': lambda d: setattr(d, 'Modality', 'MR'),
        }
        import copy
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                datasets = copy.deepcopy(self.slices)
                mutate(datasets[0])
                with self.assertRaises(AppError): self.convert(datasets)
        with self.assertRaises(AppError): self.convert([self.slices[0]])
        with self.assertRaises(AppError): self.convert([self.slices[0], self.slices[0]])

    def test_voxel_limit_checked_before_decoding(self):
        with patch.object(dicom, 'settings', replace(dicom.settings, max_voxels=2)):
            with self.assertRaises(AppError) as raised: self.convert(self.slices)
        self.assertEqual(raised.exception.code, 'VOLUME_TOO_LARGE')

    def test_api_volume_history_analysis_masks_and_failure_cleanup(self):
        from backend.app import app
        with patch.object(storage, 'settings', replace(storage.settings, data_dir=self.root/'data')):
            with TestClient(app) as client:
                uploaded = client.post('/api/studies', files=[('files', ('no-extension', encoded(ds), 'application/octet-stream')) for ds in self.slices])
                self.assertEqual(uploaded.status_code, 201, uploaded.text)
                study = uploaded.json(); sid = study['id']
                self.assertEqual((study['width'],study['height'],study['slices']), (4,3,3))
                self.assertEqual(study['filename'], 'dicom-volume.nii.gz')
                self.assertFalse((storage.study_dir(sid)/'dicom').exists())
                self.assertEqual(client.get(f'/api/studies/{sid}/slices/1').status_code, 200)
                source = client.get(f'/api/studies/{sid}/file')
                self.assertEqual(source.status_code, 200)
                original = nib.load(storage.study_file(sid))
                mask = self.root/'mask.nii.gz'
                nib.save(nib.Nifti1Image(np.zeros(original.shape,dtype=np.uint8),original.affine),mask)
                run = client.post(f'/api/studies/{sid}/runs',json={'phase':'unknown'}).json()
                self.assertEqual(run['status'], 'waiting')
                result = client.post(f"/api/runs/{run['id']}/result", data={'mode':'synthetic'}, files={name:('mask.nii.gz', mask.read_bytes()) for name in ['high_mask','review_mask']})
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(client.get(f"/api/runs/{run['id']}/surfaces/high").status_code,200)
                self.assertIn(sid, [x['id'] for x in client.get('/api/studies').json()])
                before = set((self.root/'data'/'studies').iterdir())
                invalid = client.post('/api/studies', files=[('files',('bad.dcm',b'invalid'))])
                self.assertEqual(invalid.status_code,422,invalid.text)
                self.assertEqual(set((self.root/'data'/'studies').iterdir()),before)
                mixed = client.post('/api/studies', files=[('files',('a.nii.gz',b'invalid')),('files',('a.dcm',b'invalid'))])
                self.assertEqual(mixed.status_code,422)
                module = importlib.import_module('backend.app')
                with patch.object(module, 'settings', replace(module.settings,max_upload_bytes=10)):
                    large = client.post('/api/studies',files=[('files',('a.dcm',encoded(self.slices[0])))])
                    self.assertEqual(large.status_code,413)


if __name__ == '__main__':
    unittest.main()
