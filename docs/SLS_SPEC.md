# SmartListingShutter (SLS) — Product and Engineering Specification

**Status:** Capture pilot implemented. A4-12 metadata and benchmark scope revised, 2026-11-18.

**Purpose:** Shared source of truth for human contributors and AI coding agents. Update this spec when requirements or decisions change.

## Current milestone — three-shot capture pilot

The operator captures one numbered item as a set of front, label, and back photos, in that order. Opening the studio reserves an item number and requests the camera. The dominant upper preview is accompanied by a selectable position rail with placement guides and captured thumbnails.

- **FR-1 Camera.** Request video on load and allow switching among available cameras without clearing the draft. Show the active device name and expose browser-reported settings and capabilities on hover or focus. Support stop/reconnect and explain permission or device failures.
- **FR-2–3 Capture.** Snap copies the displayed frame at the selected position. Show a one-second freeze and shutter animation. Advance to an empty position. A retake replaces only the selected photo. Process each frozen frame once through the selected background-removal provider (local BiRefNet by default) and display its cutout. Show per-position progress and allow retry of the same raw pixels or retake on failure. Technical format and size limits still apply.
- **FR-4–5 Metadata and review.** Choose a shape from the category dropdown and up to two suggested or free-text colors. Brand and size accept one suggested or free-text value each. Seed common German-market children’s brands and height-based sizes and retain new values on save. Enable confirmation when all current configured positions have successful cutouts and required metadata is present. Verify processing receipts against the current raw frames at confirmation. Allow role selection and retakes until confirmation.
- **FR-6 Persistence.** Save all three approved RGBA cutouts and metadata atomically on explicit confirmation, then start the next numbered item. Show a read-only session gallery newest first, with the front as the main image, secondary shots, and metadata pills. Preserve historical front-only listings.
- **FR-7 Extension.** Position definitions drive selection, completion, storage and gallery presentation. Future model integration operates on snapped frames.
- **FR-8 Privacy.** Live capture never retains video or unselected frames. Pending photos stay in browser memory. Persist photos on confirmation. Do not log image contents or use them for training. Development evaluation may retain separately recorded source recordings as described below.

Current pilot acceptance covers automatic camera startup, numbering before capture, independent retakes, shutter feedback, manual metadata, complete-set confirmation, save recovery and newest-first gallery display. Editing confirmed items is out of scope.

## Inference provider selection

The server selects background removal and metadata extraction independently. Both default to local models. When configured, Photoroom receives a single selected frame for background removal. SLS applies only its aligned alpha mask to the frozen source. OpenAI or Anthropic receives prepared cutouts and the shop schema on explicit metadata extraction. The station identifies external destinations before capture. API keys stay on the server. Provider failures use the existing retry flow.

## Implementation and storage

The Gradio station keeps the pending photos and metadata in browser memory. The camera requests landscape dimensions up to 2560 × 1440 and prefers native capture. Device and browser negotiation determine the actual dimensions. Snap draws the video frame into a canvas at its intrinsic dimensions. The server checks the PNG format and four-megapixel limit at confirmation.

The ordered positions in `workflow.py` drive the capture slots, required photo set and gallery ordering. The first position is the primary gallery photo. Each item has a stable UUID for idempotent confirmation and a separately reserved display number. Abandoned reservations can leave gaps.

SQLite stores item numbers, confirmed listings and role-keyed photo filenames. Confirm writes the PNG files under a database writer lock and commits the records together. Failed writes are cleaned up; startup removes orphan PNGs after interrupted writes. Legacy listings can display their original front image. The server uses the project's `data/` directory unless `SLS_DATA_DIR` specifies another location.

## Approved development dataset workflow (A4-10)

Record one continuous MP4 or MOV per garment across multiple children's clothing classes. Include placement, front, flip, back, label close-up and removal. Hold each intended view for a few seconds. Store the source clips locally under `./data/videos/` or `./data/dataset1/` under the configured data root.

The development switch (`SLS_DEV_MODE=1`) defaults to off. In development, keep a scrollable filename list fixed to the left viewport edge, autoplay each selected recording muted, and provide native play/pause and seek controls without requesting a camera. Switching recordings requires confirmation to discard an unfinished draft. Listing and serving dataset clips are available only in development mode. Use the existing manual Snap, Retake and Confirm workflow on the displayed frame to create the three-position PNG dataset.

