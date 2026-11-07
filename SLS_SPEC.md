# SmartListingShutter (SLS) — Initial Product and Engineering Spec

**Status:** MVP pilot scope agreed, 2026-11-05  
**Purpose:** Shared source of truth for human contributors and AI coding agents. Update this spec when requirements or decisions change.

## Current milestone — three-shot capture pilot

The operator captures one numbered item as a set of front, back, and label photos. Opening the studio reserves an item number and requests the camera. The dominant upper preview is accompanied by a selectable position rail with placement guides and captured thumbnails.

- **FR-1 Camera.** Show the selected camera, support stop/reconnect and explain permission or device failures.
- **FR-2–3 Capture.** Snap copies the displayed frame at the selected position. Show a one-second freeze and shutter animation. Advance to an empty position. A retake replaces only the selected photo. All scene content is accepted; the pilot bypasses masks and inference. Technical format and size limits still apply.
- **FR-4–5 Metadata and review.** Enter a category and zero to two colors. Enable confirmation when all configured positions and required metadata are present. Allow role selection and retakes until confirmation.
- **FR-6 Persistence.** Save all photos and metadata atomically on explicit confirmation, then start the next numbered item. Show a read-only session gallery newest first, with the front as the main image, secondary shots, and metadata pills. Preserve historical front-only listings.
- **FR-7 Extension.** Position definitions drive selection, completion, storage and gallery presentation. Future model integration operates on snapped frames.
- **FR-8 Privacy.** Never retain video or unselected frames. Pending photos stay in browser memory. Only confirmed photos are persisted. Do not log image contents or use them for training.

Current pilot acceptance covers automatic camera startup, numbering before capture, independent retakes, shutter feedback, manual metadata, complete-set confirmation, save recovery and newest-first gallery display. Editing confirmed items is out of scope.

## Subsequent inference milestone

The following architecture and inference criteria describe the planned model-enabled workflow. The current UI milestone uses the capture requirements above.

## 5. Proposed architecture

Keep the UI, workflow, inference, and persistence separable:

```text
Browser camera
    ↓
Gradio UI (plain preview, Snap, review, saved items)
    ↓
Listing workflow (validate, segment/cut out, suggest, confirm)
    ├── Inference implementation (local or remote)
    └── SQLite + local image files
```

- **Shape:** Start as one Python application (a modular monolith), one Gradio process, one inference implementation, SQLite, and a managed local image directory. Do not split services or add deployment infrastructure for hypothetical scale.
- **UI:** Gradio layout and event handlers collect input and display status/results. Call workflow functions; do not call the model or issue SQL from UI callbacks.
- **Workflow:** A small module coordinates the explicit state sequence (preview → snapped → processed/reviewing → confirmed or discarded), validates edits, and reports errors. Use simple functions unless state genuinely needs a long-lived object.
- **Inference:** Keep a narrow, typed boundary around the chosen backend. The operation should provide a garment mask and structured category/color suggestions, either in one request or separate calls as appropriate for the selected model. Keep backend-specific details inside its implementation; avoid a generic plugin framework.
- **Image processing:** Apply the mask to the exact snapped frame and save a cutout with transparency. Preserve mask/alpha edges at useful quality; do not replace the background with a solid color in the saved listing image. The UI may show transparency on a checkerboard or neutral preview surface.
- **Storage:** Use SQLite for listing metadata and a local directory for processed images. Keep access in a small storage module with concrete operations, not a generic repository framework. Use stable IDs and safe filenames. Define cleanup/recovery for a file write that succeeds before a database write fails.
- **Composition root:** `app.py` (or `create_app()`) constructs the Gradio UI, workflow dependencies, inference client, and storage. Avoid model calls, database initialization with destructive effects, or other costly work as import side effects.

### Suggested minimal initial layout

```text
app.py                    # composition root and Gradio app
workflow.py               # capture/review/confirm operations
inference.py              # result types and one backend boundary/implementation
storage.py                # SQLite metadata and local image operations
tests/
```

Split modules further only when their size or a real second implementation justifies it. Do not create empty abstractions in advance.

## 6. Initial data contract

Persist at least:

- `id`: stable unique identifier.
- `status`: `confirmed` for MVP saved items; room for `draft` if drafts are later persisted.
- `category`: one of `top`, `t-shirt`, `bodysuit`, `sweater/sweatshirt`, `trousers/leggings`, `shorts`, `dress`, `skirt`, `outerwear`, or `other`.
- Session identifier for filtering the saved-items view.
- `colors`: ordered list of zero to two color names.
- `front_image_path` (or storage key): reference to the saved, background-removed, alpha-capable front image.
- `created_at`, `updated_at`.
- `suggestions`: optional original model suggestions and confidence for audit/review.
- `model_id` and `model_version`: optional provenance when available.
- Segmentation provenance (for example, model identifier and confidence) only if useful for debugging/review; never store the raw camera frame by default.

