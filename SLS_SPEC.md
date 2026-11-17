# SmartListingShutter (SLS) — Product and Engineering Specification

**Status:** MVP pilot scope agreed, 2026-11-07

**Purpose:** Shared source of truth for human contributors and AI coding agents. Update this spec when requirements or decisions change.

## Current milestone — three-shot capture pilot

The operator captures one numbered item as a set of front, label, and back photos, in that order. Opening the studio reserves an item number and requests the camera. The dominant upper preview is accompanied by a selectable position rail with placement guides and captured thumbnails.

- **FR-1 Camera.** Request video on load and allow switching among available cameras without clearing the draft. Show the active device name and expose browser-reported settings and capabilities on hover or focus. Support stop/reconnect and explain permission or device failures.
- **FR-2–3 Capture.** Snap copies the displayed frame at the selected position. Show a one-second freeze and shutter animation. Advance to an empty position. A retake replaces only the selected photo. All scene content is accepted; the pilot bypasses masks and inference. Technical format and size limits still apply.
- **FR-4–5 Metadata and review.** Choose a shape from the category dropdown and up to two suggested or free-text colors. Brand and size accept one suggested or free-text value each. Seed common German-market children’s brands and height-based sizes and retain new values on save. Enable confirmation when all configured positions and required metadata are present. Allow role selection and retakes until confirmation.
- **FR-6 Persistence.** Save all photos and metadata atomically on explicit confirmation, then start the next numbered item. Show a read-only session gallery newest first, with the front as the main image, secondary shots, and metadata pills. Preserve historical front-only listings.
- **FR-7 Extension.** Position definitions drive selection, completion, storage and gallery presentation. Future model integration operates on snapped frames.
- **FR-8 Privacy.** Live capture never retains video or unselected frames. Pending photos stay in browser memory. Persist photos on confirmation. Do not log image contents or use them for training. Development evaluation may retain separately recorded source recordings as described below.

Current pilot acceptance covers automatic camera startup, numbering before capture, independent retakes, shutter feedback, manual metadata, complete-set confirmation, save recovery and newest-first gallery display. Editing confirmed items is out of scope.

## Implementation and storage

The Gradio station keeps the pending photos and metadata in browser memory. The camera requests landscape dimensions up to 2560 × 1440 and prefers native capture. Device and browser negotiation determine the actual dimensions. Snap draws the video frame into a canvas at its intrinsic dimensions. The server checks the PNG format and four-megapixel limit at confirmation.

The ordered positions in `workflow.py` drive the capture slots, required photo set and gallery ordering. The first position is the primary gallery photo. Each item has a stable UUID for idempotent confirmation and a separately reserved display number. Abandoned reservations can leave gaps.

SQLite stores item numbers, confirmed listings and role-keyed photo filenames. Confirm writes the PNG files under a database writer lock and commits the records together. Failed writes are cleaned up; startup removes orphan PNGs after interrupted writes. Legacy listings can display their original front image. The server uses the project's `data/` directory unless `SLS_DATA_DIR` specifies another location.

## Approved development dataset workflow (A4-10)

Record one continuous MP4 or MOV per garment across multiple children's clothing classes. Include placement, front, flip, back, label close-up and removal. Hold each intended view for a few seconds. Store the source clips locally under `./data/videos/` or `./data/dataset1/` under the configured data root.

The development switch (`SLS_DEV_MODE=1`) defaults to off. In development, keep a scrollable filename list fixed to the left viewport edge, autoplay each selected recording muted, and provide native play/pause and seek controls without requesting a camera. Switching recordings requires confirmation to discard an unfinished draft. Listing and serving dataset clips are available only in development mode. Use the existing manual Snap, Retake and Confirm workflow on the displayed frame to create the three-position PNG dataset.

In development mode every item confirmation also writes a per-session `ground_truth_<UTC-session-start>_<session-number>.json` in the dataset folder keyed by source filename, containing metadata, relative image paths and timestamps for front, label and back. Use the session start recorded at first item reservation across reloads, resumed sessions and publication retries. Mark recordings with entries in the current session’s manifest in the list and allow recapturing them. Reconfirming updates that recording and preserves other entries.

