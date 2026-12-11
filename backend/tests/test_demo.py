"""Verify demo rendering and isolation without distributing real CT fixtures."""

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import nibabel as nib
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from backend.app import app
from backend import demo


class DemoTest(unittest.TestCase):
    def test_demo_outputs_and_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(demo, "settings", SimpleNamespace(demo_dir=root)):
                client = TestClient(app)
                self.assertEqual(client.get("/api/demo/cases").json(), [])
                folder = root / "cases" / "PanTS_00000003"
                (folder / "predictions").mkdir(parents=True)
                (folder / "predictions_raw").mkdir()
                meta = {"ct_phase": "Venous", "lesion": {"predicted_volume_mm3": 4, "predicted_voxels": 2, "max_probability": .9}}
                (folder / "case.json").write_text(json.dumps(meta))
                ct = np.arange(32 * 32 * 5, dtype=np.int16).reshape((32, 32, 5))
                mask = np.zeros_like(ct, dtype=np.uint8)
                mask[10, 10, 1] = 1
                probability = mask.astype(np.float32) * .9
                affine = np.diag([1., 1., 2., 1.])
                for layer, values in (("ct", ct), ("pancreas", mask), ("lesion", mask), ("probability", probability)):
                    nib.save(nib.Nifti1Image(values, affine), folder / demo.FILES[layer])
                summary = client.get("/api/demo/cases").json()[0]
                self.assertEqual(summary["phase"], "venous")
                self.assertEqual(summary["slices"], 5)
                self.assertEqual(summary["initial_slice"], 1)
                surface = client.get("/api/demo/cases/PanTS_00000003/surfaces/lesion")
                self.assertEqual(surface.status_code, 200)
                self.assertFalse(surface.json()["empty"])
                self.assertEqual(client.get("/api/demo/cases/PanTS_00000003/surfaces/probability").status_code, 422)
                ct_download = client.get("/api/demo/cases/PanTS_00000003/files/ct")
                self.assertEqual(ct_download.content, (folder / "ct.nii.gz").read_bytes())
                windowed = client.get("/api/demo/cases/PanTS_00000003/slices/1", params={"window_level": 2500, "window_width": 1000})
                self.assertEqual(windowed.status_code, 200)
                expected = (np.clip((np.rot90(ct[:, :, 1]).astype(float) - 2000) / 1000, 0, 1) * 255).astype(np.uint8)
                np.testing.assert_array_equal(np.asarray(Image.open(BytesIO(windowed.content))), expected)
                lesion_default = client.get("/api/demo/cases/PanTS_00000003/slices/1?layer=lesion")
                lesion_windowed = client.get("/api/demo/cases/PanTS_00000003/slices/1?layer=lesion&window_level=2500&window_width=1000")
                self.assertEqual(lesion_default.content, lesion_windowed.content)
                self.assertEqual(client.get("/api/demo/cases/PanTS_00000003/slices/1?window_level=0&window_width=0").status_code, 422)
                for layer in demo.FILES:
                    response = client.get(f"/api/demo/cases/PanTS_00000003/slices/1?layer={layer}")
                    self.assertEqual(response.status_code, 200, response.text if response.status_code != 200 else "")
                    pixels = Image.open(BytesIO(response.content))
                    self.assertEqual(pixels.size, (32, 32))
                    if layer != "ct":
                        alpha = np.asarray(pixels)[..., 3]
                        self.assertTrue(alpha.max() > 0)
                        self.assertEqual(np.count_nonzero(alpha), 1)
                    if layer == "lesion":
                        data = np.asarray(pixels)
                        self.assertTrue(np.all(data[..., :3][data[..., 3] > 0] == (225, 100, 220)))
                exported = client.get("/api/demo/cases/PanTS_00000003/files/lesion")
                self.assertEqual(exported.content, (folder / demo.FILES["lesion"]).read_bytes())
                self.assertIn("attachment", exported.headers["content-disposition"])
                self.assertEqual(client.get("/api/demo/cases/unknown/slices/0").status_code, 404)
                self.assertEqual(client.get("/api/demo/cases/PanTS_00000003/slices/5").status_code, 404)
                self.assertEqual(client.get("/api/demo/cases/PanTS_00000003/slices/0?layer=high").status_code, 422)
                # Inferior-to-superior reversal changes the canonical start slice.
                reversed_affine = np.diag([1., 1., -2., 1.])
                for layer, values in (("ct", ct), ("pancreas", mask), ("lesion", mask), ("probability", probability)):
                    nib.save(nib.Nifti1Image(values, reversed_affine), folder / demo.FILES[layer])
                demo.case_info.cache_clear()
                self.assertEqual(client.get("/api/demo/cases").json()[0]["initial_slice"], 3)
                demo.case_info.cache_clear()
                nib.save(nib.Nifti1Image(mask, np.eye(4)), folder / demo.FILES["lesion"])
                self.assertEqual(client.get("/api/demo/cases").status_code, 422)
        demo.case_info.cache_clear()
        demo.render_demo.cache_clear()


if __name__ == "__main__":
    unittest.main()