Represent later views as image roles (for example `front`, `back`, `label`) rather than adding unrelated image columns. Brand and size are optional future fields; do not fabricate them in the MVP.

## 7. Quality and operational requirements

- Keep the camera preview responsive. Segmentation/inference must not freeze the interface; show progress after Snap.
- Show progress while processing a snapped frame and allow a safe retry. Prevent concurrent processing or duplicate confirmation for the same pending capture.
- Validate that the mask is aligned with the snapped frame and that the garment is not substantially clipped; show a retry prompt when quality checks fail.
- Make model, camera, validation, and persistence errors visible to the worker and actionable in logs.
- Use configuration/environment variables for backend selection, endpoints, storage paths, and secrets. Never commit credentials.
- Keep inference and persistence testable with fakes; automated tests must not require a physical camera or paid model service.
- Set image-size/type limits and validate inputs before storage or inference. Validate the output image dimensions, alpha channel, and non-empty foreground mask.
- Avoid unnecessary image retention. Provide a documented way to delete saved listings and their images.
- Target the project's supported Python version and pin new dependencies only when required.

## 8. Acceptance criteria for the MVP

1. A worker can start the app, grant camera access, and see an active preview.
2. The live preview runs without inference. Snap freezes the displayed frame before detection starts.
3. Snap produces a reviewable front image with the background transparent and only the garment as foreground. The mask corresponds to the snapped frame.
4. A successful inference result displays a category and no more than two color suggestions; uncertain or missing fields are clearly identified.
5. The worker can edit suggestions and confirm, retry, or discard without creating an unintended saved listing.
6. A confirmed listing and its processed image remain available after restarting the app.
7. Camera, segmentation, inference, or storage failure is visible; no failed operation appears to have succeeded and no unsegmented image is saved as a listing.
8. Tests cover workflow state transitions, mask/cutout validation, color/category validation, duplicate processing/confirmation protection, partial persistence failure, and persistence using a temporary database and fake inference backend.

## 9. Delivery sequence for AI agents

Implement in small, reviewable steps:

For the first runnable application (A4-5), use a synthetic T-shirt still with deterministic fake inference. Explicit Snap opens an in-memory review; edits reuse its cutout, Retry processes the selected still again, and Discard clears it. Unsupported uploads must offer recovery through the sample. Durable confirmation follows in A4-7.

1. **Small vertical slice:** Establish the minimal app, workflow, storage, and tests. Use an uploaded still or test fixture with a fake segmentation/classification result. Review/edit, confirm, and persist a transparent cutout plus metadata.
2. **Camera and Snap:** Add Gradio camera preview and explicit Snap action. Confirm that the snapped frame and mask stay aligned; test camera behavior in the target browser/device.
3. **Segmentation and cutout:** Integrate one segmentation implementation, produce a quality-checked transparent cutout, and evaluate edge quality on representative garments/backgrounds.
4. **Metadata inference:** Add category/color suggestions behind the small inference boundary and evaluate accuracy on representative children's clothing. Keep worker review mandatory.
5. **Hardening:** Exercise latency, poor masks, retries, failure cleanup, deletion, restart recovery, and privacy/storage limits.
6. **Later features:** Add brand/size recognition only as a separate spec change with review and acceptance criteria.

For each step, agents should read this spec and relevant existing code first, make the smallest complete change, add or update targeted tests, run those tests, and report assumptions, changed files, and validation results. Do not silently expand scope or introduce a model/vendor, cloud database, service split, framework of abstractions, or shop integration without approval.

## 10. Pilot decisions

- Use one shared Windows 11 workstation with 26 GB of system memory, an NVIDIA RTX A4500 GPU, and a Logitech C920e webcam. Run inference and storage locally.
- Workers use the workstation without accounts. Filter the saved-items view to the current session. Confirmed records and their images survive session changes and restarts until explicitly deleted.
- Process the snapped still at its native camera resolution up to a tested input cap. Save all confirmed pilot positions as PNGs.
- Track delivery in [SmartListingShutter MVP on Linear](https://linear.app/a4-projects/project/smartlistingshutter-mvp-8954b036cb7a). This file governs requirements.

### Open decisions

- Pilot browser: Vivaldi (selected for A4-8). Garment presentation setup remains open.
- What tested image cap, Snap-to-review latency, and worker-rated quality thresholds are acceptable on the workstation?
- Which local segmentation and classification implementation meets those targets and the shop’s usage terms? Run the workstation benchmark alongside the fixture-based slice and record the approved selection here before integration.
- What export format or shop integration is needed after the MVP?

Resolve these with the product owner before they materially constrain implementation. Until then, prefer local-first storage, a small editable category list, one replaceable inference boundary, manual Snap, and a transparent garment cutout.
