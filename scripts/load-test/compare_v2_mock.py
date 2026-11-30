"""Run a bounded CPU-only, open-loop comparison against a managed loopback stack."""

import argparse
import asyncio
import csv
import json
import secrets
import statistics
import sys
from collections import Counter
from pathlib import Path

import httpx
from open_loop import build_schedule, endpoint, run, summarize, write_results
from prometheus_client.parser import text_string_to_metric_families

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "failure-tests"))
from local_stack import make_gateway, make_mock_backend, wait_until_healthy  # noqa: E402

SLO_TTFT = 0.13
SLO_E2E = 0.55
MODES = ("baseline", "static", "adaptive", "priority")
SEEDS = (11, 23, 47)


def gauge_metrics(base_url):
    response = httpx.get(f"{base_url}/metrics", timeout=2, trust_env=False)
    response.raise_for_status()
    return {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in text_string_to_metric_families(response.text)
        for sample in family.samples
    }


def verify_csv(path, summary, planned):
    # Recount the raw artifact independently from the load generator's annotation.
    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    if len(rows) != planned or len({row["request_id"] for row in rows}) != planned:
        raise RuntimeError("missing, duplicate or unaccounted arrival")
    measurement = [row for row in rows if row["phase"] == "measure"]
    counts = Counter(row["category"] for row in measurement)
    if dict(counts) != summary["categories"] or not measurement:
        raise RuntimeError("measurement CSV disagrees with summary")
    accepted = [row for row in measurement if row["category"] == "success"]
    if any(row["status_code"] != "200" or not row["ttft_s"] or not row["completion_tokens"] for row in accepted):
        raise RuntimeError("a successful request lacks status, generated data or usage")
    within = sum(float(row["ttft_s"]) <= SLO_TTFT and float(row["e2e_s"]) <= SLO_E2E for row in accepted)
    # Include draining time. Dividing all completions by the arrival window overstates throughput.
    plan = summary["plan"]
    last_end = max(float(row["send_offset_s"]) + float(row["e2e_s"] or 0) for row in measurement)
    elapsed = max(plan["duration_s"], last_end) - plan["warmup_s"]
    return {
        "scheduled": len(measurement),
        "success": len(accepted),
        "rejected": sum(row["status_code"] == "429" for row in measurement),
        "slo_met": within,
        "wall_with_drain_s": elapsed,
        "rps": len(accepted) / elapsed,
        "mock_tokens_per_s": sum(int(row["completion_tokens"]) for row in accepted) / elapsed,
        "tpot_p50_s": statistics.median(float(row["tpot_s"]) for row in accepted) if accepted else None,
        "ttft_p95_s": summary["latency"]["all"]["ttft_s"]["p95"],
        "ttft_p99_s": summary["latency"]["all"]["ttft_s"]["p99"],
        "e2e_p95_s": summary["latency"]["all"]["e2e_s"]["p95"],
        "e2e_p99_s": summary["latency"]["all"]["e2e_s"]["p99"],
        "high_success": sum(row["priority"] == "high" for row in accepted),
        "low_success": sum(row["priority"] == "low" for row in accepted),
    }


def run_case(mode, seed, out, gateway, base_url):
    gateway.start()
    try:
        if not gateway.is_running() or not wait_until_healthy(f"{base_url}/readyz"):
            raise RuntimeError(f"{mode} Gateway failed to start")
        plan = {
            "model": "mock-model", "endpoint": endpoint(base_url), "prompt_words": 8,
            "max_tokens": 10, "max_in_flight": 32, "timeout": 3.0,
            "duration_s": 4.5, "warmup_s": 0.5, "slo_ttft_s": SLO_TTFT,
            "seed": seed, "mode": mode, "execution": "synthetic-mock",
        }
        schedule = build_schedule(5, 4.5, seed, burst=(1.0, 2.5, 4.0), high_ratio=0.5, warmup_s=0.5)
        token = gateway.env.get("GATEWAY_PRIORITY_TOKEN") if mode == "priority" else None
        rows = asyncio.run(run(plan, schedule, priority_token=token))
        summary = summarize(plan, rows)
        target = out / f"{seed}-{mode}"
        write_results(target, rows, summary)
        result = verify_csv(target / "requests.csv", summary, len(schedule))
        telemetry = gauge_metrics(base_url)
        result["transitions"] = sum(value for (name, _), value in telemetry.items()
                                    if name == "gateway_guard_transitions_total")
        result["mean_queue_wait_s"] = mean_queue_wait(telemetry)
        if telemetry.get(("gateway_inflight_requests", ()), 0) or any(
            value for (name, _), value in telemetry.items() if name == "gateway_queue_depth"
        ):
            raise RuntimeError(f"{mode} left active requests in the Gateway")
        if not result["success"]:
            raise RuntimeError(f"{mode} completed no mock requests")
        if mode == "adaptive" and not result["transitions"]:
            raise RuntimeError("adaptive mode did not observe the mock telemetry")
        if mode == "priority" and not result["mean_queue_wait_s"]:
            raise RuntimeError("priority mode did not queue any admission")
        return {"mode": mode, "seed": seed, **result}
    finally:
        gateway.stop()


