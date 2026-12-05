import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent


def load(p):
    return json.loads((ROOT / p).read_text())


def test_sample_orbit_yaml_valid():
    schema = load("schemas/orbit.schema.json")
    data = yaml.safe_load((ROOT / "examples/sample-shop/orbit.yaml").read_text())
    Draft202012Validator(schema).validate(data)


def test_scenarios_valid():
    schema = load("schemas/scenario.schema.json")
    files = list((ROOT / "scenarios").glob("*.yaml"))
    assert files
    for f in files:
        Draft202012Validator(schema).validate(yaml.safe_load(f.read_text()))


def test_mock_metrics_match_ws_schema():
    schema = load("schemas/ws-metric.schema.json")
    for msg in load("ui/public/mock-metrics.json"):
        Draft202012Validator(schema).validate(msg)
