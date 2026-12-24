# CT Workspace

Local web application for viewing 3D pancreatic CT studies and results produced by a separate analysis module. The application does not diagnose disease or run a model itself.

## Run on macOS

Requirements: Python 3.11+ and Node.js 20+.

```bash
bash scripts/setup.sh
bash scripts/start.sh
```

Open **http://127.0.0.1:8000** in a browser. `setup.sh` installs Python and Node dependencies and builds the frontend once. `start.sh` serves the built site and API together; it does not rebuild on each launch. All data is stored in `./data` by default, which Git ignores.

During development, use `bash scripts/dev.sh` and open **http://127.0.0.1:5173**. Vite reloads frontend changes and proxies `/api` to the local backend.

## Current workflow

1. Select or drag in a `.nii.gz` CT volume or all files from one spatial DICOM CT series. DICOM is converted to the same internal NIfTI volume. The backend verifies gzip integrity, NIfTI structure, 3D shape, and readable values.
2. Browse slices, zoom, and pan in the upper viewing area. Rotate and zoom the 3D scene below; enable CT planes in 3D to inspect the volume in space. Choose the contrast phase explicitly.
3. Click **Анализировать**. The backend creates an immutable run in `waiting` state; it does not simulate model output.
4. A separate module can fetch the pending run and source volume, then upload two aligned binary masks. The UI can also import those masks manually for integration testing.
5. View the red and yellow layers separately in both areas, change opacity, and reopen studies from history. The history list uses anonymized IDs instead of source filenames and shows the latest processing status or error. Download either original 3D result mask as `.nii.gz`; the source CT and a report are not included in that download.

The external module must be connected to the [result API contract](docs/ARCHITECTURE.md#external-analysis-module-contract). Until then, a run waits for a result. DICOM import is integrated into the main workspace. Diagnosis and PDF reports are outside this version.

The shared viewer uses NiiVue (WebGL2) for the lower 3D area. Drag to rotate, use the wheel or pinch to zoom, or use the camera buttons. The current axial slice is synchronized with the CT planes. If WebGL2 is unavailable, the upper 2D viewer remains usable. Large volumes require browser memory and may take longer to load into 3D.

Brightness and contrast controls are available as soon as a CT is loaded, in both the workspace and demo. They adjust the display window level (WL) and width (WW) for the upper slices and lower CT planes together; the source volume and result masks remain unchanged. Reset restores the uploaded study's automatic window, or the demo's initial window. These viewing preferences last while the study is open and reset when another study is selected.

## Demo studies

Install the provided PanTS bundle locally, then start the application:

```bash
bash scripts/install-demo.sh /path/to/pancrea_demo_web_4cases
bash scripts/start.sh
```

Open **http://127.0.0.1:8000/#/demo**. Four precomputed cases show a finding, an empty mask, a known false positive, and a known miss. The viewer displays pancreas and lesion masks plus a continuous probability map. These are not calibrated high/review confidence layers. Model scores are not disease probabilities. Ground-truth context appears only in the demo explanation; no ground-truth mask or Dice is presented as model output. According to the bundle description, the cases are from the training split.

The demo and normal workspace use the same vertically stacked 2D/3D viewer. Pancreas and lesion surfaces come from the supplied binary masks. Empty masks have no surface; the probability map remains a continuous 2D layer without inventing a 3D decision threshold.

Files stay under ignored `data/demo`; demo studies never create history records. Override the bundle location with `CT_DEMO_DIR` if needed. The bundle is read-only while the server runs; restart after replacing it. An installation without the bundle shows an empty demo screen. No model weights or inference dependencies are needed.

## Checks

```bash
npm run build
.venv/bin/python -m unittest discover -s backend/tests -v
```

API documentation is available at `http://127.0.0.1:8000/docs` while the server is running.

## Deployment boundary

The launch script binds to `127.0.0.1`. Do **not** expose this version directly to the internet: CT files may contain sensitive data, and this local prototype has no user authentication or access control. A public deployment needs an authenticated reverse proxy or application auth, HTTPS, storage and deletion policies, and a review of the external module's access. See [architecture and data flow](docs/ARCHITECTURE.md).

## DICOM import in the main workspace

Use **Загрузить КТ** to select one `.nii.gz`, multiple files from one CT DICOM series, or one Enhanced CT file with explicit frame geometry. Drag and drop supports the same file selection. Files without extensions or MIME types are accepted if they are valid DICOM Part 10 files. Select only one spatial series per upload. An ordinary single CT slice cannot create a 3D volume.

The server sorts slices by physical position, validates a common study, series, frame of reference, dimensions, orientation and pixel spacing, and applies per-slice/per-frame rescale slope and intercept. It transforms DICOM LPS coordinates to NIfTI RAS coordinates with millimetre units. The resulting `dicom-volume.nii.gz` enters the existing 2D/3D viewer, window controls, history, run and aligned-mask workflow. Temporary DICOM files are removed after success or failure. Patient metadata from DICOM headers is not copied into the generated NIfTI header. The old `/#/dicom` URL redirects to the workspace.

Supported objects are CT Image Storage and Enhanced CT Image Storage with explicit frame positions. Native transfer syntaxes and RLE use pydicom; installed pylibjpeg plugins provide JPEG/JPEG-LS and JPEG 2000 decoding where supported. Unsupported compression produces an import error. Non-CT images, mixed series, repeated images/positions, inconsistent geometry, nonuniform spacing, gantry shear and multiframe files without spatial frame metadata are rejected. Uniformly missing slices cannot be detected from geometry alone. ZIP archives, DICOMDIR navigation and automatic resampling are outside this importer.

The configured upload byte limit applies to the whole selection and the voxel limit is checked before decoding. A selection supports up to 1000 files. The external analysis module still needs to be connected to produce results. PNG/JPEG do not contain the spatial geometry needed for this 3D workflow.

Geometry follows [DICOM Image Plane Module](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html). Compression support follows [pydicom pixel decoding](https://pydicom.github.io/pydicom/stable/guides/user/image_data_handlers.html).
