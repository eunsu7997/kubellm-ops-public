"""Verify real incident alert delivery on a temporary CPU-only Docker Compose stack."""

import argparse
import json
import subprocess
import time
import uuid
from pathlib import Path

import httpx

GATEWAY = "http://127.0.0.1:18113"
PROMETHEUS = "http://127.0.0.1:19113"
RECEIVER = "http://127.0.0.1:19114"
ALERT = "GatewayScrapeMissing"


def wait_for(label, probe, timeout=65):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if observation := probe():
                return observation
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    raise TimeoutError(label)


def gateway_up(client):
    response = client.get(f"{PROMETHEUS}/api/v1/query", params={"query": 'up{job="gateway"}'})
    response.raise_for_status()
    return any(result["value"][1] == "1" for result in response.json()["data"]["result"])


def delivery_events(client):
    response = client.get(f"{RECEIVER}/events")
    response.raise_for_status()
    events = response.json()["events"]
    return [
        {"status": event["status"], "received_at": event["received_at"]}
        for event in events if any(
            alert["labels"].get("alertname") == ALERT and alert["labels"].get("job") == "gateway"
            and alert["status"] == event["status"]
            for alert in event["alerts"]
        )
    ]


def exercise(compose, client, report):
    payload = {"messages": [{"role": "user", "content": "alert recovery canary"}]}

    def chat_completed():
        response = client.post(f"{GATEWAY}/v1/chat/completions", json=payload)
        if response.status_code != 200:
            return False
        content = response.json()["choices"][0]["message"]["content"]
        return "alert recovery canary" in content

    def received(status):
        return next((event for event in delivery_events(client) if event["status"] == status), None)

    compose("up", "-d", "--no-build")
    wait_for("gateway does not serve the initial canary", chat_completed)
    wait_for("Prometheus did not scrape the healthy Gateway", lambda: gateway_up(client))
    wait_for("receiver did not become ready", lambda: client.get(f"{RECEIVER}/healthz").status_code == 200)
    if delivery_events(client):
        raise RuntimeError("target alert was received before the fault")

    compose("stop", "gateway")
    stopped_at = time.monotonic()
    report["firing"] = wait_for("firing webhook did not arrive", lambda: received("firing"))
    report["seconds_to_fire_after_stop"] = round(time.monotonic() - stopped_at, 3)
    if received("resolved"):
        raise RuntimeError("resolved webhook arrived before recovery")

    compose("start", "gateway")
    restarted_at = time.monotonic()
    wait_for("gateway did not recover inference", chat_completed)
    wait_for("Prometheus did not recover its scrape", lambda: gateway_up(client))
    report["resolved"] = wait_for("resolved webhook did not arrive", lambda: received("resolved"))
    report["seconds_to_resolve_after_restart"] = round(time.monotonic() - restarted_at, 3)
    report["gateway_canary_recovered"] = True
    report["delivered_statuses"] = [event["status"] for event in delivery_events(client)]
    if report["delivered_statuses"] != ["firing", "resolved"]:
        raise RuntimeError("expected one firing and one resolved delivery in order")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = "kubellm-alert-" + uuid.uuid4().hex[:10]
    config = Path(__file__).with_name("alert-delivery.compose.yml")

    def compose(*arguments, check=True):
        return subprocess.run(
            ["docker", "compose", "-p", project, "-f", str(config), *arguments],
            check=check, timeout=120,
        )

    report = {"alert": ALERT, "backend": "CPU mock", "success": False}
    try:
        with httpx.Client(timeout=3, trust_env=False) as client:
            exercise(compose, client, report)
        report["success"] = True
    finally:
        compose("down", "-v", check=False)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("ALERT_DELIVERY " + json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
