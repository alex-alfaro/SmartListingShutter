# SmartListingShutter

SmartListingShutter (SLS) is a browser-based capture studio for turning photos of children’s clothing into reviewed listing drafts. Capture the front, label and back of a garment, inspect a transparent cutout for each view, then review suggested attributes before saving the item to a local gallery.

A Python server handles image processing, inference and SQLite storage. The browser supplies the camera and review interface. You can also develop against recorded video or call the segmentation code directly.

## Choose how to run inference

Background removal and metadata extraction are independent. Both default to local models.

| Setup | Background removal | Metadata extraction | Requirements |
| --- | --- | --- | --- |
| GPU-free | Claid.ai | OpenAI or Anthropic | Internet access and API keys for both stages |
| Local | BiRefNet | Qwen3-VL-8B in 4-bit precision | Compatible NVIDIA GPU, CUDA runtime dependencies and downloaded weights |
| Mixed | Local or Claid.ai | Local or an external provider | GPU setup for the local stage and credentials for the external stage |

## Get started

Clone the project and run the remaining commands from its root directory.

```sh
git clone https://github.com/alex-alfaro/SmartListingShutter.git
cd SmartListingShutter
```

Create a Python 3.12 virtual environment. On Linux or macOS:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
```

If Debian or Ubuntu reports that `ensurepip` is unavailable, install the OS package matching your interpreter (for example, `python3.12-venv`) and repeat the environment creation command.

On Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Option 1 — Run without a GPU

Supply `CLAID_API_KEY` and either `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the server’s environment. Set the keys in the shell that launches SLS or inject them with your secret manager. SLS reads process environment variables directly; a standalone `.env` file is not loaded automatically. Install and check the lightweight runtime:

```sh
python -m pip install -r requirements-external.txt
python -m pip check
```

Select both providers before starting the server. For Claid.ai and OpenAI on Linux or macOS:

```sh
export SLS_BACKGROUND_PROVIDER=claid
export SLS_METADATA_PROVIDER=openai
python app.py
```

The same configuration in PowerShell:

```powershell
$env:SLS_BACKGROUND_PROVIDER = "claid"
$env:SLS_METADATA_PROVIDER = "openai"
python app.py
```

For Anthropic, use `anthropic` as the metadata provider. The default vision models are `gpt-4.1-mini` and `claude-sonnet-4-6` respectively. Set `SLS_METADATA_MODEL` to override the selected provider’s model.

Snap, Retake and Retry can send a frozen frame to Claid.ai. Explicit metadata extraction sends prepared cutouts to the selected vision provider. These requests use the server’s keys and may incur charges.

### Option 2 — Run local models

The local stack targets 64-bit Windows with Python 3.12 and an NVIDIA driver compatible with CUDA 12.4. The evaluated workstation used an RTX A4500 with 20 GB of VRAM. From the activated environment, install the runtime and check that PyTorch and ONNX Runtime can see CUDA before downloading model weights:

```sh
python -m pip install -r requirements.txt
python -c "import torch, onnxruntime as ort; print(torch.cuda.is_available(), ort.get_available_providers())"
```

Look for `True` and `CUDAExecutionProvider`. If either is missing, check the active interpreter, installed GPU wheels and NVIDIA driver before continuing. Then run these commands from the repository root:

```sh
python -m benchmarks.benchmark_assets
python -m benchmarks.metadata_assets
python app.py
```

The download tools also fetch comparison models, so allow disk space and time for the initial setup. If you previously configured external providers, set both provider variables to `local` before launch. To mix providers, set just the stage you want to run externally and supply its API key. Local inference reuses a worker between requests. Set `SLS_INFERENCE_PYTHON` if that worker needs a different Python executable.

## Capture your first listing

1. Open the printed localhost address and allow camera access. The live launcher also requests a Gradio share link when both providers are local.
2. Select a camera, place one garment in view, and snap the **front**, **label** and **back**. Inspect each cutout. Retake replaces a photo; Retry processes the same frozen frame again.
3. Generate metadata after reviewing all three cutouts. Check the suggested category, colors, brand, size, patterns and prints. Size matching uses label text and the shop’s size options.
4. Choose **Confirm item** to save the reviewed photos and attributes. The session gallery shows confirmed items and the studio opens the next draft.

### Use a recording instead of a camera

Put an MP4 or MOV directly inside `data/videos/` or `data/dataset1/`. Set `SLS_DEV_MODE=1` before launching. In a POSIX shell, run `SLS_DEV_MODE=1 python app.py`. In PowerShell, set `$env:SLS_DEV_MODE = "1"` and run `python app.py`.

Select a recording and use the same capture controls. Replay uses your configured inference providers. Confirmation also exports raw stills, positions and timestamps for dataset preparation.

### Use segmentation from Python

With the chosen background provider configured, process a single image of up to four megapixels:

