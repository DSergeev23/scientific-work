"""A 3D surface must preserve voxel geometry, including flips and anisotropy."""

import tempfile
import unittest
from pathlib import Path

import nibabel as nib
import numpy as np

from backend.surfaces import mask_surface


class SurfaceTest(unittest.TestCase):
    def test_world_coordinates_and_empty_masks(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "mask.nii.gz"
            data = np.zeros((6, 7, 8), dtype=np.uint8)
            data[2, 3, 4] = 1
            affine = np.array([[-2., 0, 0, 10], [0, 3., 0, 20], [0, 0, 7.5, 30], [0, 0, 0, 1]])
            nib.save(nib.Nifti1Image(data, affine), path)
            original = path.read_bytes()
            result = mask_surface(path)
            vertices = np.array(result["vertices"]).reshape(-1, 3)
            faces = np.array(result["faces"]).reshape(-1, 3)
            np.testing.assert_allclose(vertices.min(axis=0), [5, 27.5, 56.25])
            np.testing.assert_allclose(vertices.max(axis=0), [7, 30.5, 63.75])
            self.assertTrue(np.all(faces >= 0) and np.all(faces < len(vertices)))
            self.assertEqual(result["space"], "RAS")
            self.assertEqual(path.read_bytes(), original)
            empty_path = Path(temporary) / "empty.nii.gz"
            nib.save(nib.Nifti1Image(np.zeros_like(data), affine), empty_path)
            empty = mask_surface(empty_path)
            self.assertTrue(empty["empty"])
            self.assertEqual(empty["vertices"], [])
            self.assertEqual(empty["faces"], [])
