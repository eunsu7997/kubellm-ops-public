"""Closed-loop concurrency sweep: find where a single-GPU vLLM stops scaling.

For each concurrency level C, C workers send streaming chat requests back to back for a fixed
number of requests per level. Per level it reports throughput, TTFT and end-to-end percentiles
and the error rate (every scheduled request is in the denominator). The knee is the first level
whose added throughput is small while latency grows, which is the evidence for choosing
GATEWAY_MAX_INFLIGHT.

Without --execute it only prints the plan. It never changes the server.

    python scripts/load-test/concurrency_sweep.py --base-url http://127.0.0.1:18003 \
        --model Qwen/Qwen2.5-0.5B-Instruct --levels 1,2,4,8,16,32 --requests-per-level 64 \
        --execute --out results/sweep-$(date +%Y%m%d)
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_LEVEL = 64
PROMPT = "Explain in three sentences why GPU memory limits LLM batch size."


@dataclass
class Result:
    level: int
    index: int
    status: str  # success | http_<code> | transport_error | incomplete | invalid_sse | deadline_exceeded
    ttft_s: float | None
    e2e_s: float
    chunks: int
    completion_tokens: int | None = None


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100). None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def summarize(level: int, results: list[Result], wall_s: float) -> dict:
    ok = [r for r in results if r.status == "success"]
    ttft = [r.ttft_s for r in ok if r.ttft_s is not None]
    e2e = [r.e2e_s for r in ok]
    scheduled = len(results)
    usage = [result.completion_tokens for result in ok if result.completion_tokens is not None]
    tpot = [(r.e2e_s - r.ttft_s) / (r.completion_tokens - 1) for r in ok
            if r.ttft_s is not None and r.completion_tokens is not None and r.completion_tokens > 1]
    return {
        "concurrency": level,
        "scheduled": scheduled,
        "success": len(ok),
        "error_rate": (scheduled - len(ok)) / scheduled if scheduled else None,
        "throughput_rps": len(ok) / wall_s if wall_s > 0 else None,
        "chunks_per_s": sum(r.chunks for r in ok) / wall_s if wall_s > 0 else None,
        "usage_observed": len(usage),
        "completion_tokens_per_s": sum(usage) / wall_s if usage and len(usage) == len(ok) and wall_s > 0 else None,
        "tpot_e2e_approx_p50_s": percentile(tpot, 50),
        "ttft_p50_s": percentile(ttft, 50),
        "ttft_p95_s": percentile(ttft, 95),
        "ttft_p99_s": percentile(ttft, 99),
        "e2e_p50_s": percentile(e2e, 50),
        "e2e_p95_s": percentile(e2e, 95),
        "e2e_p99_s": percentile(e2e, 99),
        "wall_s": wall_s,
    }


def find_knee(levels: list[dict], *, min_gain: float = 0.10, latency_factor: float = 2.0) -> int | None:
    """Last level worth using: before throughput gain drops under min_gain while p99 TTFT
    grows by latency_factor over the lowest level, or before errors appear."""
    best, prev, base_ttft = None, None, None
    for cur in levels:
        # A failed or unmeasured level cannot support a capacity recommendation.
        # Keep its position: filtering it out would bridge across a failed run.
        if (cur["error_rate"] != 0 or cur["throughput_rps"] is None or cur["throughput_rps"] <= 0
                or cur["ttft_p99_s"] is None):
            return best
        if prev is None:
            base_ttft = cur["ttft_p99_s"]
        else:
            gain = (cur["throughput_rps"] - prev["throughput_rps"]) / prev["throughput_rps"]
            if gain < min_gain and cur["ttft_p99_s"] >= latency_factor * base_ttft:
                return best
        best = cur["concurrency"]
        prev = cur
    return best


async def _one(client, url: str, body: dict, level: int, index: int, timeout: float) -> Result:
    import httpx

    start = time.perf_counter()
    ttft = None
    chunks = 0
    done = False
    tokens = None
    try:
        async with asyncio.timeout(timeout), client.stream("POST", url, json=body, timeout=timeout) as resp:
            if resp.status_code != 200:
                await resp.aread()
                return Result(level, index, f"http_{resp.status_code}", None, time.perf_counter() - start, 0)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    done = True
                    break
                try:
                    event = json.loads(payload)
                    usage = event.get("usage") if isinstance(event, dict) else None
                    count = usage.get("completion_tokens") if isinstance(usage, dict) else None
                    if type(count) is int and count >= 0:
                        tokens = count
                    choices = event["choices"]
                    if not isinstance(choices, list):
                        raise ValueError("choices must be a list")
                    contents = [choice["delta"].get("content") for choice in choices]
                except (ValueError, KeyError, TypeError, AttributeError):
                    return Result(level, index, "invalid_sse", ttft, time.perf_counter() - start, chunks)
                if not any(isinstance(content, str) and content for content in contents):
                    continue  # Role, finish and usage events are not generated text.
                if ttft is None:
                    ttft = time.perf_counter() - start
                chunks += 1
    except TimeoutError:
        return Result(level, index, "deadline_exceeded", ttft, time.perf_counter() - start, chunks)
    except httpx.HTTPError:
        return Result(level, index, "transport_error", ttft, time.perf_counter() - start, chunks)
    status = "success" if done and chunks else "incomplete"
    return Result(level, index, status, ttft, time.perf_counter() - start, chunks, tokens)


async def run_level(
    base_url: str, model: str, level: int, total: int, max_tokens: int, timeout: float, *, on_result=None,
):
    import httpx

    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    body = {"model": model, "stream": True, "max_tokens": max_tokens, "temperature": 0,
            "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": PROMPT}]}
    queue = list(range(total))
    results: list[Result] = []

    async with httpx.AsyncClient() as client:
        async def worker():
            while queue:
                index = queue.pop()
                result = await _one(client, url, body, level, index, timeout)
                results.append(result)
                if on_result is not None:
                    on_result(result)

        start = time.perf_counter()
        await asyncio.gather(*(worker() for _ in range(level)))
        wall = time.perf_counter() - start
    return results, wall


def parse_levels(text: str) -> list[int]:
    levels = sorted({int(x) for x in text.split(",") if x.strip()})
    if not levels or levels[0] < 1 or levels[-1] > MAX_LEVEL:
        raise argparse.ArgumentTypeError(f"levels must be within 1..{MAX_LEVEL}")
    return levels


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--levels", type=parse_levels, default=parse_levels("1,2,4,8,16"))
    ap.add_argument("--requests-per-level", type=int, default=32)
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--timeout", type=float, default=60, help="total request deadline in seconds")
    ap.add_argument("--cooldown", type=float, default=5, help="seconds between levels")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--warmup-requests", type=int, default=0)
    ap.add_argument("--progress-jsonl", type=Path, help="exclusive, append-only request journal for supervision")
    ap.add_argument("--execute", action="store_true", help="actually send requests")
    args = ap.parse_args(argv)
    if not 0 <= args.warmup_requests <= 64:
        ap.error("warmup count must be within 0..64")
    if args.requests_per_level < 1 or args.max_tokens < 1:
        ap.error("requests-per-level and max-tokens must be positive")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        ap.error("timeout must be finite and positive")
    if not math.isfinite(args.cooldown) or args.cooldown < 0:
        ap.error("cooldown must be finite and non-negative")

    plan = {"base_url": args.base_url, "model": args.model, "levels": args.levels,
            "requests_per_level": args.requests_per_level, "max_tokens": args.max_tokens,
            "warmup_requests": args.warmup_requests}
    print(json.dumps({"plan": plan}, ensure_ascii=False))
    if not args.execute:
        print("dry run: add --execute to send requests")
        return 0

    if args.out:
        try:
            args.out.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            ap.error(f"output already exists: {args.out}")

    summaries, rows = [], []
    progress = args.progress_jsonl.open("x", encoding="utf-8") if args.progress_jsonl else None

    def journal(result):
        if progress is not None:
            record = {"request_id": result.level * args.requests_per_level + result.index,
                      "category": result.status, **asdict(result)}
            progress.write(json.dumps(record) + "\n")
            progress.flush()

    try:
        if args.warmup_requests:
            warmup, _ = asyncio.run(run_level(args.base_url, args.model, 1, args.warmup_requests,
                                               args.max_tokens, args.timeout))
            if any(result.status != "success" for result in warmup):
                print("stopping: warmup request failed")
                return 1
        for i, level in enumerate(args.levels):
            if i:
                time.sleep(args.cooldown)
            results, wall = asyncio.run(run_level(args.base_url, args.model, level, args.requests_per_level,
                                                  args.max_tokens, args.timeout, on_result=journal))
            summary = summarize(level, results, wall)
            summaries.append(summary)
            rows.extend(asdict(r) for r in results)
            print(json.dumps(summary))
            if summary["error_rate"] and summary["error_rate"] > 0.5:
                print("stopping: more than half of the requests failed at this level")
                break
    finally:
        if progress is not None:
            progress.close()

    report = {"plan": plan, "levels": summaries, "knee_concurrency": find_knee(summaries)}
    print(json.dumps({"knee_concurrency": report["knee_concurrency"]}))
    if args.out:
        (args.out / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        with (args.out / "requests.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(Result.__dataclass_fields__))
            writer.writeheader()
            writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
