# Architecture and data flow

## Scope

The application is a local web interface and storage/API service. A separate module performs segmentation and uncertainty assessment. The web application reads the module's completed binary masks and displays them on the original CT slices and as 3D surfaces. It does not calculate clinical findings.

```text
Browser (Vue 3) ──same origin──> FastAPI ──> SQLite metadata
       │                            │
       └── PNG slices and masks <───┴────> ./data/studies/<id>/
                                     ↑
                        external analysis module
                        (pull run + upload result)
```

The production frontend is built by Vite and served by FastAPI. Development uses Vite on port 5173 with a proxy to the API on port 8000. Browser routes use URL hashes, which also work in a future desktop wrapper. No Electron runtime is required for local use on macOS.

## Persistence

- `studies` stores an ID, original filename, upload time, dimensions, and display window. The uploaded or converted `.nii.gz` is stored under a UUID directory, not under its supplied filename.
- `runs` stores an ID, study ID, chosen phase, status, timestamps, processing mode, error, and paths to the two masks. A new phase creates a new run; it never relabels an older result.
- At most one run per study may be waiting or processing. A repeated request for the same phase returns the existing run; a request for another phase receives `ANALYSIS_ACTIVE` until the active run finishes. SQLite's immediate write transaction serializes concurrent requests.
- The SQLite schema is versioned with `PRAGMA user_version=1`. Future schema changes require a reviewed migration.
- Data under `./data` is not committed. The UI does not collect patient names or group records by patient. Uploaded volumes may still contain sensitive metadata and must be treated accordingly.

## API summary

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Local health check |
| `POST` | `/api/studies` | Upload one `.nii.gz` or convert a spatial DICOM CT series |
| `GET` | `/api/studies` | List anonymized study IDs, upload dates, and latest run status/phase/error; filenames are omitted |
| `GET` | `/api/studies/{id}` | Study metadata and all runs |
| `GET` | `/api/studies/{id}/file` | Original volume for the analysis module and 3D viewer |
| `GET` | `/api/studies/{id}/slices/{index}` | Grayscale PNG for one slice |
| `POST` | `/api/studies/{id}/runs` | Create a run with `phase` |
| `GET` | `/api/runs/waiting` | Pending work for the external module |
| `POST` | `/api/runs/{id}/claim` | Mark a pending run as processing |
| `GET` | `/api/runs/{id}` | Run status |
| `POST` | `/api/runs/{id}/result` | Import two binary NIfTI masks |
| `POST` | `/api/runs/{id}/fail` | Report a processing error |
| `GET` | `/api/runs/{id}/masks/{layer}/{index}` | Transparent overlay PNG |
| `GET` | `/api/runs/{id}/files/{layer}` | Download one original 3D result mask (`high` or `review`) as `.nii.gz` |
| `GET` | `/api/runs/{id}/surfaces/{layer}` | Display mesh for a completed binary mask, in RAS millimetres |

Errors use `{ "code": "...", "detail": "..." }`. The UI displays the `detail` and keeps the source study available after a run error. The external module must not include patient identifiers in failure details, because the history list displays those details. OpenAPI is available at `/openapi.json` and `/docs`.

## External analysis module contract

1. Poll `GET /api/runs/waiting`. Each item includes `id`, `study_id`, `phase`: `venous`, `arterial`, `noncontrast`, or `unknown`, and `requested_adapter_phase`. For a known phase, `requested_adapter_phase` equals that phase; for `unknown`, it is `null`. The module must select the matching phase adapter for a known phase and a base model without a phase adapter for `unknown`. If the base model is unavailable, report a run failure. The web application does not silently substitute venous phase.
2. Claim one run with `POST /api/runs/{id}/claim`. A second claim receives HTTP 409.
3. Download the source from `GET /api/studies/{study_id}/file` and process it with the requested phase. The module owns all preprocessing, model inference, calibration, and threshold selection.
4. The module prepares the volume, selects the requested adapter, segments it, and applies its calibrated lower and upper confidence thresholds. It uploads `multipart/form-data` to `POST /api/runs/{id}/result` with fields `high_mask` (above the upper threshold), `review_mask` (between thresholds), both `.nii.gz`, and `mode` (an identifier for the exact model and calibration configuration). Masks must be 3D binary volumes of 0 and 1, match the source shape and affine, and be disjoint. The app rejects mismatched masks rather than displaying a misaligned overlay. The user does not choose preprocessing, methods, or thresholds in the interface.
5. If processing fails, send JSON `{ "detail": "reason" }` to `POST /api/runs/{id}/fail`. The UI preserves the original volume and shows the error.

The two mask names express the model's calibrated output: `high_mask` is the area above the upper threshold and `review_mask` is the area between thresholds. The application does not choose thresholds or call the output a confirmed diagnosis. The module's precise model and threshold metadata can be added to this contract when its implementation is available.

## Read-only demo viewer

The `/demo` browser route uses a separate read-only API (`GET /api/demo/cases`, `GET /api/demo/cases/{id}/slices/{index}?layer=ct|pancreas|lesion|probability`, and `GET /api/demo/cases/{id}/files/{layer}`). Only the four explicitly listed PanTS IDs and allowed layer names are accepted. `CT_DEMO_DIR` defaults to `data/demo`. `scripts/install-demo.sh` copies the minimal required bundle files there; no weights or inference scripts are executed. The demo API does not write to SQLite or create analysis jobs.

