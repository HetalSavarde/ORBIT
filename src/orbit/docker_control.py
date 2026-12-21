"""Allowlist-bound Docker controls and container state snapshots."""

from __future__ import annotations

import math
import os
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

import docker

MAX_NANO_CPUS = 1_000_000_000_000
CPU_PERIOD_US = 100_000
MIN_QUOTA_US = 1_000  # Docker's minimum CFS quota


class SafetyError(RuntimeError):
    """A Docker operation was refused because its safety boundary was not met."""


@dataclass(frozen=True)
class ContainerIdentity:
    service: str
    requested: str
    container_id: str
    name: str


@dataclass(frozen=True)
class CpuSnapshot:
    nano_cpus: int | None
    cpu_period: int | None
    cpu_quota: int | None
    cpu_shares: int | None

    @classmethod
    def from_container(cls, container: Any) -> CpuSnapshot:
        container.reload()
        host_config = container.attrs.get("HostConfig") or {}
        return cls(
            nano_cpus=cls._optional_int(host_config.get("NanoCpus")),
            cpu_period=cls._optional_int(host_config.get("CpuPeriod")),
            cpu_quota=cls._optional_int(host_config.get("CpuQuota")),
            cpu_shares=cls._optional_int(host_config.get("CpuShares")),
        )

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        return None if value is None else int(value)

    @property
    def unlimited(self) -> bool:
        """Docker reports "no CPU limit" as a quota of 0 (or -1)."""
        return not self.cpu_quota or self.cpu_quota < 0

    def update_kwargs(self) -> dict[str, int]:
        """Arguments for container.update() that put this CPU limit back.

        docker-py's update() has no nano_cpus argument. In update(), a quota of 0
        means "leave unchanged", so "unlimited" must be sent as -1.
        """
        if self.unlimited:
            return {"cpu_quota": -1}
        values = {"cpu_quota": int(self.cpu_quota or 0), "cpu_period": self.cpu_period}
        return {key: value for key, value in values.items() if value}

    def same_limit_as(self, other: CpuSnapshot) -> bool:
        """Compare the effective CPU limit; the period is irrelevant when unlimited."""
        if self.unlimited or other.unlimited:
            return self.unlimited == other.unlimited
        return self.cpu_quota == other.cpu_quota and (self.cpu_period or CPU_PERIOD_US) == (
            other.cpu_period or CPU_PERIOD_US
        )

    @classmethod
    def from_dict(cls, values: Mapping[str, Any]) -> CpuSnapshot:
        fields = ("nano_cpus", "cpu_period", "cpu_quota", "cpu_shares")
        parsed: dict[str, int | None] = {}
        for field in fields:
            value = values.get(field)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise ValueError(f"{field} must be an integer or null.")
            parsed[field] = value
        return cls(**parsed)


@dataclass(frozen=True)
class ContainerSnapshot:
    service: str
    container_id: str
    status: str
    cpu: CpuSnapshot

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, values: Mapping[str, Any]) -> ContainerSnapshot:
        service = values.get("service")
        container_id = values.get("container_id")
        status = values.get("status")
        cpu = values.get("cpu")
        if not all(isinstance(value, str) and value for value in (service, container_id, status)):
            raise ValueError(
                "Snapshot service, container_id, and status must be non-empty strings."
            )
        if not isinstance(cpu, Mapping):
            raise TypeError("Snapshot CPU settings must be a mapping.")
        return cls(
            service=service,
            container_id=container_id,
            status=status,
            cpu=CpuSnapshot.from_dict(cpu),
        )


def parse_cpu_stats(stats: dict[str, Any]) -> dict[str, float | int | None]:
    cpu_stats = stats.get("cpu_stats") or {}
    precpu_stats = stats.get("precpu_stats") or {}
    cpu_usage = cpu_stats.get("cpu_usage") or {}
    precpu_usage = precpu_stats.get("cpu_usage") or {}

    total_usage = cpu_usage.get("total_usage")
    previous_usage = precpu_usage.get("total_usage")
    system_usage = cpu_stats.get("system_cpu_usage")
    previous_system_usage = precpu_stats.get("system_cpu_usage")
    online_cpus = cpu_stats.get("online_cpus")
    if not online_cpus:
        per_cpu = cpu_usage.get("percpu_usage")
        online_cpus = len(per_cpu) if isinstance(per_cpu, list) else None

    cpu_percent: float | None = None
    if (
        isinstance(total_usage, int)
        and isinstance(previous_usage, int)
        and isinstance(system_usage, int)
        and isinstance(previous_system_usage, int)
        and isinstance(online_cpus, int)
        and online_cpus > 0
    ):
        delta_cpu = total_usage - previous_usage
        delta_system = system_usage - previous_system_usage
        if delta_cpu >= 0 and delta_system > 0:
            cpu_percent = (delta_cpu / delta_system) * online_cpus * 100.0

    return {
        "cpu_percent": cpu_percent,
        "total_cpu_usage": total_usage,
        "system_cpu_usage": system_usage,
        "online_cpus": online_cpus,
    }