```python
from pathlib import Path
from PIL import Image
from sls.inference import segment_png

with Image.open("garment.jpg") as frame:
    Path("garment-cutout.png").write_bytes(segment_png(frame, "front"))
```

The returned PNG preserves the source dimensions and RGB pixels, with the inferred mask as its alpha channel. Supported positions are `front`, `label` and `back`.

## Data and diagnostics

SLS stores its database in `data/listings.sqlite3`, confirmed photos in `data/images/`, and per-process server logs in `data/logs/`. Set `SLS_DATA_DIR` to relocate studio data, including replay inputs. Local model checkpoints use the repository’s `data/models/` and `data/metadata-models/` directories. To back up listings, stop the studio and copy the entire studio data directory. Pending capture drafts can be recovered after reload and expire after 24 hours of inactivity.

Claid logs cutout dimensions and color mode. To save downloaded cutouts for troubleshooting, set `SLS_CLAID_DEBUG_DIR` to an existing writable directory before starting the server. Unset it and restart to stop saving copies. Delete the saved `claid-cutout-*.png` files after diagnosis. Provider request errors include the HTTP status and available API error code and message.

## Tests and evaluation

Run the offline regression suites from the repository root with the Python environment activated and Node.js installed:

```sh
python -m unittest discover -s tests -v
node --test tests/*.cjs
```

For a **live external API check**, configure both external providers and their keys, then run `python -m benchmarks.provider_smoke --live`. It generates a sample shirt in memory, checks the Claid.ai cutout and validates metadata from the selected vision provider. A successful run makes two billable API requests. This command runs separately from the offline tests.

For the **local GPU callback smoke test**, set both providers to local and run `python -m benchmarks.studio_smoke --output data/studio-smoke/new-run`. This requires the reviewed garment images referenced by the selection manifest, downloaded local weights and a fresh output directory.

## Find your way through the code

| Task | Start here |
| --- | --- |
| Trace startup or a capture callback | [app.py](app.py) and [sls/studio.py](sls/studio.py) |
| Change camera controls or the review interface | [sls/camera.py](sls/camera.py) and [sls/web/](sls/web/) |
| Add an inference provider or work on local GPU execution | [sls/inference/](sls/inference/), with separate [provider adapters](sls/inference/providers/) and [local workers](sls/inference/local/) |
| Change review rules, draft recovery or persistence | [sls/metadata.py](sls/metadata.py), [sls/drafts.py](sls/drafts.py) and [sls/storage.py](sls/storage.py) |
| Prepare datasets or compare models | [benchmarks/](benchmarks/) and the [reviewed manifests](benchmarks/manifests/) |
| Understand product behavior and model selection | [Product specification](docs/SLS_SPEC.md), [segmentation comparison](docs/BENCHMARK_REPORT.md), [metadata comparison](docs/METADATA_BENCHMARK_REPORT.md) and [studio integration results](docs/METADATA_INTEGRATION_REPORT.md) |

Benchmark commands run as Python modules from the project root. For example, `python -m benchmarks.benchmark --help` describes the manifest-based mask runner, and `python -m benchmarks.metadata_dataset --help` describes dataset preparation. Use a separate environment with `requirements-benchmark.txt` for GPU model comparisons.

## Contributing

See the [contribution guide](CONTRIBUTING.md) to report a bug, propose a change or submit a pull request.

## License and external assets

SmartListingShutter code and documentation are available under the [MIT License](LICENSE).

The local setup downloads model weights separately. Check the upstream model card and license for each checkpoint you plan to use or redistribute. The [segmentation downloader](benchmarks/benchmark_assets.py) identifies the ONNX release source and uses [pinned model repositories](sls/inference/local/checkpoints.py). The [metadata downloader](benchmarks/metadata_assets.py) resolves its repositories from [pinned metadata models](sls/inference/local/metadata_models.py).

Benchmark manifests reference owner-provided garment images and recordings. Supply media you have permission to use when running image-based benchmarks. External inference services are subject to the provider’s terms.

## Deploy a private Hugging Face Space

From a checkout of the commit you want to publish, use a Python environment with `huggingface-hub==0.36.0` installed. Sign in with a token that can create and update Spaces in your personal account.

```sh
hf auth login
python deploy/zerogpu/publish.py
```

The publisher creates or updates the private Space named `SmartListingShutter` in your personal namespace and requests ZeroGPU hardware. It uploads the committed studio package, license and Space runtime files. The first startup downloads the verified BiRefNet checkpoint and pinned Qwen3-VL-8B weights. The Space runs segmentation on CPU and requests a GPU for metadata generation in bfloat16. The GPU call uses the visitor’s ZeroGPU quota.

After the Space reaches Running, open it while signed in, allow camera access, capture all three views, generate metadata and confirm a listing. The default filesystem is ephemeral and listings can disappear after a restart or rebuild. See [ZeroGPU hosting requirements and quotas](https://huggingface.co/docs/hub/spaces-zerogpu).
