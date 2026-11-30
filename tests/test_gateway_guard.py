import asyncio
from pathlib import Path

import httpx
import pytest

from gateway.app.admission import Guard, Pressure, collect_pressure, parse_pressure
from gateway.app.config import Settings

OK = Pressure(running=2, waiting=0, kv_ratio=0.4)
BUSY = Pressure(running=3, waiting=2, kv_ratio=0.9)


def test_archived_vllm_gauges_parse():
    archive = Path("evidence/gpu-vllm-local/retry-20261011/06_vllm-metrics.txt")
    capture = archive.read_text(encoding="utf-8-sig")
    # The archived command records the method, URL and status before the response body.
    response_body = capture[capture.index("# HELP "):]
    pressure = parse_pressure(response_body)
    assert 0 <= pressure.kv_ratio <= 1
    assert pressure.running >= 0
    assert pressure.waiting >= 0


def exposition(kv="0.55"):
    return "\n".join((
        "# TYPE vllm:num_requests_running gauge",
        'vllm:num_requests_running{engine="0"} 2',
        'vllm:num_requests_running{engine="1"} 3',
        "# TYPE vllm:num_requests_waiting gauge",
        "vllm:num_requests_waiting 4",
        "# TYPE vllm:gpu_cache_usage_perc gauge",
        f'vllm:gpu_cache_usage_perc{{engine="0"}} {kv}',
        'vllm:gpu_cache_usage_perc{engine="1"} 0.40',
    )) + "\n"


def test_legacy_gauge_names_and_aggregation():
    assert parse_pressure(exposition()) == Pressure(5, 4, 0.55)


@pytest.mark.parametrize("text", [
    exposition("NaN"), exposition("1.1"), exposition("-1"), "process_cpu_seconds_total 0\n",
])
def test_invalid_or_missing_pressure_is_rejected(text):
    with pytest.raises(ValueError):
        parse_pressure(text)


def test_overload_cooldown_and_fallback():
    time = [0]
    config = Settings(guard_enabled=True, max_inflight=4, guard_max=6)
    guard = Guard(config, clock=lambda: time[0])
    assert (guard.active_limit(), guard.state) == (4, "METRICS_UNAVAILABLE")

    guard.update(BUSY)
    assert (guard.limit, guard.state) == (2, "OVERLOADED")
    time[0] = 1
    guard.update(BUSY)
    assert guard.limit == 2
    time[0] = 5
    guard.update(BUSY)
    assert guard.limit == 1

    for elapsed in (6, 12, 19):
        time[0] = elapsed
        guard.update(OK)
        assert guard.limit == 1
    assert guard.state == "RECOVERING"
    time[0] = 20
    guard.update(OK)
    assert guard.limit == 2
    time[0] = 30
    assert (guard.active_limit(), guard.state) == (4, "METRICS_UNAVAILABLE")


def test_local_sample_floor_and_warning_threshold():
    time = [0]
    guard = Guard(Settings(guard_enabled=True, max_inflight=3, guard_min_samples=3), lambda: time[0])
    guard.observe_delta(4)
    guard.observe_delta(4)
    guard.update(Pressure(3, 0, 0.70))
    assert (guard.state, guard.limit) == ("WARNING", 3)
    guard.observe_delta(4)
    guard.update(OK)
    assert (guard.state, guard.limit) == ("OVERLOADED", 2)


def test_scrape_checks_status_and_total_timeout():
    async def scenario():
        async def handle(request):
            if request.url.path == "/slow":
                await asyncio.Event().wait()
            if request.url.path == "/metrics":
                return httpx.Response(200, text=exposition())
            return httpx.Response(503)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            assert await collect_pressure(client, "http://backend.invalid/metrics", 1) == Pressure(5, 4, 0.55)
            with pytest.raises(httpx.HTTPStatusError):
                await collect_pressure(client, "http://backend.invalid/unavailable", 1)
            with pytest.raises(TimeoutError):
                await collect_pressure(client, "http://backend.invalid/slow", 0.01)

    asyncio.run(scenario())


def test_adaptive_mode_requires_a_bounded_fallback():
    with pytest.raises(ValueError, match="static fallback"):
        Settings(guard_enabled=True, max_inflight=0)
