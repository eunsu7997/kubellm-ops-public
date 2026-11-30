import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_v2_dashboards_are_provisionable_and_use_the_existing_datasource():
    files = sorted((ROOT / "monitoring/grafana/dashboards").glob("kubellm-v2-*.json"))
    assert len(files) == 5
    ids = set()
    for path in files:
        dashboard = json.loads(path.read_text(encoding="utf-8"))
        assert dashboard["uid"] not in ids
        ids.add(dashboard["uid"])
        panels = dashboard["panels"]
        assert len({panel["id"] for panel in panels}) == len(panels)
        assert all(panel["datasource"]["uid"] == "prometheus" and panel["targets"] for panel in panels)
        assert all(target["expr"] for panel in panels for target in panel["targets"])


def test_autoscaling_is_opt_in_and_targets_only_the_mock_gateway():
    overlay = ROOT / "k8s/overlays/mock-autoscale"
    bundle = yaml.safe_load((overlay / "kustomization.yaml").read_text())
    hpa = yaml.safe_load((overlay / "gateway-hpa.yaml").read_text())
    assert set(bundle["resources"]) == {
        "../../base", "../../gateway", "../../mock", "../../network", "gateway-hpa.yaml",
    }
    assert hpa["spec"]["scaleTargetRef"]["name"] == "gateway"
    assert hpa["spec"]["metrics"][0]["resource"]["name"] == "cpu"
    assert "gateway-hpa" not in (ROOT / "k8s/overlays/gpu/kustomization.yaml").read_text(encoding="utf-8")
