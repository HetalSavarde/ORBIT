from types import SimpleNamespace

import pytest

from orbit.docker_control import (
    ContainerSnapshot,
    CpuSnapshot,
    DockerControlService,
    SafetyError,
    parse_cpu_stats,
)
from orbit.fault_control import DockerCpuLimitFault, DockerPauseFault, FaultController


class MockContainer:
    def __init__(self, container_id="container-id", name="orbit-api", status="running"):
        self.id = container_id
        self.name = name
        self.status = status
        self.attrs = {
            "Name": f"/{name}",
            "State": {"Status": status},
            "HostConfig": {
                "NanoCpus": 0,
                "CpuPeriod": 100000,
                "CpuQuota": -1,
                "CpuShares": 1024,
            },
        }
        self.updates = []
        self.pause_count = 0
        self.unpause_count = 0
        self.stats_value = {}

    def reload(self):
        return None

    def update(self, **kwargs):
        # Mirror docker-py 7.x: container.update() has no nano_cpus argument.
        keys = {
            "cpu_period": "CpuPeriod",
            "cpu_quota": "CpuQuota",
            "cpu_shares": "CpuShares",
        }
        for key in kwargs:
            if key not in keys:
                raise TypeError(f"update() got an unexpected keyword argument {key!r}")
        self.updates.append(kwargs)
        for key, value in kwargs.items():
            self.attrs["HostConfig"][keys[key]] = value

    def pause(self):
        self.pause_count += 1
        self.status = "paused"
        self.attrs["State"]["Status"] = "paused"

    def unpause(self):
        self.unpause_count += 1
        self.status = "running"
        self.attrs["State"]["Status"] = "running"

    def stats(self, stream=False):
        return self.stats_value


class MockDockerClient:
    def __init__(self, container=None):
        self.container = container or MockContainer()
        self.api = SimpleNamespace(base_url="unix:///var/run/docker.sock")
        self.containers = SimpleNamespace(get=self._get)

    def _get(self, ref):
        if ref not in {self.container.id, self.container.name} and not self.container.id.startswith(
            ref
        ):
            raise AssertionError(f"unexpected container lookup: {ref}")
        return self.container

    def ping(self):
        return True

    def close(self):
        return None


def service(container=None):
    client = MockDockerClient(container)
    return DockerControlService(client, {"api": "orbit-api"}), client


@pytest.fixture(autouse=True)
def clear_docker_host(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)


def test_cpu_fault_can_restore_original_values_and_running_state():
    control, client = service()
    before = control.snapshot("api")

    control.set_cpu_limit("api", 100_000_000)
    control.pause("api")
    errors = control.restore("api", before)

    assert errors == []
    assert control.snapshot("api") == before
    assert client.container.attrs["State"]["Status"] == "running"
    assert client.container.updates[-1] == before.cpu.update_kwargs()


def test_pause_and_unpause_are_idempotent():
    control, client = service()

    control.pause("api")
    control.pause("api")
    control.unpause("api")
    control.unpause("api")

    assert client.container.pause_count == 1
    assert client.container.unpause_count == 1


def test_operations_reject_services_outside_allowlist():
    control, _ = service()

    with pytest.raises(SafetyError, match="allowlist"):
        control.pause("database")


def test_remote_docker_host_is_rejected(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:2375")

    with pytest.raises(SafetyError, match="remote Docker"):
        service()


def test_unrecognized_docker_host_is_rejected(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "custom://docker-daemon")

    with pytest.raises(SafetyError, match="Cannot verify local Docker endpoint"):
        service()


def test_allowlist_requires_exact_container_name_or_full_id():
    client = MockDockerClient()

    with pytest.raises(SafetyError, match="exact"):
        DockerControlService(client, {"api": "container"})


def test_cpu_limit_is_positive_and_bounded():
    control, _ = service()

    with pytest.raises(ValueError, match="between"):
        control.set_cpu_limit("api", 0)
    with pytest.raises(ValueError, match="between"):
        control.set_cpu_limit("api", 1_000_000_000_001)


def test_snapshot_is_bound_to_the_exact_allowlisted_container():
    control, _ = service()
    snapshot = control.snapshot("api")
    foreign_snapshot = ContainerSnapshot(
        service=snapshot.service,
        container_id="other-container",
        status=snapshot.status,
        cpu=CpuSnapshot(0, 100000, -1, 1024),
    )

    with pytest.raises(SafetyError, match="does not belong"):
        control.restore("api", foreign_snapshot)

    assert ContainerSnapshot.from_dict(snapshot.to_dict()) == snapshot


def test_cpu_stats_parsing_calculates_usage_and_handles_empty_samples():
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

    assert parse_cpu_stats(stats)["cpu_percent"] == pytest.approx(400.0)
    assert parse_cpu_stats({}) == {
        "cpu_percent": None,
        "total_cpu_usage": None,
        "system_cpu_usage": None,
        "online_cpus": None,
    }


def test_cpu_stats_are_read_only_and_health_wait_is_bounded():
    control, client = service()
    client.container.stats_value = {"cpu_stats": {"online_cpus": 1}}

    assert control.cpu_stats("api")["online_cpus"] == 1
    assert control.wait_for_health("api", 0.1)
    assert client.container.updates == []

    with pytest.raises(ValueError, match="at most 60"):
        control.wait_for_health("api", 61)


def test_restore_reports_unhealthy_originally_running_container():
    control, client = service()
    snapshot = control.snapshot("api")
    client.container.attrs["State"]["Health"] = {"Status": "unhealthy"}

    errors = control.restore("api", snapshot)

    assert any("did not become healthy" in error for error in errors)


def test_docker_fault_adapters_restore_state_after_lease_close():
    control, client = service()
    original = control.snapshot("api")
    controller = FaultController("run-123")

    pause_lease = controller.apply(DockerPauseFault(control, "api"), 1)
    assert client.container.attrs["State"]["Status"] == "paused"
    pause_lease.close()
    assert control.snapshot("api") == original

    cpu_lease = controller.apply(DockerCpuLimitFault(control, "api", 100_000_000), 1)
    assert control.snapshot("api").cpu.cpu_quota == 10_000
    cpu_lease.close()
    assert control.snapshot("api") == original


def test_docker_fault_application_failure_still_restores_snapshot():
    class PauseThenFailContainer(MockContainer):
        def pause(self):
            super().pause()
            raise RuntimeError("pause acknowledgement failed")

    control, client = service(PauseThenFailContainer())
    original = control.snapshot("api")

    with pytest.raises(RuntimeError, match="acknowledgement failed"):
        FaultController("run-123").apply(DockerPauseFault(control, "api"), 1)

    assert control.snapshot("api") == original
    assert client.container.attrs["State"]["Status"] == "running"
