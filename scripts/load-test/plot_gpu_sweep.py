"""Render captured GPU-sweep data and independently check request accounting."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path


def load_runs(source):
    report = json.loads((source / "supervised-summary.json").read_text(encoding="utf-8"))
    runs = report["completed"]
    if not runs:
        raise ValueError("No completed sweep repeats to plot")
    for index, run in enumerate(runs, start=1):
        counts = Counter()
        seen = set()
        with (source / f"repeat-{index}" / "requests.csv").open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                key = int(row["level"]), int(row["index"])
                if key in seen:
                    raise ValueError(f"Duplicate request in repeat {index}: {key}")
                seen.add(key)
                counts[(key[0], "scheduled")] += 1
                counts[(key[0], "success")] += row["status"] == "success"
        for level in run["levels"]:
            conc = level["concurrency"]
            total = counts.pop((conc, "scheduled"))
            success = counts.pop((conc, "success"))
            if not total or (total, success) != (level["scheduled"], level["success"]):
                raise ValueError(f"CSV and summary disagree in repeat {index}, concurrency {conc}")
            if not math.isclose((total - success) / total, level["error_rate"]):
                raise ValueError(f"Invalid error-rate denominator in repeat {index}, concurrency {conc}")
        if counts:
            raise ValueError(f"Unreported concurrency levels in repeat {index}")
    return report


def sensor_series(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError(f"No GPU sensor observations in {path.name}")
    start = rows[0]["observed_monotonic"]
    seconds = [row["observed_monotonic"] - start for row in rows]
    utilization = [row["gpu"]["gpu_pct"] for row in rows]
    if seconds != sorted(seconds) or any(not 0 <= value <= 100 for value in utilization):
        raise ValueError("Invalid GPU sensor series")
    return seconds, utilization


def plot(source, destination, report):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    runs = report["completed"]
    series = [sensor_series(source / f"supervision-{index}" / "sensor.jsonl")
              for index in range(1, len(runs) + 1)]
    fig, grid = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    gpu_axis, throughput, latency, failures = grid.flat
    gpu_axis.set(title="GPU utilization", xlabel="Seconds from first sensor sample", ylabel="Utilization (%)")
    throughput.set(title="Served requests", xlabel="Concurrency", ylabel="Successful requests/s")
    latency.set(title="Successful-request latency", xlabel="Concurrency", ylabel="P95 (seconds)")
    failures.set(title="All scheduled requests", xlabel="Concurrency", ylabel="Failed requests (%)")
    for index, (run, (seconds, util)) in enumerate(zip(runs, series, strict=True), start=1):
        label = f"Repeat {index}"
        levels = run["levels"]
        conc = [level["concurrency"] for level in levels]
        gpu_axis.plot(seconds, util, label=label)
        throughput.plot(conc, [level["throughput_rps"] for level in levels], "o-", label=label)
        latency.plot(conc, [level["ttft_p95_s"] for level in levels], "o-", label=f"{label}, first content")
        latency.plot(conc, [level["e2e_p95_s"] for level in levels], "s--", label=f"{label}, end-to-end")
        failures.plot(conc, [100 * level["error_rate"] for level in levels], "o-", label=label)
    for axis in grid.flat:
        axis.grid(alpha=0.25)
        axis.legend(fontsize="small")
    gpu_axis.set_ylim(0, 100)
    failures.set_ylim(bottom=0)
    state = "partial capture" if report["stop_reason"] else "completed capture"
    fig.suptitle(f"{report['plan']['model']} · captured sweep ({state})")
    with destination.open("xb") as handle:
        fig.savefig(handle, format="png", dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new PNG path")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".png":
        parser.error("--out must be a PNG file")
    try:
        report = load_runs(args.run)
        plot(args.run, args.out, report)
    except (OSError, ValueError, KeyError, ImportError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
