# A4-25 metadata model comparison

Evaluated on 2026-11-19 using native Windows, an NVIDIA RTX A4500 with 20 GB VRAM, Python 3.12 and `requirements-benchmark.txt`.

## Dataset and method

The A4-24 manifest is `data/metadata-datasets/a4-24-offline-v1/manifest.json`. It contains 39 records, 98 approved BiRefNet cutouts and 38 distinct garment groups. Evaluation uses one record per group, preferring the owner's new offline record for the recaptured fox sweatshirt. The resulting 38 evaluation records have 95 views. The frozen split contains 31 tuning garments and seven held-out garments. The held-out set contains five local garments and two public product images. All views of each garment share a split.

The owner supplied 29 item folders with 80 JPEGs and nested `annotations.json` metadata. Both initially empty annotation files were completed before dataset preparation. Source annotations and pictures are hash-bound. Category mappings, main-color choices and simple pattern/print labels are recorded in `offline_dataset_review.json`. Six public examples use 60 × 80 source pictures and have limited fine-detail coverage. The small held-out sample supports this workstation selection with limited evidence about broader garment populations.

Only pixels, view roles, the schema and shared options reach the adapters. The same alpha-bounds crop, white composite and aspect-preserving maximum 1024-pixel preprocessing applies to every candidate. Qwen receives all views together. Florence uses its documented fashion-tag prompt on garment views and `<OCR>` on label views. It keeps the first garment view's fashion tags and retains all per-view raw outputs.

Smoke tests exercised all three candidates. Tuning added simple color vocabulary guidance and defined `ocr_text` as verbatim size text. The completed tuning results are retained under `data/metadata-benchmarks/tuning-v2-*`. The earlier incomplete `tuning-v1-qwen4b` run and smoke outputs are retained as diagnostics. Error preservation and schema diagnostics were added before held-out execution without changing model prompts or decoding. Held-out configurations pin code hashes, model-file hashes, the dataset hash and dependencies in each candidate's `config.json`.

## Configurations

| Candidate | Revision | Inference settings |
|---|---|---|
| Qwen3-VL-4B-Instruct | `ebb281ec70b05090aa6165b016eac8ec08e71b17` | BF16, CUDA, batch one, greedy, maximum 384 new tokens |
| Qwen3-VL-8B-Instruct | `0c351dd01ed87e9c1b53cbc748cba10e6187ff3b` | NF4, double quantization, BF16 compute, CUDA, batch one, greedy, maximum 384 new tokens |
| Fashion Florence | `3d4728c18cfe0a84d9930d851e1ad3577466700d` | FP16, CUDA, three beams, maximum 256 new tokens per view |

The full Qwen prompt lives in `metadata_models.py` and is copied into every run configuration. All models use seed 25. Florence's original checkpoint requires a strict in-memory conversion to native Transformers classes. The loader checks every weight, ties shared embeddings and rejects a nonzero legacy logits bias. Original assets remain intact. The conversion follows the Transformers Florence procedure. [Upstream conversion](https://github.com/huggingface/transformers/blob/main/src/transformers/models/florence2/convert_florence2_original_pytorch_to_hf.py)

The pinned Qwen model cards declare Apache-2.0. Fashion Florence's card declares MIT and names Microsoft Florence-2-large as its base. Retain the corresponding license notices with distributed assets. Owner-supplied images are retained for local evaluation under their recorded provenance. Public-image provenance and use terms remain in the selection manifest. [Qwen 4B card](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct), [Qwen 8B card](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct), [Fashion Florence card](https://huggingface.co/anushreeberlia/fashion-florence)

## Scoring

Exact field matches ignore case, Unicode compatibility differences and repeated whitespace. Arrays are compared as sets. Category, brand and size tables show exact accuracy. Colors, patterns and flattened prints show micro F1, with precision, recall, counts and exact accuracy retained in `scores.json`. No semantic synonym substitutions are applied. Null ground truth is excluded. Missing model values count as field corrections and have zero coverage. Empty reviewed arrays represent observed absence and can match empty predictions.

The correction count is the number of annotated fields that differ from expected values. It estimates editing work and includes lexical differences. Human editing time was not measured. Print false positives count values outside the reviewed label set. They include omitted hierarchy conventions and synonyms as well as genuinely unsupported identities, so the report distinguishes these through error review.

Size OCR CER compares the raw `ocr_text` with the owner's verbatim size-label evidence. It has 21 tuning references. Legacy replay evidence mixes brand and size in prose and is excluded from CER. Extra readable regional size text contributes insertions against the shorter owner reference, so CER can exceed 1. Brand OCR is assessed through exact brand-field accuracy. None of the candidates supplies calibrated confidence, recorded as null uncertainty.