In development mode every item confirmation also writes a per-session `ground_truth_<UTC-session-start>_<session-number>.json` in the dataset folder keyed by source filename, containing metadata, relative image paths and timestamps for front, label and back. Use the session start recorded at first item reservation across reloads, resumed sessions and publication retries. Mark recordings with entries in the current session’s manifest in the list and allow recapturing them. Reconfirming updates that recording and preserves other entries.

Associate each accepted still with its garment, source file, playback timestamp and position. Keep each garment's clips and stills together when splitting the dataset. For label shots, the target includes the attached label and all visible garment fabric. Remove visible background, including through neck openings. Items will be placed on a hanger or laid on a flat surface, with no humans in the shots. The owner's 2026-11-17 decision removes hand removal from the segmentation requirements and acceptance criteria. Check that text readable in the source remains readable in the cutout. Retain source clips and annotate acceptable capture windows on held-out footage for later auto-Snap validation.

## Subsequent inference milestone

A4-18 supplies a standalone CLI benchmark running natively on Windows. Select a session manifest and preserve its source PNGs. Record a reproducible tuning/held-out split grouped by recording under the one-recording-per-garment dataset convention. Pass only image pixels and capture position to adapters. Every candidate/image pair produces an aligned grayscale mask or an explicit failure in a separate run directory. A4-19 adds model adapters and a native-Windows smoke test for each candidate before full comparison. WSL is unavailable on the workstation. The product owner selected BiRefNet general in A4-20 for application integration, as recorded below.

A4-19 runs U²-Net, BiRefNet general and Grounding DINO tiny with SAM 2.1 small in separate local GPU processes. Freeze the checkpoint identities, preprocessing and garment prompt before held-out evaluation. Record model preparation and first-inference time, warm p95 inference latency, device memory baseline/peak and per-frame failures. The initial implementation uses confidence-descending detection order with original query order breaking ties. Benchmark measurements and model-use terms are recorded in `BENCHMARK_REPORT.md`.

Benchmark a local backend on the pilot workstation before integrating it. On the frozen garment frame, run the selected BiRefNet configuration, validate mask alignment and quality, and generate a transparent garment cutout. Block confirmation and offer retry if segmentation fails in the model-enabled workflow. Preserve original metadata suggestions when the operator edits them. Keep backend calls behind the inference boundary and use synthetic fixtures for tests. A4-12 includes label OCR for brand and size as defined below. Shop integration remains an open decision.

### Searchable garment metadata and model selection (A4-12)

Generate structured, worker-editable metadata from approved cutouts to enable granular searches and relevant listing matches. This is the next implementation milestone. The fields below extend FR-4–5 and FR-7.

The annotation schema is predefined for dataset preparation.

| Field | Type | Source and meaning |
| --- | --- | --- |
| `category` | string | Front/back cutouts, using `workflow.CATEGORIES`. Keep the GUI label Shape. |
| `colors` | string array | One or two main foreground garment colors. Ignore background and small incidental accents. |
| `brand` | string | OCR from the label cutout, with editable review. Retained from the previously agreed scope. |
| `size` | string array | Label OCR followed by matching against the size options list. Use `["unknown"]` when undetermined. Preserve observed OCR text separately for review. |
| `patterns` | string array | At most two pattern values, for example `["zebra"]` or `["stripes"]`. |
| `prints` | string array | A single flat list of applicable hierarchy values, for example `["Paw Patrol", "Chase"]`. |

#### Pattern and print values

Store pattern values directly as strings with a maximum of two entries. Flatten applicable print hierarchy values into the same list, so recognizable Chase artwork can produce `["Paw Patrol", "Chase"]`. Include names only when supported by visible evidence. A garment can have both patterns and prints.

Preserve original suggestions, source positions, model/configuration identity, OCR evidence and uncertainty separately from field values. Record missing annotations explicitly so an unreviewed value is distinguishable from observed absence. Match size OCR to the options list and retain meaningful ranges and units in the evidence text. An undetermined size is `["unknown"]`.

#### Benchmark dataset

The benchmark dataset is the collection of garment images paired with reviewed expected metadata used to evaluate extraction models.

Use cutouts generated by the existing BiRefNet capture pipeline and public dataset pictures containing exactly one garment. For public source pictures, record single-garment eligibility and apply the approved cutout pipeline. Exclude outfits, collages and multi-garment images. Record source URLs, dataset versions, use terms, source/image hashes, garment identity, capture position and cutout configuration. Keep evaluation assets local.

