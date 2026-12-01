"""Run candidates in fresh processes and summarize local GPU benchmark measurements."""
import argparse
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import threading
import time

from benchmarks.benchmark import run, write_json

CANDIDATES = ("u2net", "birefnet", "grounded_sam2")


def percentile95(values):
    if not values:
        return None
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def worker(args):
    import pynvml

    pynvml.nvmlInit()
    device = pynvml.nvmlDeviceGetHandleByIndex(0)
    baseline = pynvml.nvmlDeviceGetMemoryInfo(device).used
    memory = dict(baseline_bytes=baseline, peak_device_used_bytes=baseline, sampling_interval_seconds=0.05)
    stopped = threading.Event()

    def sample():
        while not stopped.wait(0.05):
            try:
                memory["peak_device_used_bytes"] = max(
                    memory["peak_device_used_bytes"], pynvml.nvmlDeviceGetMemoryInfo(device).used)
            except pynvml.NVMLError as error:
                memory["sampling_error"] = str(error)
                return

    monitor = threading.Thread(target=sample, daemon=True)
    monitor.start()
    started = time.perf_counter()
    try:
        result = run(args.manifest, args.output, {args.candidate: f"sls.inference.local.benchmark_models:{args.candidate}"},
                     split=args.split, limit=args.limit)
    finally:
        stopped.set()
        monitor.join()
        pynvml.nvmlShutdown()
    memory["peak_increase_bytes"] = memory["peak_device_used_bytes"] - baseline
    rows = [json.loads(line) for line in (args.output / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    inference = [row for row in rows if "inference_seconds" in row]
    warm = inference[1:]
    preparation = result["models"][args.candidate]["preparation_seconds"]
    first = inference[0]["inference_seconds"] if inference else None
    metrics = dict(
        candidate=args.candidate, preparation_seconds=preparation, first_inference_seconds=first,
        cold_model_ready_seconds=preparation + first if first is not None else None,
        warm_attempts=len(warm), warm_p95_seconds=percentile95([row["inference_seconds"] for row in warm]),
        warm_success_p95_seconds=percentile95([row["inference_seconds"] for row in warm if row["status"] == "ok"]),
        elapsed_seconds=time.perf_counter() - started, memory=memory,
        succeeded=result["succeeded"], failed=result["failed"],
    )
    write_json(args.output / "metrics.json", metrics)
    print(json.dumps(metrics), flush=True)
    return 1 if result["failed"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--split", choices=["tuning", "held-out"])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--candidate", choices=CANDIDATES, help="Run a single candidate worker")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("Limit must be positive.")
    dataset = args.manifest.resolve().parent
    output = args.output.resolve()
    if output.is_relative_to(dataset) or dataset.is_relative_to(output):
        parser.error("Choose an output directory separate from the dataset.")
    if args.candidate:
        return worker(args)
    args.output.mkdir(parents=True, exist_ok=False)
    environment = dict(python=sys.version, platform=platform.platform(), packages={
        name: version(name) for name in ("torch", "torchvision", "transformers", "onnxruntime-gpu", "numpy", "Pillow")
    })
    environment["source_sha256"] = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (
            Path(__file__).with_name("benchmark.py"),
            Path(__file__).resolve().parents[1] / "sls" / "inference" / "local" / "benchmark_models.py",
            Path(__file__).with_name("benchmark_assets.py"),
            Path(__file__).resolve().parents[1] / "sls" / "inference" / "local" / "checkpoints.py",
            Path(__file__).with_name("compare_models.py"),
        )
    }
    environment["gpu"] = subprocess.check_output([
        "nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader",
    ], text=True).strip()
    write_json(args.output / "environment.json", environment)
    (args.output / "packages.txt").write_text(subprocess.check_output(
        [sys.executable, "-m", "pip", "freeze"], text=True), encoding="utf-8")
    summaries = []
    for candidate in CANDIDATES:
        command = [sys.executable, "-m", "benchmarks.compare_models", "--manifest", str(args.manifest.resolve()),
                   "--output", str((args.output / candidate).resolve()), "--candidate", candidate]
        if args.split:
            command.extend(["--split", args.split])
        if args.limit is not None:
            command.extend(["--limit", str(args.limit)])
        with (args.output / f"{candidate}.log").open("w", encoding="utf-8") as log:
            completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        path = args.output / candidate / "metrics.json"
        summary = json.loads(path.read_text()) if path.exists() else dict(candidate=candidate, error="Worker failed; see log")
        summary["exit_code"] = completed.returncode
        summaries.append(summary)
        write_json(args.output / "comparison.json", summaries)
        print(json.dumps(summary), flush=True)
    return int(any(summary["exit_code"] != 0 for summary in summaries))


if __name__ == "__main__":
    raise SystemExit(main())
