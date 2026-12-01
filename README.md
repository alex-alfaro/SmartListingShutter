# SmartListingShutter

A local workstation app for turning children's clothing captures into worker-reviewed listing drafts.

[SLS_SPEC.md](docs/SLS_SPEC.md) defines the requirements. Track implementation in [Linear](https://linear.app/a4-projects/project/smartlistingshutter-mvp-8954b036cb7a).

## Finding your way around

| If you are working on | Start here |
| --- | --- |
| Starting the app or tracing a capture | [app.py](app.py) launches the studio. [sls/studio.py](sls/studio.py) connects browser actions to processing and storage. |
| Changing the station UI | [sls/web/](sls/web/) contains the HTML, CSS and JavaScript. [sls/camera.py](sls/camera.py) loads the station assets. |
| Changing draft recovery or saved listings | [sls/drafts.py](sls/drafts.py) manages pending captures. [sls/storage.py](sls/storage.py) persists confirmed items. |
| Changing model inference | [sls/inference/](sls/inference/) exposes `segment_png` and `extract_metadata`. Shared mask checks live in `segmentation.py`, GPU models and workers in `local/`, and external API adapters in `providers/`. |
| Preparing data or comparing models | [benchmarks/](benchmarks/) contains the command-line tools. [benchmarks/manifests/](benchmarks/manifests/) holds reviewed selections. Run the documented module commands from the repository root. |
| Checking behavior and design decisions | [tests/](tests/) contains the Python and browser tests. [docs/](docs/) contains the specification and evaluation reports. |

## Inference providers

Both stages run locally by default. To use an external service for either stage, set the following variables in the server environment before starting `python app.py`. Supply the key through your shell or secret manager.

| Stage | Provider setting | Server credential | Images sent |
| --- | --- | --- | --- |
| Background removal | `SLS_BACKGROUND_PROVIDER=photoroom` | `PHOTOROOM_API_KEY` | The single frozen frame on Snap, Retake or Retry |
| Metadata extraction | `SLS_METADATA_PROVIDER=openai` | `OPENAI_API_KEY` | Prepared cutouts on Extract metadata |
| Metadata extraction | `SLS_METADATA_PROVIDER=anthropic` | `ANTHROPIC_API_KEY` | Prepared cutouts on Extract metadata |

For example, set only `SLS_BACKGROUND_PROVIDER=photoroom` and its key to use Photoroom with the local metadata model. Set either provider setting to `local` to restore its default. For external metadata, `SLS_METADATA_MODEL` overrides the default vision model (`gpt-4.1-mini` for OpenAI or `claude-sonnet-4-6` for Anthropic). External stages do not need local model weights. The live launcher disables its public Gradio share link when an external provider is selected.

SLS keeps the original photo’s color pixels and applies the returned alpha channel at the original dimensions. Metadata suggestions remain editable before confirmation. Provider failures surface for retry, which sends a new request and may incur another charge. See the [Photoroom API](https://docs.photoroom.com/remove-background-api-basic-plan), [OpenAI API](https://platform.openai.com/docs/api-reference/chat/create) and [Anthropic vision guide](https://platform.claude.com/docs/en/build-with-claude/vision).

### Run on a machine without a GPU

Select Photoroom for background removal and either OpenAI or Anthropic for metadata. With both stages external, the studio needs only the shared runtime in `requirements-external.txt`. You can skip the CUDA setup and model downloads. The machine needs internet access to the selected providers.

From the repository root, with `PHOTOROOM_API_KEY` and `OPENAI_API_KEY` already set in the server environment, run:

**Linux or macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-external.txt
export SLS_BACKGROUND_PROVIDER=photoroom
export SLS_METADATA_PROVIDER=openai
.venv/bin/python app.py
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-external.txt
$env:SLS_BACKGROUND_PROVIDER = "photoroom"
$env:SLS_METADATA_PROVIDER = "openai"
.\.venv\Scripts\python.exe app.py
```

For Anthropic, set `SLS_METADATA_PROVIDER=anthropic` and supply `ANTHROPIC_API_KEY` alongside the Photoroom key. If either stage uses its local default, follow the GPU setup below for that stage.

### Smoke-test real external inference

After the GPU-free setup above, run this from the repository root with the same provider settings and API keys. The command generates a sample T-shirt in memory. It sends one frame to Photoroom and, if the cutout passes, one prepared front view to OpenAI or Anthropic. Both requests can incur charges.

```sh
.venv/bin/python -m benchmarks.provider_smoke --live
```

On Windows PowerShell, run `.\.venv\Scripts\python.exe -m benchmarks.provider_smoke --live`. The test checks the cutout dimensions, transparency and original color pixels, then validates the returned listing metadata. A successful run prints the provider and model and exits with status 0. The regular test suite uses mocked provider responses and never invokes this command.

## Next milestone — searchable metadata

A4-12 will benchmark local models on existing BiRefNet cutouts and public single-garment images before adding automatic suggestions. Its predefined schema contains category (Shape), one or two main colors, brand OCR, a size array from label OCR and options-list matching (`["unknown"]` when undetermined), at most two patterns, and flattened print labels such as `["Paw Patrol", "Chase"]`. A4-24 provides dataset preparation and an initial reviewed selection. The owner will supply the remaining images. A4-25 combines the runner, comparison and selection, and A4-27 combines extraction, studio/storage integration and end-to-end verification. Benchmarking selected Qwen3-VL-8B NF4. The studio now provides editable local suggestions and retains worker-reviewed final metadata.

## Development

The runtime pins Gradio 6.10.0 to share Hugging Face Hub 0.36.0 with the selected Transformers 4.57.1 inference stack. Gradio 6.31 requires an incompatible Hub version.

The studio now extracts editable metadata after all three cutouts are ready. Review Shape, one or two required colors, brand, comma-separated sizes, up to two patterns and flattened print labels. Size suggestions match label OCR against the built-in and previously saved options, with `unknown` for unreadable labels. The original output, OCR, configuration and field correction count are saved with the final metadata. Retakes clear automatic values and preserve worker edits. Metadata fields appear only after successful extraction and can then be corrected. Use Generate metadata after reviewing all three cutouts. Failures offer Retry metadata. Empty patterns and prints display No pattern and No print placeholders.

For local GPU inference, install `requirements.txt` in the app environment and download assets with `benchmarks/metadata_assets.py`. This installs the dependencies for both BiRefNet and Qwen8B NF4 inference. GPU workers default to the app interpreter. An optional `SLS_INFERENCE_PYTHON` override can select another environment's absolute Python executable. GPU requests reuse a warm process for the current model. Switching between segmentation and metadata exits the previous process before loading the next model. Idle workers exit after 30 seconds. Pending requests show loading progress. Confirmed historical scalar sizes are exposed as arrays and older empty-color listings remain readable.

With both inference providers set to `local` (the default), run the real-model callback smoke with `.\.venv\Scripts\python.exe -m benchmarks.studio_smoke --output data/studio-smoke/new-run`. It exercises live/replay callbacks, retake and metadata retry handoffs, corrected saves, idempotency, gallery values and storage restart using the reviewed Paw Patrol garment. It writes isolated stores and `evidence.json`. Browser camera operation remains a separate physical check.

On Windows, create an isolated environment from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m benchmarks.benchmark_assets
.\.venv\Scripts\python.exe -m benchmarks.metadata_assets
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py
```

## Server diagnostics

Starting `app.py` writes timestamped diagnostic events to the terminal and to `data/logs/server-<PID>.log` in both live and replay modes. `SLS_DATA_DIR` relocates the data root, including logs. The startup message prints the exact log path. Each process has its own file, rotating at 5 MB with three backups. Files from previous process IDs remain available until manually removed.

To follow the current server log in a second PowerShell terminal, replace `<PID>` with the value printed at startup.

```powershell
Get-Content .\data\logs\server-<PID>.log -Tail 100 -Wait
```

Reproduce the failure and search for `suggest_metadata`. Each callback receives a generated `request` ID shared with its worker events. Draft submissions use `start_capture` and `start_metadata`; their background jobs retain the submitting request ID and log the job ID with completion or failure. Entries record callback start/completion/failure, GPU-lock wait time, worker exit code and elapsed time. Exceptions include tracebacks, and failed or timed-out workers include their captured stderr. Warm-worker requests have a 600-second timeout including worker startup and GPU-lock acquisition. One-shot execution times out after 600 seconds after GPU-lock acquisition. Worker stderr becomes available after exit or timeout. Successful worker progress output is captured internally.

Callback arguments, image payloads, receipts and prediction results are omitted from diagnostic events. Exception text and worker stderr can contain library-generated details, so review logs before sharing them. A remote browser or tunnel failure may occur while the server continues processing. Match the failure time to the callback events and inspect the browser Network panel when no callback appears. Restart the app after installing logging changes.

## Prepare the metadata benchmark dataset

### Owner-supplied offline dataset

The `data/metadata-dataset-sources/offline/` directory contains 29 item folders, each with `annotations.json` and one to four JPEGs, for 80 photos total. All 29 annotation files are populated. Their nested `garment` objects include descriptive attributes beyond the benchmark's six fields. `benchmarks/manifests/offline_dataset_review.json` records the explicit front/back/label assignments, image and annotation hashes, and the reviewed mapping into the shop schema. A second label shot is retained as `label-2`.

The importer preserves the original files. It keeps observed `size.label` strings as size options and excludes estimated sizes/ages. It maps missing sizes to `["unknown"]`, caps reviewed dominant colors at two, and flattens motif/character tags. Original annotations remain hash-linked provenance. Update the review mapping after changing annotations or photos. Reimport into a new selection filename.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.import_offline_dataset --root data/metadata-dataset-sources/offline --review benchmarks/manifests/offline_dataset_review.json --seed-selection benchmarks/manifests/metadata_dataset_selection.json --output benchmarks/manifests/offline-new.json
.\.venv-benchmark\Scripts\python.exe -m benchmarks.metadata_dataset --selection benchmarks/manifests/offline-new.json --output data/metadata-datasets/offline-version
```

The checked-in combined selection already contains these records. For an existing selection filename, run the preparation command directly or choose a new importer output filename. The combined dataset contains 39 capture records, 98 views and 38 distinct garment groups, including the earlier public sample. The fox sweatshirt shares a group with its earlier replay capture so both stay in the same split. Benchmark comparisons select one capture record per garment group, preferring the owner-offline version. Keep the six public images and earlier replay files locally when reproducing the combined selection.

### Initial selection and dataset extension

A4-24 adds `benchmarks/metadata_dataset.py` and the reviewed initial selection in `benchmarks/manifests/metadata_dataset_selection.json`. The selection contains four local garments with front/label/back views and six public single-garment product images. Its three held-out garments and seven tuning garments are frozen by garment identity. The initial dataset is small and covers five categories. Public images are only 60 × 80 pixels. Their fine print identities and brands are unscored, and their size target is `["unknown"]` because there is no label view. Broader categories, zebra patterns and more readable/unreadable labels need additional examples before drawing general model-quality conclusions.

Keep the referenced `data/dataset1/ground_truth_images/` files from the local replay session `ground_truth_20261118T090211.687863Z_4.json`. Obtain version 1 of the public Fashion Product Images (Small) ZIP and save it as `data/metadata-dataset-sources/fashion-product-images-small-v1.zip`. The publisher declares MIT terms. The selection pins the archive and selected image hashes and preserves the source attribution. [Public dataset](https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-small)

Use the pinned GPU environment and BiRefNet assets described below. From the repository root, run

```powershell
.\.venv-benchmark\Scripts\python.exe -m benchmarks.metadata_dataset --selection benchmarks/manifests/metadata_dataset_selection.json --public-archive data/metadata-dataset-sources/fashion-product-images-small-v1.zip --output data/metadata-datasets/my-version
```

The importer extracts only the six selected public images. It checks source hashes, single-garment review evidence, provenance and field types before preparing cutouts through the approved BiRefNet boundary. Existing approved masks can be supplied with `mask`, `mask_sha256` and `checkpoint_sha256` in a view to reuse segmentation. Selections in `benchmarks/manifests/` resolve source paths within the repository root. Elsewhere, source paths resolve within the selection file’s directory. Use a new output directory for each run. A failed preparation leaves that output directory absent.

Each completed dataset has `manifest.json`, `coverage.json`, `review.html` and native-size RGBA images. Open `review.html` to inspect cutouts alongside expected metadata. `coverage.json` reports scored/missing field counts by local/public source and split. A JSON `null` annotation is unscored. An empty reviewed pattern/print list means observed absence. Size values must match the selection's `size_options`, which include the existing height options and the reviewed ranges `86/92` and `98/104`. Keep OCR evidence separate from matched options. The checked-in annotations were visually reviewed by Codex and remain available for owner correction.

To extend the dataset, add reviewed records to a copy of the selection and pass `--previous path/to/manifest.json`. Preserve each garment's `group_id` across views, recordings and variants. Exact duplicate pixels in separate groups are rejected, including duplicates from the previous version. Visually identify variants and near-duplicates during review and assign a shared group. Existing splits stay frozen, while new groups get a deterministic 80/20 hash assignment with seed 24. Tiny additions can be uneven. An explicit `split` is supported during initial curation. Changing an established group's split is rejected. Changed source pixels require a new record ID with the same garment group. Review annotation changes as a new version and retain prior manifests.

The candidate shortlist recorded for A4-25 is Qwen3-VL-4B Instruct, Qwen3-VL-8B Instruct in 4-bit, and Fashion Florence. The dataset tool prepares their common inputs. Run its regression checks with `.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_metadata_dataset.py -v`.

## Capture an item

Open the printed localhost URL in Vivaldi and allow camera access. The studio requests video on load and assigns a number before the first shot. Hover or focus the camera name pill to inspect its current settings and browser-reported capabilities.

With two or more cameras connected, choose a device from the Camera dropdown beside Snap. Switching keeps your current photos and selected position.

On startup and camera switch, the studio requests native video up to 2560 × 1440 within the pilot capture limit. Snap saves the negotiated frame dimensions as PNG. Check width and height under Current settings in the camera pill. Stop camera releases the device. Start camera reconnects after permission denial or disconnection.

1. Follow the front placement guide and click **Snap front**. The preview freezes briefly and processing starts for that position. Its cutout replaces the captured thumbnail when ready.
2. Capture the label, then the back. Each slot shows its processing state. On failure, select that slot and use **Retry processing** to reuse its frozen pixels, or **Retake** for a new frame. The studio advances to the next empty position. Select any position and click **Retake** to replace just that photo.
3. Choose the shape, select or type up to two colors, and select or type a brand and size. Saved color, brand and size values become available for later items. Confirm saves the complete set and opens the next numbered item. Each frozen frame is processed by the owner-selected BiRefNet model. Confirmation requires all three current cutouts to succeed.
4. Review confirmed items below the camera, newest first. Existing single-photo listings show their saved front.

Pending captures are stored as versioned backend draft files. The tab retains opaque references to reconnect after reload. Item numbers are reserved up front, so gaps are possible. The gallery is read-only. The session identifier below it can be supplied as `SLS_SESSION_ID` before launch to reopen an earlier session.

Confirmed cutouts and replay-only raw stills live in `data/images/` and metadata in `data/listings.sqlite3`. These paths are relative to the project directory regardless of the launch directory. Override the root with `SLS_DATA_DIR`. Back up the entire directory together while the app is stopped.

Run the Python suite above and `node --test tests/test_camera.cjs`. For physical acceptance, verify camera permission, negotiated dimensions against a saved PNG, switching between connected cameras, framing and retakes for each position, confirmation, gallery ordering, and camera release on the Windows/Vivaldi/C920e workstation.

## Replay development recordings

Set `SLS_DEV_MODE=1` before starting the app to use recordings without camera permission. In PowerShell run `$env:SLS_DEV_MODE = "1"` followed by `.\.venv\Scripts\python.exe app.py`. On macOS or Linux run `SLS_DEV_MODE=1 .venv/bin/python app.py`. Open the printed localhost address.

Click a filename in the scrollable list fixed to the left edge. The selected recording starts playing automatically with audio muted. The studio reads MP4 and MOV files directly inside `dataset1/` and `videos/` under the configured data root. Reload to discover added files. Use the preview's play/pause and timeline controls to find a frame, then Snap or Retake at the recording's intrinsic resolution. Confirm saves the three PNGs as usual. Switching recordings prompts before discarding pending photos or metadata. Playback depends on the browser supporting the recording's codec. If Vivaldi reports that it cannot play a dataset clip, enable graphics acceleration and relaunch the browser.

After capturing all three positions and choosing a shape, click **Confirm item**. In development mode this also writes `ground_truth_<UTC-session-start>_<session-number>.json` beside the selected video and PNGs under `ground_truth_images/`. Each entry is keyed by the video filename and includes dataset-relative image paths and playback timestamps by position, plus shape, brand, size and colors. The recording list marks clips saved in the current session’s file. To replace one, capture the clip again and confirm. If the dataset write fails, the studio keeps the saved item and offers a retry. Restarting in development mode also retries pending writes.

Open the studio in a fresh browser tab with a new session ID to start another version, or launch with a new `SLS_SESSION_ID`. Reloading the tab or reopening a saved session ID uses its original filename. The UTC timestamp is assigned when the first item opens. For sessions created before versioning, the earliest recorded confirmation supplies the timestamp when available. Earlier unversioned exports remain available as `ground_truth.json`.

Unset `SLS_DEV_MODE` and restart to return to live capture (the default).

## Generate a transparent garment PNG

A4-21 exposes the selected BiRefNet pipeline through `inference.segment(frame, position)` for an RGBA Pillow image and `inference.segment_png(frame, position)` for PNG bytes. Supply `front`, `label` or `back` and a source image within the four-megapixel capture limit. The first call verifies and loads the local checkpoint. Later calls reuse the CUDA session, with GPU calls serialized within the process.

Use the pinned `.venv-benchmark` environment and model assets installed under **Run the three GPU candidates** below. Run this Python example in that environment, replacing `source.png` with a captured frame and choosing a new output filename.

```python
from pathlib import Path
from PIL import Image
from sls.inference.segmentation import segment_png

with Image.open("source.png") as source:
    png = segment_png(source, "label")
with Path("garment-label.png").open("xb") as output:
    output.write(png)
```

The output retains the frozen source's original dimensions and RGB values. The aligned grayscale mask becomes alpha directly, preserving soft edges, internal holes and label text. Masks may touch any image border. Missing masks, wrong dimensions or mode, and empty or uniform masks raise a retry-oriented `ValueError`. Model initialization or inference failures also raise `ValueError`, retaining the underlying exception for diagnosis. Install the pinned dependencies and checkpoint and ensure CUDA is available before retrying initialization failures.

Tests can inject a local `backend(image, position)` callable returning a Pillow `L` mask. It receives a disposable RGB copy with metadata cleared. Snap and Retake use this boundary in A4-22. Confirmation persists all three approved RGBA cutouts atomically.

## Standalone mask benchmark

Run the manifest-defined still-image benchmark directly on Windows using Python 3.12 and Pillow. A dedicated virtual environment keeps benchmark packages isolated. From the repository root run

```powershell
.\.venv\Scripts\python.exe -m venv .venv-benchmark
.\.venv-benchmark\Scripts\python.exe -m pip install "Pillow>=11"
$manifest = (Get-ChildItem data/dataset1/ground_truth_*.json | Select-Object -First 1).FullName
.\.venv-benchmark\Scripts\python.exe -m benchmarks.benchmark --manifest $manifest --output data/benchmark-runs/smoke-01 --candidate diagnostic=benchmarks.benchmark:synthetic_mask
```

Select the intended session JSON explicitly when multiple manifests exist. The diagnostic adapter draws a synthetic rectangle to verify the runner. Actual model adapters and model-quality comparisons are tracked in A4-19. Native Windows execution is required on this workstation, which cannot install WSL.

Add a trusted local Python adapter exposing `predict(image, position)` and supply `--candidate name=module:predict`. Repeat the flag to compare candidates in one run. The adapter receives a fresh RGB Pillow image with embedded metadata cleared and the position (`front`, `label`, or `back`). It returns an original-size Pillow `L` mask with foreground values above zero, or raises an exception describing the failure. Adapter modules must be importable from the benchmark environment. Initialize reusable model state inside the adapter and manage its GPU resources. Ground-truth attributes and source identifiers are available only in the runner's index and result records.

The runner follows only referenced image paths. It records the manifest hash, image hashes, recording names, positions and timestamps. The default split assigns approximately 80% of recordings to tuning and the remainder to held-out evaluation, using seed 18. All views of one recording share a split. Use `--seed` and `--tuning-fraction` to change it. This assumes the dataset convention of one recording per garment. If a garment appears in multiple recordings, consolidate its grouping before evaluating it. Keep the recorded split fixed when tuning adapters.

Each invocation requires a new output directory outside the dataset directory. It writes `index.json`, `run.json`, one aligned PNG mask per successful pair under the candidate name, and flushed per-pair records in `results.jsonl`. Missing images, adapter import errors, inference errors and invalid masks produce explicit failure records while other pairs continue. Exit codes are 0 for all pairs succeeding, 1 for completed runs containing failures, and 2 for setup errors. A process interruption leaves `run.json` marked `running` and preserves completed result lines. Retry into a new directory. The runner's elapsed time includes image loading and saving, so it provides an operational diagnostic timing. A4-19 adds controlled model latency measurements.

### Run the three GPU candidates

Install the pinned CUDA 12.4 benchmark environment and download the model assets before running inference. The commands below use native Windows Python and the RTX A4500. Downloads require internet access. Inference reads local checkpoints and frames.

```powershell
.\.venv-benchmark\Scripts\python.exe -m pip install -r requirements-benchmark.txt
.\.venv-benchmark\Scripts\python.exe -m benchmarks.benchmark_assets
.\.venv-benchmark\Scripts\python.exe -m benchmarks.compare_models --manifest $manifest --output data/benchmark-runs/native-smoke --split tuning --limit 3
.\.venv-benchmark\Scripts\python.exe -m benchmarks.compare_models --manifest $manifest --output data/benchmark-runs/comparison-01
```

Review the smoke logs and `comparison.json` before starting the full run. The three candidates run sequentially in fresh processes. Each candidate directory contains the A4-18 masks/index/results plus `metrics.json`. The parent directory records package versions, pipeline source hashes, GPU details, complete package freeze and worker logs. The worker requires a working CUDA provider and records a preparation failure if it cannot initialize one. `--split tuning --limit 3` restricts the smoke test to the first tuning recording's three views while retaining the complete split in the index.

U²-Net and BiRefNet use pinned ONNX weights with their documented preprocessing. Grounding DINO tiny uses a fixed clothing vocabulary and selects the highest-scoring qualifying box, using original query order to break ties. SAM 2.1 small segments that box. All three views use the same settings, including label shots whose intended foreground is the fabric and attached label. No manual metadata enters inference. Grounding DINO uses its Transformers implementation with custom CUDA kernels disabled, avoiding a native extension build.

`preparation_seconds` includes imports, checkpoint validation and model loading. `cold_model_ready_seconds` adds the first inference attempt. Warm p95 uses the nearest-rank percentile of subsequent attempts, including failed detections. A separate successful-attempt p95 is recorded. Inference timing includes preprocessing, device computation and mask postprocessing, with CPU mask materialization completing GPU work. It excludes reading source PNGs and writing result files. NVML samples total device memory every 50 ms, recording its starting value, peak and increase. Other GPU applications can affect these device-wide figures. The results report records the measured environment and model-use terms in `docs/BENCHMARK_REPORT.md`.

### Review masks and record the owner decision

Generate a local review sheet from the completed comparison using the benchmark environment and Pillow.

```powershell
.\.venv-benchmark\Scripts\python.exe -m benchmarks.review_masks --comparison data/benchmark-runs/a4-19-comparison-01 --output data/mask-reviews/a4-20
Start-Process data/mask-reviews/a4-20/index.html
node --test tests/test_mask_review.cjs
```

The output directory must be new. The sheet groups all frames by garment and position, opens on the held-out split, and assigns fixed anonymous letters using seed 20. It copies source pixels and writes aligned masks and RGBA previews at native resolution. Light and dark previews use the original grayscale mask as alpha. Click a preview to open a scrollable native-pixel view. Missing results, changed sources, invalid masks and inference failures remain visible as technical failures. Inference is not rerun.

Judge each candidate for correct garment, preserved edges/openings, removed background and readable attached labels. Label readability can be marked inapplicable when the source contains no readable attached label. Any rework criterion makes the pair rework. A pair passes when every criterion is pass or applicable label exemption. Incomplete judgments stay pending. Technical failures count as rework and are also counted separately. The held-out table reports each candidate and position, including pending counts. Add notes and mark representative failures for the failure list. The current dataset contains 14 held-out garments, 42 held-out views and 126 held-out candidate/view pairs.

Judgments save in browser local storage when available. Export JSON regularly, especially when opening via a file URL. Restore checks the review identity before replacing the current judgments. Keep the export with the sheet and `identity-key.json`, which maps letters to pipelines, preserves the run settings and source index, and contains detailed technical diagnostics. Consult this key after blind scoring. The owner can select one candidate, choose a candidate for each position, or request another trial, with a name and rationale. An export may contain a pending decision and incomplete judgments. Record the owner's final choice, exact settings from the key and `docs/BENCHMARK_REPORT.md`, held-out results, representative failures and trade-offs in `docs/SLS_SPEC.md` before model integration.

The owner selected **BiRefNet general (Candidate A)** on 2026-11-17 for all three positions because it handles difficult edges better and produces sharper edges. Items will be captured on a hanger or flat surface with no humans in frame, so hand removal is outside the acceptance requirements. The exact evaluated settings, runtime trade-offs, partial held-out ratings and representative failures are recorded in `docs/SLS_SPEC.md`. Earlier review exports used a combined hands/background criterion and retain their historical ratings.

## Metadata model comparison

A4-25 evaluates Qwen3-VL-4B, Qwen3-VL-8B in NF4 and Fashion Florence against the A4-24 dataset. Run from the repository root in the pinned CUDA environment. Downloading model assets requires internet access and about 26 GB of disk space. Inference uses local files.

The completed comparison selected Qwen3-VL-8B in NF4 for A4-27's editable suggestions. It achieved 5/7 held-out category matches and 7/7 size matches, with ten field corrections across 38 annotated fields. Print hierarchy and character recognition need review. The selected configuration and full trade-offs are recorded in `docs/METADATA_BENCHMARK_REPORT.md`.

```powershell
.\.venv-benchmark\Scripts\python.exe -m pip install -r requirements-benchmark.txt
.\.venv-benchmark\Scripts\python.exe -m benchmarks.metadata_assets
.\.venv-benchmark\Scripts\python.exe -m benchmarks.metadata_benchmark --manifest data/metadata-datasets/a4-24-offline-v1/manifest.json --candidate qwen4b --split tuning --limit 1 --output data/metadata-benchmarks/smoke-new
.\.venv-benchmark\Scripts\python.exe -m benchmarks.compare_metadata --manifest data/metadata-datasets/a4-24-offline-v1/manifest.json --split tuning --output data/metadata-benchmarks/tuning-new
.\.venv-benchmark\Scripts\python.exe -m benchmarks.compare_metadata --manifest data/metadata-datasets/a4-24-offline-v1/manifest.json --split held-out --output data/metadata-benchmarks/held-out-new --segmentation-manifest data/dataset1/ground_truth_20261118T090211.687863Z_4.json
```

Review tuning results and freeze the configuration before evaluating held-out garments. The runner groups repeated captures by garment, preferring the owner's offline annotations for the recaptured fox sweatshirt. Each model receives only prepared image pixels, capture positions and the shared schema/options. Source filenames and annotations stay outside inference. Images are cropped to their alpha bounds, composited on white and resized proportionally to at most 1024 pixels per side. Qwen receives all garment views together. Florence processes each view separately with its fashion prompt or label OCR task.

Each worker saves checkpoint, dataset and code hashes, dependency versions, prompts and settings in `config.json`. Results include raw outputs, predictions, positions, explicit errors, preparation/inference time and peak PyTorch memory. `predictions.jsonl` is flushed after each garment. Repeat the exact worker command to resume after interruption. Changed configurations require a new output directory. The comparison wrapper requires a fresh directory, records device-wide memory every 50 ms and runs each candidate in a separate process. The optional segmentation manifest tests BiRefNet between metadata workers and after the final worker.

`scores.json` contains exact field accuracy, set precision/recall/F1, coverage and denominators, split/local/public breakdowns and readable-label cases. Missing predictions count as correction-required. `corrections.json` lists field differences for review. Print false positives measure disagreements with reviewed labels and need visual review before classifying them as unsupported identities. OCR character error rate uses the owner's verbatim size-label references. Legacy replay evidence combines brand and size in prose and is excluded from that CER denominator. Brand and matched-size accuracy cover all annotated records. Correction counts estimate fields requiring editing, with no measured human editing time.

Fashion Florence has a broad fashion-tag schema. Its unsupported brand, pattern and print fields remain explicit null predictions, and its broad category outputs remain visible for scoring. A strict, in-memory conversion loads its original weights into native Transformers Florence classes. Downloaded assets remain intact. See `docs/METADATA_BENCHMARK_REPORT.md` for measured results, model selection and limitations.

## Snap processing

Live capture and development replay process each captured position through the local BiRefNet boundary. Install the pinned GPU dependencies and checkpoints with the development commands above. Each shot loads the CUDA model in a short-lived worker. Metadata edits reuse completed cutouts. Retakes invalidate the earlier result, and recording changes discard outstanding results from the previous draft. Confirmation verifies processing receipts bound to the current raw frame, approved cutout bytes, item, session and position. Receipts last for the running app instance. After restarting the app, reload the tab and recapture pending shots.

Confirmation stores the approved front, label and back as RGBA PNGs. The gallery shows the saved front as primary and label/back as secondary views, including after reload or restart. In development mode, separate raw RGB stills are committed with the cutouts and used for ground-truth export and publication retries. Live capture persists the cutouts. Legacy listings retain their existing photos, including front-only entries. Run `node --test tests/test_station.cjs` for live/replay processing, retry and stale-response regression coverage.

New cutout filenames use `<item-id>-front.png`, `<item-id>-label.png` and `<item-id>-back.png`. Replay raw stills use `<item-id>-raw-<position>.png`. Historical filenames are resolved through their stored database paths.

### Explicit capture review (A4-32)

Snap immediately processes the frozen frame. The preview stays frozen with a processing indicator and then displays the cutout. Select the next position thumbnail to continue. Retake first resumes the preview; click again to capture. Generate metadata explicitly after reviewing all three cutouts. Metadata fields remain hidden until extraction succeeds. Retakes hide the fields again until fresh extraction succeeds, preserving prior corrections.

## Backend drafts and processing jobs (A4-31)

Capture uploads create raw PNG and processed cutout files under `data/drafts/<draft-token>/`. Preview PNGs live under `data/draft-previews/`. Both locations follow `SLS_DATA_DIR`. Draft tokens scope access to an item and session. Keep the browser tab and its session storage to resume the same draft after reload.

Capture and metadata requests return job IDs promptly. The browser polls once per second and can reconnect after a connection failure. Retry reuses an existing running/completed job; failed jobs can run again. Restarted servers retain completed results and report interrupted jobs as retryable failures. GPU execution remains serialized by the existing inference worker lock.

Metadata and confirmation send capture references instead of image data. The server validates all three current versions and uses its saved files. Retakes invalidate earlier capture sets, and confirmation copies the selected images into the existing permanent listing store. The previous synchronous callback format remains supported for existing callers.

Drafts, replaced captures, job results and preview files are retained for 24 hours of inactivity. Cleanup runs at startup and when opening a new draft, skips active jobs and preserves confirmed listing files. Closing a tab leaves its draft eligible for cleanup. Browser storage failures prevent reload recovery but allow finishing in the current tab. The retention interval is an implementation default.

## Warm inference workers (A4-33)

The default runtime reuses BiRefNet across consecutive captures and Qwen8B across consecutive metadata requests. A model switch, inference error, worker crash or timeout closes the worker. The next request starts a fresh process. Workers exit after 30 idle seconds and on normal application shutdown. This idle timeout is the implementation default. Only one model worker holds the workstation GPU lock at a time, including while warm and idle; another app instance can wait until that worker exits. Metadata size choices and prompt text are refreshed on every request.

Set `SLS_INFERENCE_MODE=oneshot` before starting the app to compare with the prior per-request process lifecycle. `SLS_INFERENCE_PYTHON` still selects the interpreter. Check `Inference profile` log entries for warm/cold state, import and load times, preprocessing, inference, encoding/decoding, total worker time, and metadata generated-token count and peak PyTorch memory. ONNX inference timing includes the session call and transfers. PyTorch memory counters cover PyTorch allocations only. Device memory was separately sampled with `nvidia-smi` for the measurements below.

### Measured local comparison

On 2026-11-20, using the RTX A4500 (20 GB) and the same reviewed Paw Patrol front image and three existing cutouts from `data/studio-smoke/a4-27-v1/replay/images/`:

| Request | Prior one-shot | New cold | New warm |
| --- | ---: | ---: | ---: |
| Front cutout | 17.18 s | 16.91 s | 1.78 s |
| Metadata | 73.59 s | 77.89 s | 11.38 s |

Switching back from metadata to segmentation took 18.50 seconds. Cold metadata loaded for 59.92 seconds and generated 69 tokens in 11.41 seconds; warm metadata generated the same 69 tokens in 10.14 seconds. All measured cutout PNG hashes matched the baseline exactly, and all six normalized metadata fields matched. These are single-image comparison runs, with warm follow-ups; they do not establish latency percentiles or broad model-quality equivalence. First requests after switching or idle expiry still pay loading costs.

The warm segmentation run sampled 17,339 MiB device usage. Warm metadata sampled 11,509 MiB, with 9,934,209,024 bytes peak PyTorch reserved memory. Device measurements include other workstation GPU allocations and transition overlap in sampling. These measurements favor retiring one model before loading the other on this GPU. A six-request segmentation follow-up stabilized near 17,380 MiB device usage, with warm calls of 1.28–1.77 seconds and identical PNG hashes. Closing the worker returned device usage to 1,805 MiB. Full local measurements are retained in `data/a4-33/baseline.json`, `warm.json` and `repeated-segment.json`.
