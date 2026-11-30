"""Read the pinned vLLM profile, Docker availability and GPU launch headroom."""

import argparse
import csv
import json
import math
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE_FILE = "docker-compose.vllm-secure.yml"


def capture(*command, env=None):
    try:
        result = subprocess.run(
            command, check=True, capture_output=True, encoding="utf-8", errors="replace",
            cwd=ROOT, env=env, timeout=12,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip()


def profile_from_compose(compose):
    service = compose["services"]["vllm"]
    command = service["command"]
    image = service["image"]

    def arg(flag):
        if command.count(flag) != 1:
            raise ValueError("missing or ambiguous vLLM option")
        return command[command.index(flag) + 1]

    revision = arg("--revision")
    utilization = float(arg("--gpu-memory-utilization"))
    if not re.fullmatch(r"[0-9a-f]{40}", revision) or not re.search(r"@sha256:[0-9a-f]{64}$", image):
        raise ValueError("vLLM image digest and model revision must be pinned")
    if not 0 < utilization <= 1:
        raise ValueError("invalid vLLM GPU memory proportion")
    return {"model": arg("--model"), "revision": revision, "image": image, "memory_utilization": utilization}


def parse_gpu(output):
    rows = list(csv.reader(output.splitlines(), skipinitialspace=True))
    if len(rows) != 1 or len(rows[0]) != 5:
        raise ValueError("expected one GPU observation")
    name, total, free, temperature, driver = rows[0]
    total, free, temperature = int(total), int(free), int(temperature)
    if not 0 <= free <= total or total == 0 or not 0 <= temperature <= 120:
        raise ValueError("invalid GPU observation")
    return {"name": name, "total_mib": total, "free_mib": free, "temperature_c": temperature, "driver": driver}


def blockers(profile, gpu, docker_version):
    reasons = []
    if not docker_version:
        reasons.append("docker_engine_unavailable")
    if profile is None:
        reasons.append("vllm_profile_unavailable_or_invalid")
    if gpu is None:
        return [*reasons, "gpu_observation_unavailable"]
    if gpu["temperature_c"] >= 80:
        reasons.append("gpu_temperature_cutoff")
    if gpu["free_mib"] < 512:
        reasons.append("gpu_free_memory_cutoff")
    if profile is not None and gpu["free_mib"] < math.ceil(gpu["total_mib"] * profile["memory_utilization"]):
        reasons.append("free_vram_below_configured_model_budget")
    return reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu-index", type=int, default=0)
    args = parser.parse_args()
    if args.gpu_index < 0:
        parser.error("GPU index must be nonnegative")
    # Compose needs a value to render an unrelated Grafana field. This value is never used to start services.
    env = dict(os.environ)
    env.setdefault("KUBELLM_SECURE_GRAFANA_PASSWORD", "render-only")
    profile = None
    rendered = capture("docker", "compose", "-f", PROFILE_FILE, "config", "--format", "json", env=env)
    if rendered is not None:
        try:
            profile = profile_from_compose(json.loads(rendered))
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    gpu = None
    observation = capture(
        "nvidia-smi", "--id", str(args.gpu_index), "--query-gpu=name,memory.total,memory.free,temperature.gpu,driver_version",
        "--format=csv,noheader,nounits",
    )
    if observation is not None:
        try:
            gpu = parse_gpu(observation)
        except ValueError:
            pass
    engine = capture("docker", "version", "--format", "{{.Server.Version}}")
    reasons = blockers(profile, gpu, engine)
    report = {"profile": profile, "gpu": gpu, "docker_engine": engine or None, "launch_blockers": reasons}
    if profile and gpu:
        report["configured_launch_budget_mib"] = math.ceil(gpu["total_mib"] * profile["memory_utilization"])
    print(json.dumps(report, indent=2))
    return 2 if reasons else 0


if __name__ == "__main__":
    raise SystemExit(main())