Associate each accepted still with its garment, source file, playback timestamp and position. Keep each garment's clips and stills together when splitting the dataset. For label shots, the target includes the attached label and all visible garment fabric. Exclude fingers and visible background, including through neck openings. Check that text readable in the source remains readable in the cutout. Retain source clips and annotate acceptable capture windows on held-out footage for later auto-Snap validation.

## Subsequent inference milestone

A4-18 supplies a standalone CLI benchmark running natively on Windows. Select a session manifest and preserve its source PNGs. Record a reproducible tuning/held-out split grouped by recording under the one-recording-per-garment dataset convention. Pass only image pixels and capture position to adapters. Every candidate/image pair produces an aligned grayscale mask or an explicit failure in a separate run directory. A4-19 adds model adapters and a native-Windows smoke test for each candidate before full comparison. WSL is unavailable on the workstation. The product owner visually selects the pipeline in A4-20 before application integration.

A4-19 runs U²-Net, BiRefNet general and Grounding DINO tiny with SAM 2.1 small in separate local GPU processes. Freeze the checkpoint identities, preprocessing and garment prompt before held-out evaluation. Record model preparation and first-inference time, warm p95 inference latency, device memory baseline/peak and per-frame failures. The initial implementation uses confidence-descending detection order with original query order breaking ties. Benchmark measurements and model-use terms are recorded in `BENCHMARK_REPORT.md`.

Benchmark a local backend on the pilot workstation before integrating it. On the frozen garment frame, use the first detection, validate mask alignment and quality, and generate a transparent garment cutout. Block confirmation and offer retry if segmentation fails in the model-enabled workflow. Preserve original category and color suggestions when the operator edits them. Keep backend calls behind the inference boundary and use synthetic fixtures for tests. Automatic label text recognition, brand and size inference, and shop integration require separate scope decisions.

### Visual selection review (A4-20)

The local review sheet uses fixed anonymous candidate letters across all garments and positions. It preserves native source pixels and mask alpha for light/dark-background inspection. Score correct garment, edges/openings, hands/background removal and attached-label readability by candidate and position. Label readability may be inapplicable when no readable attached label exists in the source. Keep unreviewed pairs pending, count technical failures as rework, and report held-out pass/rework/pending counts separately by position. Preserve representative failures with notes and the frozen candidate identity/settings key alongside exported judgments.

The A4-19 dataset provides 14 held-out garments and 42 held-out views for each of three candidates. Owner judgments and selection are pending. Before integration, replace this pending record with the owner's selected pipeline or reproducible position-specific combination, exact checkpoint/settings, held-out counts, representative failures and trade-offs. A request for another trial must record the proposed changes and retain the current review.

### Model-enabled acceptance criteria

- Use the worker taxonomy in `workflow.CATEGORIES`. Show zero to two proposed colors and any available confidence. Identify uncertain or missing suggestions and let the worker edit them.
- Keep inference off the live preview. Show processing progress after Snap, prevent duplicate processing, and reuse the cutout during metadata edits.
- Verify transparency, foreground presence and alignment against the frozen input. Exercise empty, clipped and misaligned masks with a fake backend. Retain model identifiers and confidence only when useful for review.
- Surface inference and persistence failures. Preserve confirmed records across restart and provide a documented deletion procedure during hardening. Keep credentials and image contents out of logs.

## Pilot decisions

- Use one shared Windows 11 workstation with 26 GB of system memory, an NVIDIA RTX A4500 GPU, and a Logitech C920e webcam. Run capture and storage locally.
- Workers use the workstation without accounts. Filter the saved-items view to the current session. Confirmed records and their images survive session changes and restarts until explicitly deleted.
- Process the snapped still at its native camera resolution up to a tested input cap. Save all confirmed pilot positions as PNGs.
- Track delivery in [SmartListingShutter MVP on Linear](https://linear.app/a4-projects/project/smartlistingshutter-mvp-8954b036cb7a). This file governs requirements.

### Open decisions

- Pilot browser: Vivaldi (selected for A4-8). Garment presentation setup remains open.
- What tested image cap, Snap-to-review latency, and worker-rated quality thresholds are acceptable on the workstation?
- Which local segmentation and classification implementation meets those targets and the shop’s usage terms? Run the workstation benchmark alongside the fixture-based slice and record the approved selection here before integration.
- What export format or shop integration is needed after the MVP?

Resolve these with the product owner before they materially constrain implementation. Until then, prefer local-first storage, a small editable category list, one replaceable inference boundary, and manual Snap.
