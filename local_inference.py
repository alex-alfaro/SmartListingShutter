"""Serialize short-lived GPU workers so each request releases its CUDA context."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from filelock import FileLock
from diagnostics import logger

ROOT = Path(__file__).resolve().parent


def run_worker(kind, images, size_options=()):
    (ROOT / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sls-inference-") as temporary:
        directory = Path(temporary)
        for position, image in images.items():
            image.save(directory / f"{position}.png")
        (directory / "request.json").write_text(json.dumps(dict(
            kind=kind, positions=list(images), size_options=list(size_options))), encoding="utf-8")
        # Shared across app instances on this workstation and released on process death.
        waiting = time.monotonic()
        logger.info("Worker waiting for GPU kind=%s", kind)
        with FileLock(str(ROOT / "data" / "studio-gpu.lock")):
            started = time.monotonic()
            logger.info("Worker started kind=%s gpu_wait=%.3fs", kind, started - waiting)
            try:
                result = subprocess.run(
                    [os.environ.get("SLS_INFERENCE_PYTHON", sys.executable), str(ROOT / "local_inference.py"), str(directory)],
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
        if kind == "segment":
            return (directory / "cutout.png").read_bytes()
        return json.loads((directory / "result.json").read_text(encoding="utf-8"))


def segment_png(frame, position):
    return run_worker("segment", {position: frame})


def extract_metadata(images, size_options):
    return run_worker("metadata", images, size_options)


def main(directory):
    import hashlib
    import time
    from PIL import Image

    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    if request["kind"] == "segment":
        from inference import segment_png as segment
        position = request["positions"][0]
        with Image.open(directory / f"{position}.png") as frame:
            (directory / "cutout.png").write_bytes(segment(frame, position))
        return
    from metadata import suggestions
    from metadata_models import MetadataModel, MODELS, prepare_image
    started = time.perf_counter()
    model = MetadataModel("qwen8b", ROOT / "data" / "metadata-models", request["size_options"])
    loaded = time.perf_counter()
    prediction, raw = model.predict([(position, prepare_image(directory / f"{position}.png"))
                                     for position in request["positions"]])
    fields, missing = suggestions(prediction, request["size_options"])
    result = dict(fields=fields, prediction=prediction, raw=raw,
                  ocr_text=prediction.get("ocr_text", ""), missing=missing,
                  uncertainty=None, source_positions=request["positions"],
                  field_sources=dict(category=["front", "back"], colors=["front", "back"],
                                     patterns=["front", "back"], prints=["front", "back"],
                                     brand=["label"], size=["label"]),
                  configuration=dict(model=MODELS["qwen8b"][0], revision=MODELS["qwen8b"][1],
                      adapter_sha256=hashlib.sha256((ROOT / "metadata_models.py").read_bytes()).hexdigest(),
                      prompt=model.prompt, size_options=request["size_options"], quantization="nf4-double-bfloat16",
                      max_new_tokens=384, do_sample=False),
                  timing=dict(load_seconds=loaded-started, inference_seconds=time.perf_counter()-loaded))
    (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
