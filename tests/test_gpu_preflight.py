import pytest

from scripts.ops.gpu_preflight import blockers, parse_gpu, profile_from_compose


def profile(revision="a" * 40):
    image = "vllm/vllm-openai@sha256:" + "b" * 64
    command = ["--model", "Qwen/test", "--revision", revision, "--gpu-memory-utilization", "0.4"]
    return profile_from_compose({"services": {"vllm": {"command": command, "image": image}}})


def test_launch_budget_blocks_shortage_above_the_soak_floor():
    snapshot = parse_gpu("NVIDIA RTX, 8188, 2215, 61, 616.92")
    assert blockers(profile(), snapshot, None) == [
        "docker_engine_unavailable", "free_vram_below_configured_model_budget",
    ]
    assert not blockers(profile(), {**snapshot, "free_mib": 3276}, "29.8.0")
    assert blockers(profile(), {**snapshot, "free_mib": 3275}, "29.8.0")


def test_preflight_handles_missing_sensor_and_unpinned_model():
    assert blockers(None, None, "29.8.0") == ["vllm_profile_unavailable_or_invalid", "gpu_observation_unavailable"]
    with pytest.raises(ValueError, match="pinned"):
        profile("main")
    with pytest.raises(ValueError, match="one GPU"):
        parse_gpu("GPU, 10, 9, 50, 600\nGPU, 10, 9, 50, 600")
