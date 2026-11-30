"""Run one-GPU concurrency sweeps using the existing fail-closed sensor supervisor."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from concurrency_sweep import parse_levels
from open_loop import endpoint

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops"))
from safety_harness import supervise  # noqa: E402


def sample_gpu(index):
    result = subprocess.run(
        ["nvidia-smi", "--id", str(index), "--query-gpu=temperature.gpu,memory.total,memory.free,utilization.gpu",
         "--format=csv,noheader,nounits"],
        check=True, capture_output=True, text=True, timeout=3,
    )
    temp, total, free, utilization = (int(value.strip()) for value in result.stdout.strip().split(","))
    if not (0 <= temp <= 120 and 0 <= free <= total and 0 <= utilization <= 100):
        raise ValueError("GPU observation out of range")
    return {"temp_c": temp, "total_mib": total, "free_mib": free, "used_mib": total - free, "gpu_pct": utilization}


def unsafe(gpu):
    return gpu["temp_c"] >= 80 or gpu["free_mib"] < 512


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18003")
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", required=True, help="record the revision verified on the serving runtime")
    parser.add_argument("--gpu-index", type=int, default=0)
    parser.add_argument("--levels", type=parse_levels, default=parse_levels("1,2,4,8,16,32"))
    parser.add_argument("--requests-per-level", type=int, default=32)
    parser.add_argument("--max-tokens", type=int, default=64)
    parser.add_argument("--warmup-requests", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        url = endpoint(args.base_url).removesuffix("/v1/chat/completions")
    except ValueError as exc:
        parser.error(str(exc))
    if (args.gpu_index < 0 or max(args.levels) > 32 or not 1 <= args.repeats <= 3
            or not 1 <= args.requests_per_level <= 64 or not 1 <= args.max_tokens <= 256
            or not 1 <= args.warmup_requests <= 8):
        parser.error("values exceed bounded single-GPU sweep limits")

    plan = {
        "base_url": url, "model": args.model, "model_revision": args.revision, "gpu_index": args.gpu_index,
        "levels": args.levels, "requests": args.requests_per_level, "max_tokens": args.max_tokens,
        "repeats": args.repeats, "warmup_requests": args.warmup_requests, "temperature_stop_c": 80,
        "vram_free_stop_mib": 512, "input_profile": "fixed prompt, temperature 0",
    }
    print(json.dumps(plan), flush=True)
    if not args.execute:
        return 0

    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    completed = []
    stop_reason = None
    for repeat in range(1, args.repeats + 1):
        results = args.out / f"repeat-{repeat}"
        command = [
            sys.executable, str(Path(__file__).with_name("concurrency_sweep.py")),
            "--base-url", url, "--model", args.model, "--levels", ",".join(map(str, args.levels)),
            "--requests-per-level", str(args.requests_per_level), "--max-tokens", str(args.max_tokens),
            "--warmup-requests", str(args.warmup_requests), "--timeout", "30", "--out", str(results),
            "--progress-jsonl", str(args.out / f"repeat-{repeat}-requests.jsonl"), "--execute",
        ]
        run = supervise(
            command, args.out / f"supervision-{repeat}", lambda: sample_gpu(args.gpu_index),
            unsafe, wall_seconds=600, journal=args.out / f"repeat-{repeat}-requests.jsonl",
        )
        if not run["success"]:
            stop_reason = run["abort"] or "load generator exited with an error"
            break
        summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
        completed.append(summary)
        if len(summary["levels"]) != len(args.levels):
            stop_reason = "sweep stopped before measuring the requested levels"
            break
    report = {"plan": plan, "completed": completed, "stop_reason": stop_reason}
    (args.out / "supervised-summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 1 if stop_reason else 0


if __name__ == "__main__":
    raise SystemExit(main())
