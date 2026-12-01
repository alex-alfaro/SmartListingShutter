"""Reuse one model worker between requests and retire it on model switches."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from filelock import FileLock
from sls.diagnostics import logger
from sls.inference.local.worker import InferenceWorker

ROOT = Path(__file__).resolve().parents[3]
WORKER = InferenceWorker(["-m", "sls.inference.local.runtime"], ROOT)


def run_worker(kind, images, size_options=()):
    (ROOT / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sls-inference-") as temporary:
        directory = Path(temporary)
        for position, image in images.items():
            image.save(directory / f"{position}.png")
        (directory / "request.json").write_text(json.dumps(dict(
            kind=kind, positions=list(images), size_options=list(size_options))), encoding="utf-8")
        if os.environ.get("SLS_INFERENCE_MODE") != "oneshot":
            started = time.monotonic()
            logger.info("Warm worker request queued kind=%s", kind)
            try:
                outcome = WORKER.run(kind, directory)
                logger.info("Worker GPU lock wait kind=%s seconds=%.3f", kind, outcome["gpu_wait_seconds"])
            except Exception:
                logger.exception("Warm worker failed kind=%s elapsed=%.3fs", kind, time.monotonic()-started)
                raise
            logger.info("Warm worker completed kind=%s elapsed=%.3fs", kind, time.monotonic()-started)
        else:
            WORKER.close()
            # Shared across app instances on this workstation and released on process death.
            waiting = time.monotonic()
            logger.info("Worker waiting for GPU kind=%s", kind)
            with FileLock(str(ROOT / "data" / "studio-gpu.lock")):
                started = time.monotonic()
                logger.info("Worker started kind=%s gpu_wait=%.3fs", kind, started - waiting)
                try:
                    result = subprocess.run(
                        [os.environ.get("SLS_INFERENCE_PYTHON", sys.executable), "-m", "sls.inference.local.runtime", str(directory)],
                        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except subprocess.TimeoutExpired as error:
                    stderr = error.stderr or b""
                    if isinstance(stderr, bytes):
                        stderr = stderr.decode("utf-8", errors="replace")
                    logger.error("Worker timed out kind=%s elapsed=%.3fs stderr=%s",
                                 kind, time.monotonic() - started, stderr)
                    raise
                except OSError:
                    logger.exception("Worker launch failed kind=%s", kind)
                    raise
            logger.info("Worker exited kind=%s returncode=%s elapsed=%.3fs",
                        kind, result.returncode, time.monotonic() - started)
            if result.returncode:
                logger.error("Worker failed kind=%s stderr=%s", kind, result.stderr)
                raise ValueError("Local model initialization or inference failed. Retry extraction. " + result.stderr[-2000:])
        profile = directory / "profile.json"
        if profile.exists():
            logger.info("Inference profile %s", json.loads(profile.read_text(encoding="utf-8")))
        if kind == "segment":
            return (directory / "cutout.png").read_bytes()
        return json.loads((directory / "result.json").read_text(encoding="utf-8"))


def segment_png(frame, position):
    return run_worker("segment", {position: frame})


def extract_metadata(images, size_options):
    return run_worker("metadata", images, size_options)


def main(directory, cache=None):
    entered = time.perf_counter()
    import hashlib
    import torch
    from PIL import Image
    cache = {} if cache is None else cache
    torch.cuda.reset_peak_memory_stats()
    imported = time.perf_counter()
    profile = dict(import_seconds=imported-entered)

    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    if request["kind"] == "segment":
        from sls.inference.segmentation import segment, _birefnet
        from io import BytesIO
        warm = _birefnet._model is not None
        started = time.perf_counter()
        _birefnet.prepare()
        loaded = time.perf_counter()
        position = request["positions"][0]
        with Image.open(directory / f"{position}.png") as frame:
            cutout = segment(frame.copy(), position)
        inferred = time.perf_counter()
        output = BytesIO()
        cutout.save(output, format="PNG")
        png = output.getvalue()
        encoded = time.perf_counter()
        (directory / "cutout.png").write_bytes(png)
        profile.update(_birefnet._model.timings)
        profile.update(kind="segment", warm=warm, load_seconds=loaded-started,
                       inference_seconds=inferred-loaded, encode_seconds=encoded-inferred,
                       total_seconds=time.perf_counter()-entered)
        (directory / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
        return
    from sls.metadata import suggestions
    from sls.inference.local.metadata_models import MetadataModel, MODELS
    from sls.inference.vision import PROMPT, prepare_image
    from sls.workflow import CATEGORIES
    started = time.perf_counter()
    warm = "metadata" in cache
    if not warm:
        cache["metadata"] = MetadataModel("qwen8b", ROOT / "data" / "metadata-models", request["size_options"])
    model = cache["metadata"]
    model.size_options = request["size_options"]
    model.prompt = PROMPT.replace("CATEGORY_OPTIONS", json.dumps(CATEGORIES)).replace("SIZE_OPTIONS", json.dumps(model.size_options))
    loaded = time.perf_counter()
    views = [(position, prepare_image(directory / f"{position}.png")) for position in request["positions"]]
    prepared_images = time.perf_counter()
    prediction, raw = model.predict(views)
    fields, missing = suggestions(prediction, request["size_options"])
    result = dict(fields=fields, prediction=prediction, raw=raw,
                  ocr_text=prediction.get("ocr_text", ""), missing=missing,
                  uncertainty=None, source_positions=request["positions"],
                  field_sources=dict(category=["front", "back"], colors=["front", "back"],
                                     patterns=["front", "back"], prints=["front", "back"],
                                     brand=["label"], size=["label"]),
                  configuration=dict(model=MODELS["qwen8b"][0], revision=MODELS["qwen8b"][1],
                      adapter_sha256=hashlib.sha256(Path(__file__).with_name("metadata_models.py").read_bytes()).hexdigest(),
                      prompt=model.prompt, size_options=request["size_options"], quantization="nf4-double-bfloat16",
                      max_new_tokens=384, do_sample=False),
                  timing=dict(load_seconds=loaded-started, inference_seconds=time.perf_counter()-loaded))
    (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")
    profile.update(model.timings)
    profile.update(kind="metadata", warm=warm, **result["timing"],
                   image_prepare_seconds=prepared_images-loaded,
                   peak_torch_allocated_bytes=torch.cuda.max_memory_allocated(),
                   peak_torch_reserved_bytes=torch.cuda.max_memory_reserved(),
                   total_seconds=time.perf_counter()-entered)
    (directory / "profile.json").write_text(json.dumps(profile), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
        import traceback
        cache = {}
        waiting = time.monotonic()
        with FileLock(str(ROOT / "data" / "studio-gpu.lock")):
            wait_seconds = time.monotonic() - waiting
            for line in sys.stdin:
                directory = Path(line.strip())
                try:
                    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
                    if request["kind"] != sys.argv[2]:
                        raise ValueError("Worker model kind mismatch.")
                    main(directory, cache)
                    result = dict(gpu_wait_seconds=wait_seconds)
                    wait_seconds = 0
                except Exception:
                    result = dict(error=traceback.format_exc())
                pending = directory / "completed.tmp"
                pending.write_text(json.dumps(result), encoding="utf-8")
                pending.replace(directory / "completed.json")
                if "error" in result:
                    break
    else:
        main(Path(sys.argv[1]))