## Tuning results

All 93 candidate/garment attempts completed successfully. Denominators are 31 for category, colors and size, 27 for brand and prints, and 30 for patterns.

| Candidate | Category accuracy | Color F1 | Brand accuracy | Size accuracy | Pattern F1 | Print F1 | Field corrections | Warm p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen 4B | 90.3% | 70.9% | 74.1% | 80.6% | 61.5% | 63.4% | 44 | 9.56 s |
| Qwen 8B NF4 | 87.1% | 77.5% | 77.8% | 77.4% | 66.7% | 60.5% | 44 | 11.69 s |
| Fashion Florence | 16.1% | 14.5% | 0% | 48.4% | 0% | 0% | 152 | 2.46 s |

Size-text CER was 1.835 for Qwen 4B, 1.825 for Qwen 8B and 6.206 for Florence. The two Qwen models covered every scored field. Florence supplied no brand, pattern or print values, and its broad `top`/`bottom`/`layer` category vocabulary poorly matches the shop taxonomy. These unsupported values are retained explicitly. Its OCR output includes whole-label text, contributing extra characters to the size-text CER.

Warm p95 excludes each process's first garment. Per-garment timing includes image preparation and inference, with CUDA synchronized before recording completion. It excludes model initialization and result-file writes. Peak PyTorch reserved memory across tuning was 15.76 GiB for 4B, 12.00 GiB for 8B NF4 and 1.83 GiB for Florence. Device-wide held-out measurements additionally include CUDA context and other GPU processes.

## Held-out results

All 21 candidate/garment attempts completed successfully. Category, colors, size and patterns have seven references. Brand and prints have five. Both Qwen outputs passed schema validation on all seven garments. Florence has one out-of-taxonomy category and null coverage for its unsupported fields.

| Candidate | Category accuracy | Color F1 | Brand accuracy | Size accuracy | Pattern F1 | Print F1 | Field corrections |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen 4B | 57.1% | 73.7% | 80.0% | 100% | 100% | 61.5% | 11 / 38 |
| Qwen 8B NF4 | 71.4% | 77.8% | 80.0% | 100% | 80.0% | 57.1% | 10 / 38 |
| Fashion Florence | 42.9% | 0% | 0% | 42.9% | 0% | 0% | 32 / 38 |

Both Qwen models had size-text CER 0.0333 across four verbatim references containing 30 normalized characters. Florence's CER was 3.9. The five readable-label garments had matched-size accuracy 5/5 for both Qwen models and 1/5 for Florence. Public pictures have reviewed `unknown` size targets, so their size matches measure abstention.

| Held-out group | Model | Category correct | Colors exact | Color precision / recall | Patterns exact | Prints exact |
|---|---|---:|---:|---:|---:|---:|
| Local, 5 garments | Qwen 4B | 3/5 | 3/5 | 71.4% / 83.3% | 5/5 | 1/5 |
| Local, 5 garments | Qwen 8B NF4 | 4/5 | 4/5 | 66.7% / 66.7% | 5/5 | 0/5 |
| Local, 5 garments | Florence | 2/5 | 0/5 | 0% / 0% | 0/5 | 0/5 |
| Public, 2 garments | Qwen 4B | 1/2 | 1/2 | 66.7% / 66.7% | 2/2 | unscored |
| Public, 2 garments | Qwen 8B NF4 | 1/2 | 2/2 | 100% / 100% | 1/2 | unscored |
| Public, 2 garments | Florence | 1/2 | 0/2 | 0% / 0% | 0/2 | unscored |

The 8B local color result illustrates why exact and set scores are both retained. It matched four garments exactly but missed both reviewed colors on the remaining dress. The 4B model spread its color disagreements across two garments.

### Error review

- Both Qwen models missed Everest on the Paw Patrol shorts and Marshall on the yellow top. Minnie Mouse was recognized while the expected Disney parent label was omitted. The floral dress's flower print label was omitted despite recognition of its floral pattern. Flattened hierarchy completeness remains a limitation.
- Qwen 8B's single held-out extra print value was `dachshund` against the reviewed `dog`. Visual review confirms a cartoon dog, with breed specificity exceeding the annotation. Qwen 4B had zero extra held-out print values. Both missed five expected values. These small counts provide limited evidence about unsupported identities.
- In tuning, both Qwen models predicted Minnie Mouse for the peach rainbow shorts. The reviewed garment artwork shows rainbows, while the label provides the Minnie association. This is an observed unsupported artwork identity and requires editable suggestions and source-aware review.
- Qwen 4B classified the blue hooded sweatshirt as outerwear and included its brown artwork as a main color. Qwen 8B matched the reviewed category and blue main color.
- Both classified the yellow sleeveless top as a T-shirt and returned `nickelodeon` where the owner annotation used `unknown`. The brand discrepancy remains visible for owner review. Original annotations were retained throughout evaluation.
- Size-label CER on tuning is sensitive to extra regional sizes and words such as `Gr.` and `Size`. Exact owner strings, raw model text and option matches remain separately available for inspection.