def verify_local_docker(client: docker.DockerClient) -> None:
    """Refuse remote Docker endpoints and verify that the local daemon is reachable."""
    base_url = str(client.api.base_url).strip().lower()
    configured_host = os.environ.get("DOCKER_HOST", "").strip().lower()

    remote_markers = ("tcp://", "ssh://", "http://", "https://")
    if base_url.startswith(remote_markers):
        raise SafetyError(
            "Refusing remote Docker host. Set DOCKER_HOST to a local Unix socket "
            "or Docker Desktop named pipe."
        )
    if configured_host and not configured_host.startswith(
        ("unix://", "npipe://", "http+docker://localnpipe")
    ):
        if configured_host.startswith(remote_markers):
            raise SafetyError(
                "Refusing remote Docker host. Set DOCKER_HOST to a local Unix socket "
                "or Docker Desktop named pipe."
            )
        raise SafetyError(f"Cannot verify local Docker endpoint: {configured_host}")
    if not (
        base_url.startswith(("unix://", "npipe://", "http+docker://localnpipe"))
        or "docker.sock" in base_url
    ):
        raise SafetyError(f"Cannot verify local Docker endpoint: {base_url}")

    try:
        client.ping()
    except (docker.errors.DockerException, OSError) as exc:
        raise SafetyError(f"Docker daemon is unavailable: {exc}") from exc


