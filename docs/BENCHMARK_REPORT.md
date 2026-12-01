# A4-19 local mask comparison

## Run and environment

The native-Windows smoke run processed the first tuning garment's front, label and back frames successfully with all three pipelines. The full run is stored locally under `data/benchmark-runs/a4-19-comparison-01/`. Each candidate has its own `index.json`, `results.jsonl`, `run.json`, `metrics.json` and mask directory. The parent contains `comparison.json`, environment/package records and worker logs.

The input is `data/dataset1/ground_truth_20261110T135423.620308Z_6.json`, containing 72 recordings and 216 referenced frames. Seed 18 assigns 58 recordings to tuning and 14 to held-out evaluation. All views of each recording stay together. The dataset convention treats each recording as one garment. The owner selected BiRefNet general in A4-20 on 2026-11-17 for its handling of difficult edges and sharper edges. The capture setup uses a hanger or flat surface with no humans in frame, so hand removal has been removed from the requirements.

The workstation ran Windows 11 build 26200, Python 3.12.14 and an RTX A4500 exposing 19,190 MiB VRAM with driver 565.90. The environment used PyTorch 2.6.0+cu124, TorchVision 0.21.0+cu124, Transformers 4.57.1, ONNX Runtime GPU 1.23.2, NumPy 2.2.6 and Pillow 11.3.0. Each candidate ran in a fresh process with local checkpoints. Downloads completed before timing. The snapshot also records the full package list and source hashes.

## Measured results

All 648 image/candidate pairs completed successfully and produced nonempty, source-aligned grayscale masks. Each candidate produced 174 tuning masks and 42 held-out masks. The owner approved Candidate A, BiRefNet general, for all positions. The partial per-criterion review counts and representative failures are recorded in `SLS_SPEC.md`.

| Candidate | Masks / attempts | Cold-model time | Warm p95 | Peak device VRAM | Peak increase over baseline | Total worker time |
| --- | --- | --- | --- | --- | --- | --- |
| U²-Net | 216 / 216 | 5.08 s | 76 ms | 2.45 GiB | 0.75 GiB | 31.90 s |
| BiRefNet general | 216 / 216 | 12.92 s | 821 ms | 17.29 GiB | 15.69 GiB | 176.08 s |
| Grounding DINO tiny + SAM 2.1 small | 216 / 216 | 14.11 s | 599 ms | 5.35 GiB | 3.57 GiB | 139.06 s |

Each warm percentile contains 215 attempts. All attempts succeeded, so successful-attempt percentiles have the same values. Device memory for BiRefNet came closest to the available capacity. These figures describe this workstation and fixed configuration.

Post-run verification checked all 648 masks for grayscale mode, original dimensions and nonempty foreground. All three indexes matched, and every result's source checksum matched the current manifest-referenced PNG. The verification record is `validation.json` beside the comparison summary. CLI argument validation was tightened after measurement, with model weights, preprocessing, prompts and timing logic preserved.

## Fixed model settings

Settings were fixed after the three-view tuning smoke test and applied to every frame, including held-out frames. This run used the initial published preprocessing and fixed detection thresholds without a parameter search.

| Candidate | Checkpoint pin | Processing |
| --- | --- | --- |
| U²-Net | ONNX SHA-256 `8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491` | Resize to 320 × 320 with Lanczos, scale by image maximum, ImageNet normalization, min-max normalize the first output and restore native dimensions |
| BiRefNet general | Epoch 244 ONNX SHA-256 `58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c` | Resize to 1024 × 1024 with Lanczos, scale by image maximum, ImageNet normalization, sigmoid and min-max normalization, restore native dimensions |
| Grounding DINO tiny + SAM 2.1 small | DINO revision `a2bb814dd30d776dcf7e30523b00659f4f141c71`, SAM revision `ee5bba1d82bb8749febdf90f45e84b687142ba03` | Pinned processors, DINO shortest edge 800/max 1333, SAM 1024 × 1024, float32, single box and single mask |

All inference uses float32 and batch size one. ONNX uses CUDA with four CPU intra-op threads and heuristic cuDNN convolution selection. Grounding DINO uses the Transformers implementation with custom CUDA kernels disabled. SAM uses the image-prediction class. Its official checkpoint declares `sam2_video`, which emits a model-type warning when loaded by the image class. Transformers explicitly ignores the video-memory components for image prediction, and the smoke run produced aligned masks.

The fixed prompt is `clothing. shirt. trousers. shorts. dress. skirt. jacket. sweater. bodysuit. garment fabric.` Both detection and text thresholds are 0.25. The first qualifying detection is selected in descending confidence order, with original query order breaking ties. A missing detection produces an explicit failure. The intended label-view foreground includes attached labels and visible fabric. All positions use the same prompt and settings. The runner supplies image pixels and position, with source metadata cleared.

## Measurement definitions

Model preparation includes imports, checkpoint integrity checks and loading. Cold-model time adds the first inference attempt. Warm p95 uses nearest rank across the remaining attempts, with a separate percentile for successful attempts in the machine-readable metrics. Inference time includes preprocessing, model computation and CPU mask materialization, which synchronizes the GPU output. PNG reads and writes are excluded from inference time.

NVML samples total device memory every 50 ms. The records include the initial usage, peak usage and peak increase. These measurements include desktop and other GPU activity and may miss peaks shorter than the sampling interval.

## Model and runtime usage terms

- U²-Net's upstream repository declares Apache-2.0 and links the pretrained weights. This benchmark uses the checksum-pinned ONNX conversion distributed by rembg. The release asset has no separate model card in this workflow, so its weight-specific provenance should accompany any deployment decision. [Upstream license](https://github.com/xuebinqin/U-2-Net/blob/master/LICENSE), [weight source](https://github.com/xuebinqin/U-2-Net), [ONNX distribution](https://github.com/danielgatis/rembg/releases/tag/v0.0.0)
- BiRefNet's upstream code and general model card declare MIT. The benchmark uses the general epoch-244 conversion. Preserve the MIT copyright and license notice when redistributing covered material. [Code license](https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE), [model card](https://huggingface.co/ZhengPeng7/BiRefNet)
- Grounding DINO tiny and SAM 2.1 small model cards declare Apache-2.0. Preserve applicable license, attribution and NOTICE information when redistributing covered material. [DINO model card](https://huggingface.co/IDEA-Research/grounding-dino-tiny), [SAM model card](https://huggingface.co/facebook/sam2.1-hiera-small)
- ONNX Runtime uses MIT, Transformers uses Apache-2.0 and PyTorch uses a BSD-style license. Their dependency distributions include additional notices. The selected MIT/Apache/BSD licenses support commercial use subject to their terms. The model-selection record should retain the checkpoint provenance and relevant notices. [ONNX Runtime license](https://github.com/microsoft/onnxruntime/blob/main/LICENSE), [Transformers license](https://github.com/huggingface/transformers/blob/main/LICENSE), [PyTorch license](https://github.com/pytorch/pytorch/blob/main/LICENSE)

A4-20 records the owner-selected BiRefNet general configuration in `SLS_SPEC.md`. Application processing and persistence are tracked in A4-21 through A4-23.
