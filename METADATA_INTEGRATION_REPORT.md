# A4-27 verification

Verified on the Windows workstation on 2026-11-20.

## Automated checks

All 75 Python tests and 21 JavaScript tests passed. Python compilation and Git whitespace checks passed. Coverage includes live/replay callbacks, missing label text and exact size-option matching, flat prints and pattern limits, initialization failures and retries, stale responses after retakes/recording changes/new items, edits during inference, suggestion receipt tampering, atomic failed saves, idempotent saves, legacy scalar sizes and optional colors, gallery arrays and restart reads.

## Real local-model smoke

`studio_smoke.py --output data/studio-smoke/a4-27-v1` ran through the studio callbacks with the benchmark Python environment selected by `SLS_INFERENCE_PYTHON`. Both live and replay paths processed the reviewed Paw Patrol shorts. Seven real BiRefNet requests and four Qwen8B NF4 requests completed, including segmentation after metadata and repeated metadata extraction. Corrected metadata, original outputs and images survived storage restart. Duplicate confirmation produced one listing. Replay publication completed.

BiRefNet request times ranged from 13.00 to 25.73 seconds. Metadata requests took 97.01, 48.42, 44.41 and 44.70 seconds including process startup and model loading. Each worker exited before the next GPU request began.

Both saved predictions matched category, colors, brand, size and patterns. Prints contained Paw Patrol and Skye, omitting Everest. Applying the reviewed annotation produced one corrected field. The full raw outputs, configuration, OCR evidence and timings are retained locally in `data/studio-smoke/a4-27-v1/evidence.json` alongside isolated live/replay stores.

## Limitations

This smoke uses recorded stills through the normal callbacks. Physical webcam capture and browser visual acceptance were not rerun. Unreadable-label abstention and zebra/Chase arrays were tested with deterministic fixtures. The real-model smoke covers one garment, with broader quality evidence in `METADATA_BENCHMARK_REPORT.md`. The selected all-view prompt can associate label identities with artwork, and confidence is unavailable. Workers must review suggestions. Process-per-request loading adds latency, as measured above.