Annotate category, main colors, brand/size where the label is readable, patterns and prints. Missing dataset labels are unscored until reviewed. Local label close-ups provide OCR examples. Public pictures without readable labels contribute to the applicable visual fields and abstention checks. Include patterned garments, branded character prints, unreadable labels, plain garments and the t-shirt/top distinction.

Keep every view, duplicate and variant of a garment in one split, including duplicate garments across sources. Freeze a reproducible tuning/held-out split. Adapters receive cutout pixels and capture positions. Keep annotations, filenames and source identity out of model inputs. Freeze candidate revisions, prompts, preprocessing and decoding settings before held-out evaluation.

#### Comparison and selection

Compare at least two viable local candidate configurations using the same inputs on native Windows and the RTX A4500. A configuration may combine a vision model with a dedicated OCR component. Record exact model revisions/checkpoint hashes, dependencies, use terms, settings and failures. Measure cold preparation, warm p95 latency and peak memory, including resource interaction with the existing BiRefNet session.

Report category accuracy, color/pattern/flattened-print set precision/recall/F1, brand OCR quality, size option-match accuracy and OCR character error rate. Document normalization without discarding meaningful size units or ranges. Report field coverage, abstentions, unsupported named-entity predictions and worker correction counts. Keep missing labels outside accuracy denominators and report denominators explicitly. Break down results by local/public source and readable-label cases.

Select the model configuration using measured field quality, correction effort, latency, memory and use terms. Record the decision and trade-offs before enabling production suggestions. Verification covers field-level benchmarking and application end-to-end behavior.

#### Integration acceptance

Run suggestions on approved cutouts after Snap. Front/back provide category, colors, patterns and prints. Label OCR provides brand and size. Metadata edits reuse the existing cutouts. Retakes invalidate dependent suggestions. Discard stale inference responses and preserve worker edits made while inference runs. Show missing/uncertain suggestions and allow manual correction following metadata inference failures.

Validate and atomically save final fields and original suggestions with the approved images. Newly confirmed items require one or two colors. Support size arrays and size-option matching throughout the controls, storage and gallery. Preserve historical scalar sizes and optional-color records through compatible reads/migration. Add editable pattern/print controls and include their values in saved metadata and the gallery. Verify live capture, replay, retries, retakes, worker corrections, failed/idempotent saves and restart behavior. Dataset curation, model comparison, model selection and application integration are outstanding at this requirements revision.

#### Consolidated delivery tracking

Keep the remaining implementation grouped into three delivery units with dependencies in this order.

1. A4-24 prepares the benchmark dataset using the predefined annotation schema.
2. A4-25 builds the runner, benchmarks candidates and records model selection in one PR, incorporating A4-26.
3. A4-27 implements the backend, studio/storage integration and end-to-end verification in one PR, incorporating A4-28 and A4-29.

A4-12 tracks completion of the working feature. Requirements revisions continue in the existing PR #13.

#### Dataset preparation implementation (A4-24)

`metadata_dataset.py` consumes the predefined annotations and explicit per-view source hashes from `metadata_dataset_selection.json`. It validates types/cardinalities, reviewed single-garment eligibility, source provenance, size options and duplicate grouping before producing approved native-size BiRefNet cutouts. It publishes a complete version directory containing images, a manifest, a coverage report and a static review page. Failed preparation leaves the requested output absent.

Use stable garment groups across views, recordings and variants. Exact duplicate source pixels across groups are rejected. Retain prior group assignments with `--previous` when extending the dataset. The initial selection freezes seven tuning and three held-out garments. New groups receive a deterministic seed-24 hash split with an 80% tuning threshold. Explicit initial assignments support curated small samples. Missing annotations use `null` and are unscored. Empty reviewed pattern/print arrays mean observed absence. Size `unknown` is an explicit reviewed abstention target.

The first prepared version contains four local garments with three views each and six reviewed isolated public product images from Fashion Product Images (Small), version 1. It covers five categories and includes label OCR and Paw Patrol print hierarchy examples. Public images are 60 × 80 pixels and their fine print identities/brands remain unscored. The selection records publisher-declared MIT terms, archive/member hashes and provenance. Annotations were visually reviewed by Codex, including corrections to replay-form values. The review page supports owner inspection. Broader category/pattern coverage and additional label examples remain gaps. On 2026-11-18 the owner took over supplying the remaining dataset images.