class DockerControlService:
    """Control only containers explicitly mapped from ORBIT service names."""

    def __init__(
        self,
        client: docker.DockerClient,
        target_allowlist: Mapping[str, str],
        *,
        close_client: bool = False,
    ) -> None:
        if not target_allowlist:
            raise SafetyError("An explicit non-empty target container allowlist is required.")
        verify_local_docker(client)
        self._client = client
        self._close_client = close_client
        self._identities: dict[str, ContainerIdentity] = {}
        for service, requested in target_allowlist.items():
            if not service or service.strip() != service:
                raise SafetyError("Allowlist service names must be non-empty and exact.")
            if not requested or requested.strip() != requested:
                raise SafetyError(
                    f"Allowlist entry for {service!r} must be an exact container name or ID."
                )
            self._identities[service] = self._resolve_identity(service, requested)

    @classmethod
    def from_env(cls, target_allowlist: Mapping[str, str]) -> DockerControlService:
        client = docker.from_env()
        try:
            return cls(client, target_allowlist, close_client=True)
        except Exception:
            client.close()
            raise

    @property
    def allowlisted_services(self) -> tuple[str, ...]:
        return tuple(self._identities)

    def close(self) -> None:
        if self._close_client:
            self._client.close()

    def _resolve_identity(self, service: str, requested: str) -> ContainerIdentity:
        try:
            container = self._client.containers.get(requested)
            container.reload()
        except docker.errors.NotFound as exc:
            raise SafetyError(f"Allowlisted container was not found for {service!r}.") from exc
        except docker.errors.DockerException as exc:
            raise SafetyError(
                f"Could not inspect allowlisted container {service!r}: {exc}"
            ) from exc

        container_id = str(container.id)
        name = str(container.attrs.get("Name", getattr(container, "name", ""))).lstrip("/")
        if requested != container_id and requested.lstrip("/") != name:
            raise SafetyError(
                f"Allowlist entry for {service!r} must be an exact container name or full ID."
            )
        return ContainerIdentity(service, requested, container_id, name)

    def _container(self, service: str) -> Any:
        identity = self._identities.get(service)
        if identity is None:
            raise SafetyError(f"Service is not in the ORBIT target allowlist: {service!r}")
        try:
            container = self._client.containers.get(identity.container_id)
            container.reload()
        except docker.errors.NotFound as exc:
            raise SafetyError(f"Allowlisted container no longer exists: {service!r}") from exc
        except docker.errors.DockerException as exc:
            raise SafetyError(
                f"Could not inspect allowlisted container {service!r}: {exc}"
            ) from exc
        if str(container.id) != identity.container_id:
            raise SafetyError(f"Container identity changed for allowlisted service {service!r}.")
        return container

    @staticmethod
    def _status(container: Any) -> str:
        state = container.attrs.get("State") or {}
        return str(state.get("Status", getattr(container, "status", ""))).lower()

    def snapshot(self, service: str) -> ContainerSnapshot:
        container = self._container(service)
        identity = self._identities[service]
        return ContainerSnapshot(
            service=service,
            container_id=identity.container_id,
            status=self._status(container),
            cpu=CpuSnapshot.from_container(container),
        )

    def pause(self, service: str) -> None:
        container = self._container(service)
        status = self._status(container)
        if status == "paused":
            return
        if status != "running":
            raise SafetyError(
                f"Cannot pause {service!r} while its status is {status or 'unknown'}."
            )
        container.pause()
        container.reload()
        if self._status(container) != "paused":
            raise RuntimeError(f"Docker did not report allowlisted service {service!r} as paused.")

    def unpause(self, service: str) -> None:
        container = self._container(service)
        status = self._status(container)
        if status == "running":
            return
        if status != "paused":
            raise SafetyError(
                f"Cannot unpause {service!r} while its status is {status or 'unknown'}."
            )
        container.unpause()
        container.reload()
        if self._status(container) != "running":
            raise RuntimeError(f"Docker did not report allowlisted service {service!r} as running.")

    def set_cpu_limit(self, service: str, nano_cpus: int) -> None:
        if isinstance(nano_cpus, bool) or not 1 <= nano_cpus <= MAX_NANO_CPUS:
            raise ValueError(f"nano_cpus must be between 1 and {MAX_NANO_CPUS}.")
        container = self._container(service)
        status = self._status(container)
        if status not in {"running", "paused"}:
            raise SafetyError(
                f"Cannot change CPU limits while {service!r} is {status or 'unknown'}."
            )
        original = CpuSnapshot.from_container(container)
        if original.nano_cpus:
            # Containers created with --cpus use NanoCpus, which docker-py cannot
            # update or restore, so refuse rather than risk leaving a limit behind.
            raise SafetyError(
                f"{service!r} was created with --cpus (NanoCpus); ORBIT cannot restore that."
            )
        quota = max(MIN_QUOTA_US, nano_cpus * CPU_PERIOD_US // 1_000_000_000)
        container.update(cpu_period=CPU_PERIOD_US, cpu_quota=quota)
        applied = CpuSnapshot.from_container(container)
        if applied.cpu_quota != quota:
            raise RuntimeError(
                f"CPU limit verification failed for {service!r}: expected quota {quota}, "
                f"got {applied.cpu_quota}."
            )

    def cpu_stats(self, service: str) -> dict[str, float | int | None]:
        container = self._container(service)
        return parse_cpu_stats(container.stats(stream=False))

    def wait_for_health(self, service: str, timeout_seconds: float = 15.0) -> bool:
        if (
            isinstance(timeout_seconds, bool)
            or not math.isfinite(timeout_seconds)
            or not 0 < timeout_seconds <= 60
        ):
            raise ValueError("timeout_seconds must be greater than zero and at most 60.")
        deadline = time.monotonic() + timeout_seconds
        while True:
            container = self._container(service)
            state = container.attrs.get("State") or {}
            status = self._status(container)
            health = (state.get("Health") or {}).get("Status")
            if status != "running":
                return False
            if health in (None, "healthy"):
                return True
            if health == "unhealthy" or time.monotonic() >= deadline:
                return False
            time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))

    def restore(self, service: str, snapshot: ContainerSnapshot) -> list[str]:
        identity = self._identities.get(service)
        if identity is None:
            raise SafetyError(f"Service is not in the ORBIT target allowlist: {service!r}")
        if snapshot.service != service or snapshot.container_id != identity.container_id:
            raise SafetyError("Snapshot does not belong to this allowlisted container.")

        errors: list[str] = []
        try:
            container = self._container(service)
            current_status = self._status(container)
            if snapshot.status == "running" and current_status == "paused":
                self.unpause(service)
            elif snapshot.status == "paused" and current_status == "running":
                self.pause(service)
            elif current_status != snapshot.status:
                errors.append(
                    f"cannot restore original status {snapshot.status!r} from {current_status!r}"
                )
        except (docker.errors.DockerException, OSError, RuntimeError, SafetyError) as exc:
            errors.append(f"failed to restore container state: {exc}")

        try:
            container = self._container(service)
            update_kwargs = snapshot.cpu.update_kwargs()
            if update_kwargs:
                container.update(**update_kwargs)
            restored_cpu = CpuSnapshot.from_container(container)
            if not restored_cpu.same_limit_as(snapshot.cpu):
                errors.append(
                    "CPU configuration did not match snapshot after restoration "
                    f"(expected={snapshot.cpu}, restored={restored_cpu})"
                )
        except (docker.errors.DockerException, OSError, RuntimeError, SafetyError) as exc:
            errors.append(f"failed to restore CPU configuration: {exc}")

        if snapshot.status == "running":
            try:
                if not self.wait_for_health(service):
                    errors.append("allowlisted container did not become healthy after restoration")
            except (docker.errors.DockerException, OSError, RuntimeError, SafetyError) as exc:
                errors.append(f"failed to verify container health after restoration: {exc}")

        return errors