def mean_queue_wait(telemetry):
    total = sum(v for (name, _), v in telemetry.items() if name == "gateway_priority_wait_seconds_sum")
    count = sum(v for (name, _), v in telemetry.items() if name == "gateway_priority_wait_seconds_count")
    return total / count if count else None


def configured_gateway(mode, baseline_root, baseline_python, port, upstream):
    gateway = make_gateway(port, upstream, request_timeout=3.0)
    # Experiments use an explicit, reproducible policy even if the shell already has Gateway overrides.
    env = {key: val for key, val in gateway.env.items() if not key.startswith(("GATEWAY_", "READINESS_"))}
    env["GATEWAY_MAX_INFLIGHT"] = {"baseline": "0", "static": "2", "adaptive": "4", "priority": "2"}[mode]
    if mode == "baseline":
        gateway.cwd = baseline_root
        if baseline_python is not None:
            gateway.cmd[0] = str(baseline_python)
    elif mode == "adaptive":
        env.update(GATEWAY_ADMISSION_MODE="adaptive", GATEWAY_GUARD_POLL_SECONDS="0.05",
                   GATEWAY_GUARD_TTL="0.4", GATEWAY_GUARD_DECREASE_SECONDS="0.2",
                   GATEWAY_GUARD_INCREASE_SECONDS="0.8", GATEWAY_GUARD_DELTA_SLO=str(SLO_TTFT),
                   GATEWAY_GUARD_WAITING_LIMIT="1", GATEWAY_GUARD_MIN_SAMPLES="8")
    elif mode == "priority":
        env.update(GATEWAY_QUEUE_SIZE="8", GATEWAY_QUEUE_TIMEOUT="0.45",
                   GATEWAY_PRIORITY_TOKEN=secrets.token_urlsafe(24))
    gateway.env = env
    return gateway


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--baseline-python", type=Path, help="Python from a venv with the baseline dependencies")
    parser.add_argument("--mock-port", type=int, default=18101)
    parser.add_argument("--gateway-port", type=int, default=18102)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    upstream = f"http://127.0.0.1:{args.mock_port}"
    base_url = f"http://127.0.0.1:{args.gateway_port}"
    mock = make_mock_backend(args.mock_port, extra_env={
        "MOCK_MAX_CONCURRENCY": "2", "MOCK_TOKEN_DELAY_SECONDS": "0.025",
        "MOCK_PRESSURE_METRICS": "1", "MOCK_FORCE_MODE": "normal",
    })

    results = []
    mock.start()
    try:
        if not mock.is_running() or not wait_until_healthy(f"{upstream}/healthz"):
            raise RuntimeError("mock backend failed to start")
        for i, seed in enumerate(SEEDS):
            for mode in MODES[i:] + MODES[:i]:
                gateway = configured_gateway(
                    mode, args.baseline_root.resolve(), args.baseline_python, args.gateway_port, upstream,
                )
                result = run_case(mode, seed, args.out, gateway, base_url)
                results.append(result)
                print("MOCK_RESULT " + json.dumps(result), flush=True)
    finally:
        mock.stop()
    report = {"synthetic": True, "slo_ttft_s": SLO_TTFT, "slo_e2e_s": SLO_E2E, "results": results}
    (args.out / "comparison.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
