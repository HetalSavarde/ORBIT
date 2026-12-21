import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1] / "spikes" / "docker-control" / "test_container_control.py"
)
SPEC = importlib.util.spec_from_file_location("orbit_spike_control", SCRIPT)
spike = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = spike
SPEC.loader.exec_module(spike)


class MockContainer:
    def __init__(self, attrs=None, stats=None):
        self.attrs = attrs or {
            "Name": "/orbit-test",
            "State": {"Status": "running"},
            "HostConfig": {
                "NanoCpus": 0,
                "CpuPeriod": 0,
                "CpuQuota": -1,
                "CpuShares": 1024,
            },
        }
        self.id = "container-id"
        self.status = "running"
        self.stats_value = stats or {}
        self.updated = []
        self.pause_count = 0
        self.unpause_count = 0

    def reload(self):
        return None

    def update(self, **kwargs):
        # Mirror docker-py 7.x: container.update() has no nano_cpus argument.
        allowed = {"cpu_period", "cpu_quota", "cpu_shares"}
        for key in kwargs:
            if key not in allowed:
                raise TypeError(f"update() got an unexpected keyword argument {key!r}")
        self.updated.append(kwargs)
        host = self.attrs.setdefault("HostConfig", {})
        host.update(
            {
                "NanoCpus": host.get("NanoCpus", 0),
                "CpuPeriod": kwargs.get("cpu_period", host.get("CpuPeriod", 0)),
                "CpuQuota": kwargs.get("cpu_quota", host.get("CpuQuota", -1)),
                "CpuShares": kwargs.get("cpu_shares", host.get("CpuShares", 0)),
            }
        )

    def pause(self):
        self.pause_count += 1
        self.attrs["State"]["Status"] = "paused"

    def unpause(self):
        self.unpause_count += 1
        self.attrs["State"]["Status"] = "running"

    def stats(self, stream=False):
        return self.stats_value


def test_container_identification_requires_explicit_name():
    client = SimpleNamespace(
        containers=SimpleNamespace(get=lambda name: (_ for _ in ()).throw(AssertionError()))
    )

    with pytest.raises(spike.SafetyError, match="required"):
        spike.get_explicit_container(client, "")


def test_original_cpu_snapshot_and_missing_values():
    container = MockContainer(
        {
            "Name": "/orbit-test",
            "State": {"Status": "running"},
            "HostConfig": {"NanoCpus": 0},
        }
    )
    snapshot = spike.CpuSnapshot.from_container(container)

    assert snapshot.nano_cpus == 0
    assert snapshot.cpu_period is None
    assert snapshot.cpu_quota is None
    assert snapshot.cpu_shares is None


def test_cpu_restoration_uses_original_snapshot():
    container = MockContainer()
    snapshot = spike.CpuSnapshot.from_container(container)
    container.update(cpu_period=100_000, cpu_quota=10_000)

    errors = spike.restore_container(container, snapshot, False)

    assert errors == []
    assert container.updated[-1] == snapshot.update_kwargs()
    assert spike.CpuSnapshot.from_container(container).same_limit_as(snapshot)


def test_repeated_cleanup_is_idempotent():
    container = MockContainer()
    snapshot = spike.CpuSnapshot.from_container(container)
    container.attrs["State"]["Status"] = "paused"

    first = spike.restore_container(container, snapshot, True)
    second = spike.restore_container(container, snapshot, True)

    assert first == []
    assert second == []
    assert container.unpause_count == 1
    assert container.attrs["State"]["Status"] == "running"


def test_cpu_stats_parsing_handles_zero_values():
    assert spike.parse_cpu_stats({"cpu_stats": {}, "precpu_stats": {}}) == {
        "cpu_percent": None,
        "total_cpu_usage": None,
        "system_cpu_usage": None,
        "online_cpus": None,
    }


def test_cpu_stats_calculates_percentage():
    stats = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 300},
            "system_cpu_usage": 1000,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 900,
        },
    }

    parsed = spike.parse_cpu_stats(stats)

    assert parsed["cpu_percent"] == pytest.approx(400.0)


def test_local_docker_verification_rejects_remote_host():
    client = SimpleNamespace(
        api=SimpleNamespace(base_url="tcp://127.0.0.1:2375"),
        ping=lambda: None,
    )

    with pytest.raises(spike.SafetyError, match="remote Docker"):
        spike.verify_local_docker(client)


def test_cleanup_reports_unpause_failure():
    class FailingContainer(MockContainer):
        def unpause(self):
            raise RuntimeError("cannot unpause")

    container = FailingContainer()
    snapshot = spike.CpuSnapshot.from_container(container)
    container.attrs["State"]["Status"] = "paused"

    errors = spike.restore_container(container, snapshot, True)

    assert any("failed to unpause" in error for error in errors)


def test_cleanup_reports_cpu_update_failure():
    class FailingContainer(MockContainer):
        def update(self, **kwargs):
            raise RuntimeError("cannot update")

    container = FailingContainer()
    snapshot = spike.CpuSnapshot.from_container(container)

    errors = spike.restore_container(container, snapshot, False)

    assert any("failed to restore CPU" in error for error in errors)