The owner requested the Windows shortlist from the Garment AI Models Compare chat for A4-25. Evaluate Qwen3-VL-4B Instruct, Qwen3-VL-8B Instruct with 4-bit quantization, and Fashion Florence. Verify revisions, native-Windows execution, schema/OCR coverage and resource interaction with BiRefNet during benchmarking. [Qwen3-VL-4B](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct), [Qwen3-VL-8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct), [Fashion Florence](https://huggingface.co/anushreeberlia/fashion-florence)

The owner supplied the completed offline dataset on 2026-11-19, with 29 item directories, 29 populated nested `garment` annotations and 80 JPEGs. `import_offline_dataset.py` uses `offline_dataset_review.json` to pin the source hashes and reviewed view/field mappings. It preserves the source annotations, uses observed size labels instead of estimated equivalents, and supports repeated label captures. The combined selection includes the initial sample for 39 capture records and 38 garment groups. The recaptured fox sweatshirt shares its historical group. Comparisons use one record per group, preferring the offline capture. Review mappings and split assignment are frozen before held-out inference.

#### Metadata model selection (A4-25)

The 2026-11-19 native-Windows comparison selected Qwen3-VL-8B-Instruct revision `0c351dd01ed87e9c1b53cbc748cba10e6187ff3b` with NF4, double quantization and BF16 compute for editable metadata suggestions. Use batch one, all available cutout views, alpha-bounds cropping, a white composite, aspect-preserving maximum 1024-pixel images, the prompt in `sls/inference/vision.py`, greedy decoding and a maximum of 384 new tokens. Model assets are local and revision-pinned by `metadata_assets.py`. Dependencies are pinned in `requirements-benchmark.txt`.

The frozen dataset provides 31 tuning and seven held-out garment groups. Qwen 8B and Qwen 4B tied at 44 tuning field corrections. The selected configuration required ten corrections across 38 held-out fields, with 5/7 category matches, 6/7 exact-color matches, 4/5 brand matches and 7/7 size matches. Its held-out warm p95 was 12.38 seconds and total-device memory peaked at 11.91 GiB. Qwen 4B required eleven held-out corrections and ran faster, while Fashion Florence left required fields unsupported. The choice prioritizes observed category/color performance and memory headroom. Small-sample uncertainty and the lower print F1 are recorded in `METADATA_BENCHMARK_REPORT.md`.

Use sequential GPU worker lifecycles for BiRefNet and metadata. Four measured BiRefNet handoffs succeeded and worker exit released GPU memory. A4-27 must verify capture, retake and retry handoffs with visible initialization/progress state. Preserve original predictions and raw size OCR, validate against the options list, and provide editable field review. Character identity and flattened hierarchy completeness remain known limitations. Full predictions, corrections, coverage, local/public breakdowns, size OCR CER and settings are retained under `data/metadata-benchmarks/held-out-v1` and `data/metadata-benchmarks/tuning-v2-*`.

### Visual selection review (A4-20)

The local review sheet uses fixed anonymous candidate letters across all garments and positions. It preserves native source pixels and mask alpha for light/dark-background inspection. Score correct garment, edges/openings, background removal and attached-label readability by candidate and position. Label readability may be inapplicable when no readable attached label exists in the source. Keep unreviewed pairs pending, count technical failures as rework, and report held-out pass/rework/pending counts separately by position. Preserve representative failures with notes and the frozen candidate identity/settings key alongside exported judgments.

#### Owner decision — 2026-11-17

The owner selected **Candidate A, BiRefNet general**, for front, label and back. The review identity key maps A to `birefnet`, B to `u2net` and C to `grounded_sam2`. The owner judged A better at difficult edges and found its edges sharper. C performed best at hand removal. The revised capture setup uses a hanger or flat surface with no humans in frame, removing hand removal as a selection criterion.

Use the evaluated `benchmark_models:birefnet` configuration for integration. The checkpoint is BiRefNet general epoch 244 ONNX, SHA-256 `58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c`. Process RGB input at 1024 × 1024 with Lanczos resizing, scale by the image maximum, and apply ImageNet mean `[0.485, 0.456, 0.406]` and standard deviation `[0.229, 0.224, 0.225]`. Use float32 and batch size one. Apply sigmoid to logits clipped to [-80, 80], min-max normalize to an 8-bit grayscale mask, and restore native dimensions with Lanczos. Preserve grayscale alpha. ONNX Runtime uses CUDA with CPU fallback, four CPU intra-op threads and heuristic cuDNN convolution selection. The benchmark requires the CUDA provider to initialize. The pinned environment and checkpoint provenance are recorded in `requirements-benchmark.txt` and `BENCHMARK_REPORT.md`.

The measured trade-offs are a 12.92 s cold-model time, 821 ms warm p95 and 17.29 GiB peak device VRAM on the RTX A4500. BiRefNet used the most memory of the evaluated candidates. The owner selected its difficult-edge quality with these recorded runtime costs.

The dataset has 14 held-out garments and 42 held-out views per candidate. The owner's exported review contains partial criterion ratings. Its original combined hands/background rubric produces the following historical counts, with zero technical failures in every row. The owner's selection is recorded above, and incomplete pair ratings retain their pending status.

| Candidate | Position | Pass | Rework | Pending |
| --- | --- | --- | --- | --- |
| A — BiRefNet | Front | 0 | 0 | 14 |
| A — BiRefNet | Label | 0 | 0 | 14 |
| A — BiRefNet | Back | 0 | 0 | 14 |
| B — U²-Net | Front | 0 | 2 | 12 |
| B — U²-Net | Label | 0 | 3 | 11 |
| B — U²-Net | Back | 0 | 1 | 13 |
| C — Grounded SAM 2 | Front | 0 | 3 | 11 |
| C — Grounded SAM 2 | Label | 0 | 1 | 13 |
| C — Grounded SAM 2 | Back | 0 | 0 | 14 |

Representative recorded failures include C's missing top in `0030-front`, B's garment rework in `0056-label`, and edge rework for B and C in `0071-front` and `0067-front`. The review export is attached to PR #9, with export timestamp `2026-11-17T14:37:18.707Z` and review ID `d4669d84d0169dad195c3a08c92b18f715755bdbbeae541a74811e7c79b91da2`.

### Transparent garment inference boundary (A4-21)

`inference.segment` returns a native-size RGBA image for a frozen front, label or back frame. `inference.segment_png` encodes that image as PNG bytes for its caller. Both use the approved BiRefNet configuration with lazy local checkpoint verification and initialization, reuse one session per process, and serialize calls to that session. Frame size is limited to four megapixels. The adapter receives only a disposable RGB image with embedded metadata cleared and its capture position.

Apply the aligned grayscale mask directly as alpha while retaining every frozen RGB pixel. Preserve soft alpha values, internal openings, fabric color and readable label text. Frame-edge contact is allowed, including label close-ups. Missing, wrong-mode, misaligned, empty or uniform masks produce an explicit retry error. GPU initialization and inference errors also produce retry errors, and failed initialization can be attempted again. The existing sample review path shares the alpha-compositing checks.

The caller owns persistence of the resulting PNG. Live/replay Snap and Retake call this boundary in A4-22. A4-23 persists approved cutouts and exposes them in the gallery.

### Model-enabled acceptance criteria

- Use the worker taxonomy in `workflow.CATEGORIES`. Require one or two main colors for new confirmations under A4-12. Identify uncertain or missing suggestions and let the worker supply corrections.
- Keep inference off the live preview. Show processing progress after Snap, prevent duplicate processing, and reuse the cutout during metadata edits.
- Verify transparency, foreground presence and alignment against the frozen input. Exercise empty, clipped and misaligned masks with a fake backend. Retain model identifiers and confidence only when useful for review.
- Surface inference and persistence failures. Preserve confirmed records across restart and provide a documented deletion procedure during hardening. Keep credentials and image contents out of logs.

## Pilot decisions

- Use one shared Windows 11 workstation with 26 GB of system memory, an NVIDIA RTX A4500 GPU, and a Logitech C920e webcam. Run capture and storage locally.
- Workers use the workstation without accounts. Filter the saved-items view to the current session. Confirmed records and their images survive session changes and restarts until explicitly deleted.
- Process the snapped still at its native camera resolution up to a tested input cap. Save all confirmed pilot positions as PNGs.
- Track delivery in [SmartListingShutter MVP on Linear](https://linear.app/a4-projects/project/smartlistingshutter-mvp-8954b036cb7a). This file governs requirements.

### Open decisions

- Pilot browser is Vivaldi (selected for A4-8). Garment presentation uses a hanger or flat surface with no humans in frame (owner decision in A4-20).
- What tested image cap, Snap-to-review latency, and worker-rated quality thresholds are acceptable on the workstation?
- Which metadata/OCR configuration meets the A4-12 field-quality benchmark, workstation targets and use terms? Segmentation uses the owner-selected BiRefNet configuration recorded above.
- What export format or shop integration is needed after the MVP?

Resolve these with the product owner before they materially constrain implementation. Until then, prefer local-first storage, a small editable category list, one replaceable inference boundary, and manual Snap.

### Snap and Retake processing (A4-22)

Live capture and development replay share per-position processing state. A retake replaces its state and raw frame. Responses are applied only while their original state is still current, so retakes, new items and recording changes discard stale results. Metadata edits operate independently of inference. Retry reuses the frozen raw frame. Preserve raw stills and timestamps for the existing development ground-truth export. Processing receipts bind successful inference to raw pixels, position, item and session for the lifetime of the app process. After an app restart, reload and recapture pending frames. A4-23 persists all approved cutouts and displays the stored images in the gallery.

### Processed gallery persistence (A4-23)

### Editable metadata integration (A4-27)

After three approved cutouts complete, the studio invokes the selected frozen Qwen8B adapter through a serialized subprocess boundary. Each GPU request exits before the next starts, including retakes and retries. This implementation trades repeated initialization latency for the measured process-exit resource release. All three views reach the frozen prompt together, retaining the benchmark's known cross-view association limitations.

The response separates normalized fields, original predictions, raw output, size OCR, source positions, intended field sources, configuration identity and timings. Confidence is unavailable. OCR is matched to built-in and saved size options. Unknown size uses `["unknown"]`. Worker edits survive inference and retakes. Automatic values are invalidated on retake. Request identities reject responses from earlier drafts or recordings. A signed receipt binds original suggestions to the approved cutouts, item and session.

New studio confirmations require one or two colors and flat string arrays for sizes, patterns and prints, with at most two patterns. Final values and original suggestions commit with images in the existing transaction. Correction counts compare all six normalized fields, ignoring array order. Manual saves without suggestions have no correction count. Additional JSON columns preserve historical scalar sizes and optional colors on reads. Replay exports include size arrays, patterns and prints.

Confirmation verifies receipts binding each raw frame and approved cutout to its position, item and session. Decode cutouts as RGBA and preserve their native dimensions, RGB pixels and nonuniform alpha. Commit front, label and back PNGs with metadata in the existing writer-locked transaction, cleaning every newly written file on failure. In replay, also commit separate RGB raw stills referenced by `item_raw_photos` for durable ground-truth publication. Recovery retains files referenced by either photo table and removes interrupted orphan files. Older publication jobs use their existing photo records. Gallery responses use saved cutouts, ordered front, label, back by the shared position definitions. Existing RGB and front-only listings remain readable.

## Server-side diagnostics (A4-30)

Live and replay startup persist timestamped rotating diagnostic logs under the configured data root's `logs` directory and emit diagnostic events to the terminal. Metadata extraction and segmentation callbacks receive generated request IDs linking their start, completion or exception to GPU-worker events. Diagnostics include GPU wait and execution durations, worker exit codes, stderr on failure or timeout, and callback exception tracebacks. Existing retry and correction behavior is preserved. Request IDs propagate into background draft jobs, whose start, completion and failure events include the job ID. Diagnostic events omit callback payloads, images, receipts and prediction results. Separate per-process files support simultaneous app instances.

## Explicit capture review (A4-32)

Capture review supersedes automatic advancement and automatic metadata extraction. Keep the frozen frame visible during processing and show the resulting cutout until the operator selects another position. Metadata generation requires an explicit action with three ready cutouts. Show editable metadata only after successful extraction. Failed extraction requires retry before confirmation. Empty pattern and print arrays use No pattern and No print placeholders.

## Backend draft lifecycle (A4-31)

Raw captures and cutouts persist as versioned draft files. Metadata generation and confirmation resolve opaque references scoped to the item and session, rejecting stale capture sets. Processing returns a job ID for polling and reconnecting. Duplicate requests reuse running or completed jobs, failures support retry, and interrupted workers are detected after restart. Confirmation remains idempotent and permanent files survive draft cleanup. Retain inactive drafts and replaced versions for 24 hours, cleaning on startup and draft creation while protecting active workers. The tab stores draft references to recover after reload.

## Inference lifecycle and profiling (A4-33)

Reuse one subprocess for consecutive requests of the same model. Retire the subprocess on a model-kind or interpreter change, after 30 idle seconds, or following inference failure, crash or timeout. Retain the cross-instance GPU lock throughout the worker lifetime. Release the old process before loading a different model. Refresh metadata size options for each request while retaining the loaded model. Preserve approved checkpoints, preprocessing, prompt semantics, output token limit and deterministic generation. Expose stage timing, warm/cold state, metadata token counts and PyTorch peak-memory measurements in server diagnostics. A one-shot environment mode supports comparison and fallback. Cold model switching remains an initialization cost.
