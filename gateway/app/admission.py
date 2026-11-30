"""Per-process admission feedback from vLLM pressure and recent Gateway outcomes."""

import asyncio
import logging
import math
import time
from collections import deque
from dataclasses import dataclass

import httpx
from prometheus_client.parser import text_string_to_metric_families

from .metrics import (
    GUARD_DECISIONS,
    GUARD_LIMIT,
    GUARD_OBSERVED,
    GUARD_STATE,
    GUARD_TELEMETRY,
    GUARD_TRANSITIONS,
)

logger = logging.getLogger("gateway.admission")
STATES = ("NORMAL", "WARNING", "OVERLOADED", "RECOVERING", "METRICS_UNAVAILABLE")
MAX_METRICS_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class Pressure:
    running: float
    waiting: float
    kv_ratio: float


def parse_pressure(text: str) -> Pressure:
    wanted = {
        "vllm:num_requests_running",
        "vllm:num_requests_waiting",
        "vllm:kv_cache_usage_perc",
        "vllm:gpu_cache_usage_perc",
    }
    series = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            if sample.name in wanted:
                series.setdefault(sample.name, []).append(sample.value)

    running = series.get("vllm:num_requests_running", [])
    waiting = series.get("vllm:num_requests_waiting", [])
    kv = series.get("vllm:kv_cache_usage_perc") or series.get("vllm:gpu_cache_usage_perc", [])
    if not (running and waiting and kv):
        raise ValueError("vLLM pressure gauges are missing")
    if any(not math.isfinite(value) or value < 0 for value in [*running, *waiting, *kv]) or max(kv) > 1:
        raise ValueError("vLLM pressure gauges are invalid")
    return Pressure(sum(running), sum(waiting), max(kv))


class Guard:
    def __init__(self, settings, clock=time.monotonic):
        self.config = settings
        self.clock = clock
        self.limit = settings.max_inflight
        self.state = "METRICS_UNAVAILABLE"
        self.updated = None
        self.last_decrease = -math.inf
        self.last_increase = clock()
        self.healthy = 0
        self.failures = deque(maxlen=512)
        self.generated = deque(maxlen=512)
        self._publish()

    def observe(self, outcome):
        if outcome in {"success", "backend_error", "stream_error"}:
            self.failures.append((self.clock(), outcome != "success"))

    def observe_delta(self, elapsed):
        self.generated.append((self.clock(), elapsed))

    def active_limit(self):
        now = self.clock()
        if self.updated is None or now - self.updated >= self.config.guard_ttl:
            self.healthy = 0
            self._set("METRICS_UNAVAILABLE", self.config.max_inflight, "stale_metrics")
        return self.limit

    def update(self, pressure):
        now = self.clock()
        self.active_limit()
        self.updated = now
        GUARD_OBSERVED.labels(signal="running").set(pressure.running)
        GUARD_OBSERVED.labels(signal="waiting").set(pressure.waiting)
        GUARD_OBSERVED.labels(signal="kv_ratio").set(pressure.kv_ratio)
        failures = self._recent(self.failures, now)
        delays = sorted(self._recent(self.generated, now))
        cfg = self.config
        reason = None
        if pressure.waiting >= cfg.guard_waiting_limit:
            reason = "backend_queue"
        elif pressure.kv_ratio >= cfg.guard_kv_high:
            reason = "kv_pressure"
        elif len(failures) >= cfg.guard_min_samples and sum(failures) / len(failures) >= cfg.guard_error_ratio:
            reason = "error_ratio"
        elif len(delays) >= cfg.guard_min_samples and delays[math.ceil(len(delays) * 0.95) - 1] >= cfg.guard_delta_slo:
            reason = "first_delta"

        if reason:
            self.healthy = 0
            limit = self.limit
            if now - self.last_decrease >= cfg.guard_decrease_seconds:
                limit = max(cfg.guard_min, math.floor(limit * 0.7))
                self.last_decrease = now
            self.last_increase = now
            self._set("OVERLOADED", limit, reason)
        elif pressure.waiting or pressure.kv_ratio > cfg.guard_kv_low:
            self.healthy = 0
            self.last_increase = now
            self._set("WARNING", self.limit, "moderate_pressure")
        else:
            self.healthy += 1
            if self.state != "NORMAL" and self.healthy < 2:
                self._set("RECOVERING", self.limit, "healthy_sample")
                return
            limit = self.limit
            if now - self.last_increase >= cfg.guard_increase_seconds:
                limit = min(cfg.guard_max, limit + 1)
                self.last_increase = now
            state = "NORMAL" if limit == cfg.guard_max else "RECOVERING"
            self._set(state, limit, "healthy_sample")

    def _recent(self, samples, now):
        cutoff = now - self.config.guard_sample_window
        while samples and samples[0][0] < cutoff:
            samples.popleft()
        return [value for _, value in samples]

    def _set(self, state, limit, reason):
        if self.state == state and self.limit == limit:
            return
        if self.state != state:
            GUARD_TRANSITIONS.labels(previous=self.state, state=state).inc()
        self.state, self.limit = state, limit
        GUARD_DECISIONS.labels(reason=reason).inc()
        self._publish()
        logger.info("event=guard_decision state=%s limit=%s reason=%s", state, limit, reason)

    def _publish(self):
        GUARD_LIMIT.set(self.limit)
        GUARD_TELEMETRY.set(int(self.state != "METRICS_UNAVAILABLE"))
        for state in STATES:
            GUARD_STATE.labels(state=state).set(int(state == self.state))


async def collect_pressure(client, url, timeout):
    body = bytearray()
    async with asyncio.timeout(timeout):
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MAX_METRICS_BYTES:
                    raise ValueError("metrics response exceeds size limit")
                body.extend(chunk)
    return parse_pressure(body.decode("utf-8"))


async def poll_pressure(client, url, guard, on_update):
    config = guard.config
    while True:
        try:
            guard.update(await collect_pressure(client, url, min(config.guard_poll_seconds, 2)))
        except (httpx.HTTPError, ValueError, TimeoutError):
            # A transient miss can use the last observation only until its TTL.
            guard.active_limit()
        on_update()
        await asyncio.sleep(config.guard_poll_seconds)
