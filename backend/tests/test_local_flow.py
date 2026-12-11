"""Synthetic end-to-end test: no patient images or model weights are needed."""

import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

import nibabel as nib
import numpy as np
from PIL import Image


TEMP_DATA = tempfile.TemporaryDirectory()

from fastapi.testclient import TestClient  # noqa: E402
from backend.app import app  # noqa: E402
from backend import storage  # noqa: E402


class LocalFlowTest(unittest.TestCase):
    def setUp(self):
        self.storage_settings = patch.object(storage, "settings", replace(storage.settings, data_dir=Path(TEMP_DATA.name) / "appdata"))
        self.storage_settings.start()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()
        self.folder = Path(TEMP_DATA.name)
        self.affine = np.diag([1.0, 1.0, 2.0, 1.0])
        self.volume = np.arange(32 * 32 * 8, dtype=np.int16).reshape(32, 32, 8)

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.storage_settings.stop()

    def nifti(self, values: np.ndarray) -> bytes:
        path = self.folder / f"{uuid4().hex}.nii.gz"
        nib.save(nib.Nifti1Image(values, self.affine), str(path))
        return path.read_bytes()

    def test_history_uses_ids_and_exposes_latest_error(self):
        uploaded = self.client.post(
            "/api/studies",
            files={"file": ("private-name.nii.gz", self.nifti(self.volume))},
        )
        self.assertEqual(uploaded.status_code, 201)
        study = uploaded.json()
        history_entry = next(item for item in self.client.get("/api/studies").json() if item["id"] == study["id"])
        self.assertEqual(set(history_entry), {"id", "created_at", "latest_run"})
        self.assertIsNone(history_entry["latest_run"])

        started = self.client.post(f"/api/studies/{study['id']}/runs", json={"phase": "unknown"}).json()
        waiting_entry = next(item for item in self.client.get("/api/studies").json() if item["id"] == study["id"])
        self.assertEqual(waiting_entry["latest_run"]["status"], "waiting")
        self.assertEqual(waiting_entry["latest_run"]["phase"], "unknown")
        failure = self.client.post(f"/api/runs/{started['id']}/fail", json={"detail": "Серия повреждена. Выберите другой файл."})
        self.assertEqual(failure.status_code, 200)
        failed_entry = next(item for item in self.client.get("/api/studies").json() if item["id"] == study["id"])
        self.assertEqual(failed_entry["latest_run"]["status"], "error")
        self.assertEqual(failed_entry["latest_run"]["error"], "Серия повреждена. Выберите другой файл.")
        self.assertEqual(self.client.get(f"/api/studies/{study['id']}").json()["filename"], "private-name.nii.gz")

    def test_upload_view_run_and_result(self):
        invalid = self.client.post("/api/studies", files={"file": ("image.png", b"not a volume")})
        self.assertEqual(invalid.status_code, 415)
        self.assertEqual(invalid.json()["code"], "UNSUPPORTED_FORMAT")

        uploaded = self.client.post("/api/studies", files={"file": ("synthetic.nii.gz", self.nifti(self.volume))})
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        study = uploaded.json()
        self.assertEqual(study["slices"], 8)
        study_id = study["id"]

        slice_response = self.client.get(f"/api/studies/{study_id}/slices/3")
        self.assertEqual(slice_response.status_code, 200)
        self.assertTrue(slice_response.content.startswith(b"\x89PNG"))
        source_size = Image.open(BytesIO(slice_response.content)).size
        self.assertEqual(source_size, (32, 32))

        # Windowing uses source intensities and never modifies the stored volume.
        source_bytes = self.client.get(f"/api/studies/{study_id}/file").content
        params = {"window_level": 4000, "window_width": 2000}
        windowed = self.client.get(f"/api/studies/{study_id}/slices/3", params=params)
        self.assertEqual(windowed.status_code, 200)
        pixels = np.asarray(Image.open(BytesIO(windowed.content)))
        expected = (np.clip((np.rot90(self.volume[:, :, 3]).astype(float) - 3000) / 2000, 0, 1) * 255).astype(np.uint8)
        np.testing.assert_array_equal(pixels, expected)
        brighter = self.client.get(f"/api/studies/{study_id}/slices/3", params={"window_level": 3000, "window_width": 2000})
        self.assertGreater(np.asarray(Image.open(BytesIO(brighter.content))).mean(), pixels.mean())
        for invalid_window in ({"window_level": 10}, {"window_width": 100}, {"window_level": 0, "window_width": 0}, {"window_level": 0, "window_width": -1}, {"window_level": "nan", "window_width": 100}, {"window_level": 0, "window_width": "inf"}):
            rejected = self.client.get(f"/api/studies/{study_id}/slices/3", params=invalid_window)
            self.assertEqual(rejected.status_code, 422)
            self.assertEqual(rejected.json()["code"], "INVALID_WINDOW")
        self.assertEqual(self.client.get(f"/api/studies/{study_id}/slices/3").content, slice_response.content)
        self.assertEqual(self.client.get(f"/api/studies/{study_id}/file").content, source_bytes)
        self.assertEqual(self.client.get(f"/api/studies/{study_id}").json()["window_low"], study["window_low"])

        started = self.client.post(f"/api/studies/{study_id}/runs", json={"phase": "venous"})
        self.assertEqual(started.status_code, 201)
        run = started.json()
        self.assertEqual(run["status"], "waiting")
        self.assertEqual(run["phase"], "venous")
        self.assertEqual(run["requested_adapter_phase"], "venous")
        self.assertTrue(any(item["id"] == run["id"] and item["phase"] == "venous" for item in self.client.get("/api/runs/waiting").json()))
        duplicate = self.client.post(f"/api/studies/{study_id}/runs", json={"phase": "venous"})
        self.assertEqual(duplicate.json()["id"], run["id"])
        different_phase = self.client.post(f"/api/studies/{study_id}/runs", json={"phase": "arterial"})
        self.assertEqual(different_phase.status_code, 409)
        self.assertEqual(different_phase.json()["code"], "ANALYSIS_ACTIVE")
        self.assertEqual(self.client.post(f"/api/runs/{run['id']}/claim").json()["status"], "processing")
        self.assertEqual(self.client.post(f"/api/studies/{study_id}/runs", json={"phase": "arterial"}).status_code, 409)
        pending_export = self.client.get(f"/api/runs/{run['id']}/files/high")
        self.assertEqual(pending_export.status_code, 409)
        self.assertEqual(pending_export.json()["code"], "RESULT_NOT_READY")
        self.assertEqual(self.client.get(f"/api/runs/{run['id']}/surfaces/high").status_code, 409)

        high = np.zeros_like(self.volume, dtype=np.uint8)
        review = np.zeros_like(self.volume, dtype=np.uint8)
        high[10:13, 10:13, 3] = 1
        review[17:19, 17:19, 3] = 1
        high_bytes = self.nifti(high)
        review_bytes = self.nifti(review)
        completed = self.client.post(
            f"/api/runs/{run['id']}/result",
            data={"mode": "synthetic-test"},
            files={
                "high_mask": ("high.nii.gz", high_bytes, "application/gzip"),
                "review_mask": ("review.nii.gz", review_bytes, "application/gzip"),
            },
        )
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "complete")
        self.assertTrue(completed.json()["has_areas"])
        surface = self.client.get(f"/api/runs/{run['id']}/surfaces/high")
        self.assertEqual(surface.status_code, 200)
        self.assertFalse(surface.json()["empty"])
        for layer, expected in (("high", high_bytes), ("review", review_bytes)):
            exported = self.client.get(f"/api/runs/{run['id']}/files/{layer}")
            self.assertEqual(exported.status_code, 200)
            self.assertEqual(exported.content, expected)
            self.assertIn(f"mask-{layer}-{run['id']}.nii.gz", exported.headers["content-disposition"])
        overlay = self.client.get(f"/api/runs/{run['id']}/masks/high/3")
        self.assertEqual(overlay.status_code, 200)
        self.assertTrue(overlay.content.startswith(b"\x89PNG"))
        high_pixels = np.asarray(Image.open(BytesIO(overlay.content)))
        self.assertEqual(Image.open(BytesIO(overlay.content)).size, source_size)
        self.assertTrue(np.any(high_pixels[..., 3] == 255))
        self.assertTrue(np.all(high_pixels[..., :3][high_pixels[..., 3] > 0] == (235, 67, 55)))
        review_overlay = self.client.get(f"/api/runs/{run['id']}/masks/review/3")
        review_pixels = np.asarray(Image.open(BytesIO(review_overlay.content)))
        self.assertTrue(np.any(review_pixels[..., 3] == 255))
        self.assertTrue(np.all(review_pixels[..., :3][review_pixels[..., 3] > 0] == (249, 191, 55)))

        history = self.client.get("/api/studies").json()
        self.assertTrue(any(item["id"] == study_id and item["latest_run"]["status"] == "complete" for item in history))
        new_phase = self.client.post(f"/api/studies/{study_id}/runs", json={"phase": "arterial"}).json()
        self.assertNotEqual(new_phase["id"], run["id"])
        detail = self.client.get(f"/api/studies/{study_id}").json()
        self.assertEqual(detail["latest_run"]["phase"], "arterial")
        self.assertEqual(len(detail["runs"]), 2)
        self.assertEqual(self.client.get(f"/api/runs/{run['id']}").json()["status"], "complete")
        self.assertEqual(self.client.get(f"/api/runs/{run['id']}/masks/high/3").status_code, 200)

        empty = np.zeros_like(self.volume, dtype=np.uint8)
        empty_result = self.client.post(
            f"/api/runs/{new_phase['id']}/result",
            data={"mode": "model-v1/calibration-v1"},
            files={
                "high_mask": ("high.nii.gz", self.nifti(empty), "application/gzip"),
                "review_mask": ("review.nii.gz", self.nifti(empty), "application/gzip"),
            },
        )
        self.assertEqual(empty_result.status_code, 200, empty_result.text)
        self.assertFalse(empty_result.json()["has_areas"])
        self.assertTrue(self.client.get(f"/api/runs/{new_phase['id']}/surfaces/high").json()["empty"])
        empty_overlay = self.client.get(f"/api/runs/{new_phase['id']}/masks/high/3")
        self.assertTrue(np.all(np.asarray(Image.open(BytesIO(empty_overlay.content)))[..., 3] == 0))

        unknown_response = self.client.post(f"/api/studies/{study_id}/runs", json={"phase": "unknown"})
        self.assertEqual(unknown_response.status_code, 201)
        unknown = unknown_response.json()
        self.assertEqual(unknown["phase"], "unknown")
        self.assertIsNone(unknown["requested_adapter_phase"])
        self.assertEqual(self.client.get(f"/api/runs/{unknown['id']}").json()["phase"], "unknown")


if __name__ == "__main__":
    unittest.main()