## Workstation performance and lifecycle

| Candidate | Model load | Warm p95, 6 attempts | Peak device memory | Memory after worker exit |
|---|---:|---:|---:|---:|
| Qwen 4B | 15.60 s | 9.01 s | 14.48 GiB | 1.46 GiB |
| Qwen 8B NF4 | 30.86 s | 12.38 s | 11.91 GiB | 1.41 GiB |
| Fashion Florence | 12.47 s | 2.21 s | 3.50 GiB | 1.45 GiB |

Model load includes adapter initialization and local checkpoint loading. Hash verification and interpreter startup occur before that timer. Entire worker elapsed times were 86.46 s, 137.26 s and 35.23 s respectively. Device-wide memory was sampled every 50 ms and includes other workstation GPU processes. Per-garment image preparation and PyTorch allocated/reserved peaks are retained in the predictions.

Four real BiRefNet calls succeeded, one before each candidate and one after the final candidate. They peaked at 8.63–8.65 GiB total device memory and returned to approximately 1.44–1.45 GiB after process exit. Metadata workers likewise released their GPU allocations. This verifies sequential process handoffs on the workstation. Simultaneous resident BiRefNet/metadata inference was not measured. A4-27 should use an explicit GPU worker lifecycle that releases the segmentation worker before loading metadata, and releases metadata before another segmentation request. Retakes and retries must exercise this handoff. Loading costs should be visible in capture progress.

## Selection

Select **Qwen3-VL-8B-Instruct in NF4 with double quantization and BF16 compute** at revision `0c351dd01ed87e9c1b53cbc748cba10e6187ff3b` for A4-27's editable metadata suggestions. Use the evaluated prompt, all available cutout views, white-background preprocessing, greedy decoding and 384-token limit from `metadata_models.py`.

The two Qwen configurations tied at 44 tuning field corrections. The 8B configuration had ten held-out corrections versus eleven for 4B, stronger held-out category and exact-color results, and a lower GPU-memory footprint. The one-field difference is small. The choice gives weight to category/color accuracy and workstation memory headroom. Qwen 4B offers lower latency and stronger observed print F1. Florence's field coverage and taxonomy leave it unsuitable for this schema.

The selected model still required ten corrections across 38 held-out annotated fields. A4-27 must preserve original suggestions, allow manual editing, validate size options/cardinalities and retain label evidence. Character recognition and hierarchy completion remain material limitations. The evaluation selects a local suggestion model with these recorded trade-offs. Application integration and end-to-end verification remain tracked in A4-27.

## Verification

All 71 Python tests and 15 JavaScript tests passed. Compilation and Git whitespace checks passed. Deterministic fixtures cover scoring, missing predictions, duplicate grouping, split leakage, malformed JSON, raw failure output, cutout preparation, partial-result recovery, changed-configuration rejection and concurrent-run locking. Native model execution completed 114 full evaluation attempts across tuning and held-out sets, plus smoke tests and four BiRefNet handoffs.

## Retained artifacts and reproduction

Run the commands in README's metadata comparison section from the repository root. `metadata_assets.py` downloads immutable revisions. Each candidate run retains `config.json`, `load.json`, flushed `predictions.jsonl`, `scores.json` and `corrections.json`. Explicit errors preserve completed work. Repeating an identical worker command resumes it. A changed configuration requires a new run directory.

The measured held-out run is `data/metadata-benchmarks/held-out-v1`. Its comparison wrapper retains worker logs, memory measurements and BiRefNet handoff runs. The original dataset, annotations, model assets and full per-record predictions remain local under `data/`, excluded from Git. This report and the runnable comparison code are versioned with the implementation.

The inference implementation was committed at `fb8c7c7`. Subsequent runner-only changes add an OS-owned output lock and failure exit status. Each run's configuration records the exact source hashes used. The prompts, preprocessing, model revisions and decoding stayed frozen throughout held-out evaluation.