Demo metadata and up to 96 rendered PNGs are cached in server memory. Treat the bundle as immutable and restart after replacing it. The CT window starts at -200 to 300 for these demonstrations and can be adjusted with the shared window controls. Geometry is checked against CT when listing cases. The frontend preloads and replaces each CT/mask frame together and discards stale requests during rapid navigation.

Pancreas (green) and lesion (purple) are anatomical model outputs, distinct from the existing calibrated high/review layer contract. The probability map uses a continuous blue-to-gold scale and no new decision thresholds. The bundle does not supply calibrated high/review masks, a phase-specific adapter version, or a full model provenance manifest. Ground-truth descriptions are explicitly demo context; merged `seg_view` is not used as independent masks. No diagnosis or calibrated patient confidence is derived from maximum voxel probability.

## Shared 2D/3D viewer

`StudyViewer.vue` is used by both the demo and the workspace. Its upper area renders synchronized CT/overlay PNGs; its lower `VolumeScene.vue` dynamically loads NiiVue 0.69.0. Both areas share layer visibility, opacity, and the axial slice. The 3D camera is independent of 2D pan and zoom. CT planes can be enabled in the same scene as the mask surfaces. When CT planes are disabled, the camera fits the mask geometry rather than the whole CT extent.

`backend/surfaces.py` extracts display surfaces with scikit-image marching cubes at the binary mask boundary (0.5). It crops to the occupied bounds, pads the crop to close edge surfaces, and applies the original NIfTI affine to produce RAS coordinates in millimetres. This is display geometry, not model inference or probability calibration. It does not smooth or rewrite the stored mask. Empty masks return an explicit empty surface. Up to 12 surfaces are cached in memory by file path and modification time.

Demo surfaces are available at `/api/demo/cases/{id}/surfaces/pancreas|lesion`; the demo file endpoint also serves CT to the viewer. Continuous probabilities are shown only on 2D slices. The normal flow exposes surfaces only for completed high/review masks. Changing the selected phase hides the previous result in both views until the user selects its original phase or obtains a new matching result.

The browser fetches and decodes the original CT locally, and keeps one active WebGL scene. Requests are aborted and GPU resources released when switching studies or leaving the viewer. WebGL failure affects only the lower area; 2D remains available with a recovery message. Large NIfTI volumes use additional browser memory. No remote rendering service or CDN is required.

Window controls are local viewing state in `StudyViewer.vue`. The original CT slice endpoints accept optional paired `window_level` and `window_width` parameters; finite level and positive finite width are validated before rendering. Omitted values retain the stored automatic study window (demo: -200 to 300). Windowing uses original NIfTI intensities, not a brightness filter over an already clipped PNG. An 80 ms debounce limits slice requests; version checks discard obsolete frames, and NiiVue receives the window of the displayed frame so both areas change together. Masks and source files are never rewritten. Settings reset on study changes and are not saved to history.

## Local security boundary

- The server binds to loopback by default and rejects browser mutation requests from unlisted origins. CORS only allows listed local origins.
- Upload size and decoded voxel count are limited; gzip and NIfTI are validated before a study enters history. Client filenames are used for display only.
- Stored files and the data directory are excluded from Git. Request logs contain IDs and routes, not image contents.
- There is no user authentication in this local build. Direct public hosting is unsupported until identity, authorization, HTTPS, retention/deletion rules, and module credentials are implemented.

## DICOM volume import

The main workspace submits multiple `files` parts to `POST /api/studies`. The legacy single `file` part remains supported. The endpoint accepts one NIfTI volume or one DICOM CT series per request. `backend/dicom.py` validates physical geometry and converts CT Image Storage or Enhanced CT Image Storage into `input.nii.gz`. CPU-heavy conversion runs in a worker thread. Neither the database schema nor the external analysis contract changes.

DICOM frames are sorted by position projected onto the slice normal. The voxel array uses columns, rows, slices with the affine formed from ImageOrientationPatient, PixelSpacing and adjacent ImagePositionPatient differences. Conversion applies rescale slope/intercept before storage, flips world coordinates from LPS to RAS, and declares millimetre units. Enhanced CT functional groups provide per-frame/shared geometry and scaling. Multiframe CT without explicit per-frame positions is rejected. Uniform oblique orthogonal grids are supported. Gantry shear requires resampling and is rejected.

Original DICOM uploads use generated temporary paths inside the study directory and are deleted on success or error. Failed imports leave no study record or volume. Successful imports store the generated NIfTI and use the standard history, slice, volume, run, surface and mask endpoints. Imported filenames are generated and patient header fields are not copied into NIfTI. The aggregate byte limit and decoded voxel limit apply to the series. Part 10 headers are required even when names have no extension.

Synthetic regression tests in `backend/tests/test_dicom.py` verify physical coordinates, slice sorting, rescaling, RLE, Enhanced CT, malformed/mixed series, resource limits, cleanup, and the complete imported-volume-to-analysis-mask workflow. Real scanner exports require additional interoperability verification.
