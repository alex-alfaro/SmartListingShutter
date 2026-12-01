"""Run metadata workers sequentially, sampling device-wide memory and optional BiRefNet handoffs."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from benchmarks.benchmark import write_json
from benchmarks.compare_models import percentile95
from sls.inference.local.metadata_models import MODELS


def measure(command, output, device):
    import pynvml

    baseline = pynvml.nvmlDeviceGetMemoryInfo(device).used
    peak = baseline
    started = time.perf_counter()
    with output.with_suffix(".log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        while process.poll() is None:
            peak = max(peak, pynvml.nvmlDeviceGetMemoryInfo(device).used)
            time.sleep(.05)
    return dict(exit_code=process.returncode, elapsed_seconds=time.perf_counter() - started,
                baseline_bytes=baseline, peak_device_bytes=peak,
                after_exit_bytes=pynvml.nvmlDeviceGetMemoryInfo(device).used,
                sampling_interval_seconds=.05)


def main():
    import pynvml

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--models", type=Path, default=Path("data/metadata-models"))
    parser.add_argument("--split", choices=("tuning", "held-out", "all"), default="held-out")
    parser.add_argument("--segmentation-manifest", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    pynvml.nvmlInit()
    device = pynvml.nvmlDeviceGetHandleByIndex(0)
    summary = {}
    try:
        for candidate in MODELS:
            if args.segmentation_manifest:
                output = args.output / f"birefnet-before-{candidate}"
                command = [sys.executable, "-m", "benchmarks.compare_models", "--candidate", "birefnet",
                           "--manifest", str(args.segmentation_manifest), "--output", str(output),
                           "--split", "tuning", "--limit", "1"]
                summary[output.name] = measure(command, output, device)
                write_json(args.output / "comparison.json", summary)
                if summary[output.name]["exit_code"]:
                    raise RuntimeError("BiRefNet handoff failed. See worker log.")
            output = args.output / candidate
            command = [sys.executable, "-m", "benchmarks.metadata_benchmark", "--manifest", str(args.manifest),
                       "--models", str(args.models), "--candidate", candidate,
                       "--output", str(output), "--split", args.split]
            summary[candidate] = measure(command, output, device)
            predictions = output / "predictions.jsonl"
            if predictions.exists():
                rows = [json.loads(line) for line in predictions.read_text(encoding="utf-8").splitlines()]
                summary[candidate]["warm_p95_seconds"] = percentile95([row["seconds"] for row in rows[1:]])
                summary[candidate]["warm_attempts"] = max(0, len(rows) - 1)
                summary[candidate]["failures"] = sum("error" in row for row in rows)
            write_json(args.output / "comparison.json", summary)
            print(candidate, json.dumps(summary[candidate]), flush=True)
        if args.segmentation_manifest:
            output = args.output / "birefnet-after"
            summary[output.name] = measure(
                [sys.executable, "-m", "benchmarks.compare_models", "--candidate", "birefnet", "--manifest",
                 str(args.segmentation_manifest), "--output", str(output), "--split", "tuning", "--limit", "1"],
                output, device)
            write_json(args.output / "comparison.json", summary)
    finally:
        pynvml.nvmlShutdown()
    return int(any(result["exit_code"] or result.get("failures", 0) for result in summary.values()))


if __name__ == "__main__":
    raise SystemExit(main())
