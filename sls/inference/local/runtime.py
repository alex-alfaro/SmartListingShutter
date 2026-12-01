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


def main(directory, cache=None, *, expected_kind=None):
    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    kind = request["kind"]
    if expected_kind is not None and kind != expected_kind:
        raise ValueError("Worker model kind mismatch.")
    if kind not in ("segment", "metadata"):
        raise ValueError(f"Unknown inference request kind: {kind}")

    entered = time.perf_counter()
    import torch
    from sls.inference.local.execution import run_metadata, run_segmentation

    torch.cuda.reset_peak_memory_stats()
    import_seconds = time.perf_counter() - entered
    if kind == "segment":
        profile = run_segmentation(directory, request)
    else:
        profile = run_metadata(directory, request, {} if cache is None else cache,
                               ROOT / "data" / "metadata-models")
    profile.update(import_seconds=import_seconds, total_seconds=time.perf_counter() - entered)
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
                    main(directory, cache, expected_kind=sys.argv[2])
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
