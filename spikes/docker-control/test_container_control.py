"""Small, bounded host-side Docker control validation for ORBIT (Spike C).

This script deliberately requires an explicit container name or ID and refuses
remote Docker endpoints. It is a validation prototype, not a fault runner.

CPU limits are applied with cpu_period/cpu_quota because docker-py's
container.update() has no nano_cpus argument.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from typing import Any

import docker
import httpx

MAX_EXPERIMENT_SECONDS = 300
CPU_PERIOD_US = 100_000
MIN_QUOTA_US = 1_000  # Docker's minimum CFS quota
MIN_CPU_LIMIT_NANOS = MIN_QUOTA_US * 1_000_000_000 // CPU_PERIOD_US  # 10_000_000 = 1% of a CPU


class SafetyError(RuntimeError):
    """The experiment was refused because a safety requirement could not be verified."""


@dataclass(frozen=True)
class CpuSnapshot:
    nano_cpus: int | None = 0
    cpu_period: int | None = 0
    cpu_quota: int | None = 0
    cpu_shares: int | None = 0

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
        if value is None:
            return None
        return int(value)

    @property
    def unlimited(self) -> bool:
        """Docker reports "no CPU limit" as quota 0 (or -1)."""
        return not self.cpu_quota or self.cpu_quota < 0

    def update_kwargs(self) -> dict[str, int]:
        """Arguments for container.update() that put this CPU limit back.

        In update(), a quota of 0 means "leave unchanged", so unlimited must be -1.
        """
        if self.unlimited:
            return {"cpu_quota": -1}
        result = {"cpu_quota": int(self.cpu_quota or 0)}
        if self.cpu_period:
            result["cpu_period"] = self.cpu_period
        return result

    def same_limit_as(self, other: CpuSnapshot) -> bool:
        """Compare the effective CPU limit (period is irrelevant when unlimited)."""
        if self.unlimited or other.unlimited:
            return self.unlimited == other.unlimited
        return self.cpu_quota == other.cpu_quota and (self.cpu_period or CPU_PERIOD_US) == (
            other.cpu_period or CPU_PERIOD_US
        )


@dataclass(frozen=True)
class ContainerIdentity:
    requested: str
    actual_id: str
    name: str


def verify_local_docker(client: docker.DockerClient) -> None:
    """Refuse remote Docker hosts and verify that the daemon is reachable."""
    base_url = str(client.api.base_url).strip().lower()
    configured_host = os.environ.get("DOCKER_HOST", "").strip().lower()

    remote_markers = ("tcp://", "ssh://", "http://", "https://")
    if configured_host.startswith(remote_markers) or base_url.startswith(
        ("tcp://", "ssh://", "http://", "https://")
    ):
        raise SafetyError(
            "Refusing remote Docker host. Set DOCKER_HOST to a local Unix socket "
            "or Docker Desktop named pipe."
        )
    if not (
        "docker.sock" in base_url
        or "unix://" in base_url
        or "npipe://" in base_url
        or "http+docker://" in base_url
    ):
        raise SafetyError(f"Cannot verify local Docker endpoint: {base_url}")

    try:
        client.ping()
    except Exception as exc:
        raise SafetyError(f"Docker daemon is unavailable: {exc}") from exc


def get_explicit_container(
    client: docker.DockerClient, requested: str
) -> tuple[Any, ContainerIdentity]:
    if not requested or not requested.strip():
        raise SafetyError("A container name or ID is required; refusing implicit selection.")

    try:
        container = client.containers.get(requested.strip())
    except docker.errors.NotFound as exc:
        raise SafetyError(f"Designated container was not found: {requested}") from exc
    except docker.errors.DockerException as exc:
        raise SafetyError(f"Could not inspect designated container: {exc}") from exc

    container.reload()
    status = str(container.attrs.get("State", {}).get("Status", container.status)).lower()
    if status != "running":
        raise SafetyError(
            f"Designated container must be running; it is currently: {status or 'unknown'}"
        )

    identity = ContainerIdentity(
        requested=requested,
        actual_id=str(container.id),
        name=str(container.attrs.get("Name", "").lstrip("/")),
    )
    return container, identity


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
        percpu_usage = cpu_usage.get("percpu_usage")
        online_cpus = len(percpu_usage) if isinstance(percpu_usage, list) else None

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


def wait_for_health(container: Any, timeout_seconds: float) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        container.reload()
        state = container.attrs.get("State") or {}
        status = str(state.get("Status", "")).lower()
        health = (state.get("Health") or {}).get("Status")
        if status == "running" and health in (None, "healthy"):
            return True
        if status != "running":
            return False
        time.sleep(0.25)
    container.reload()
    state = container.attrs.get("State") or {}
    health = (state.get("Health") or {}).get("Status")
    return str(state.get("Status", "")).lower() == "running" and health in (
        None,
        "healthy",
    )


def wait_for_http(url: str, timeout_seconds: float) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with httpx.Client(timeout=1.0) as client:
                response = client.get(url)
            if response.status_code < 500:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    return False


def restore_container(
    container: Any,
    cpu_snapshot: CpuSnapshot | None,
    pause_experiment_applied: bool,
) -> list[str]:
    errors: list[str] = []

    if pause_experiment_applied:
        try:
            container.reload()
            status = str(container.attrs.get("State", {}).get("Status", container.status)).lower()
            if status == "paused":
                container.unpause()
        except (docker.errors.DockerException, OSError, RuntimeError) as exc:
            errors.append(f"failed to unpause container: {exc}")

    if cpu_snapshot is not None:
        try:
            container.update(**cpu_snapshot.update_kwargs())
            restored = CpuSnapshot.from_container(container)
            if not restored.same_limit_as(cpu_snapshot):
                errors.append(
                    "CPU configuration did not match snapshot after restoration "
                    f"(expected={cpu_snapshot}, restored={restored})"
                )
        except (docker.errors.DockerException, OSError, RuntimeError) as exc:
            errors.append(f"failed to restore CPU configuration: {exc}")

    return errors


def print_stats(stats: dict[str, Any]) -> None:
    parsed = parse_cpu_stats(stats)
    cpu_percent = parsed["cpu_percent"]
    cpu_text = "N/A" if cpu_percent is None else f"{cpu_percent:.2f}%"
    print(
        "CPU stats:"
        f" cpu={cpu_text}"
        f" online_cpus={parsed['online_cpus']}"
        f" total_usage={parsed['total_cpu_usage']}"
        f" system_usage={parsed['system_cpu_usage']}"
    )


def run_experiment(args: argparse.Namespace) -> int:
    client = docker.from_env()
    verify_local_docker(client)
    container, identity = get_explicit_container(client, args.container)

    cpu_snapshot = CpuSnapshot.from_container(container)
    if cpu_snapshot.nano_cpus:
        # Containers created with --cpus use NanoCpus, which docker-py cannot update
        # or restore. Refuse rather than risk leaving a changed limit behind.
        raise SafetyError(
            "Container was created with --cpus (NanoCpus); ORBIT cannot restore that safely."
        )
    pause_applied = False
    cpu_change_started = False
    cleanup_errors: list[str] = []
    result = 0

    print(
        f"Using designated container: {identity.name or identity.actual_id} ({identity.actual_id})"
    )
    print(f"Original CPU config: {cpu_snapshot}")

    try:
        if args.pause:
            container.pause()
            container.reload()
            status = str(container.attrs.get("State", {}).get("Status", container.status)).lower()
            if status != "paused":
                raise RuntimeError("Docker did not report the container as paused")
            pause_applied = True
            print("Pause: container reported paused")

            container.unpause()
            pause_applied = False
            if not wait_for_health(container, args.timeout):
                raise RuntimeError("Container did not become healthy after unpause")
            print("Unpause: container is running and healthy")

        if args.cpu_limit_nanos is not None:
            quota = args.cpu_limit_nanos * CPU_PERIOD_US // 1_000_000_000
            cpu_change_started = True
            container.update(cpu_period=CPU_PERIOD_US, cpu_quota=quota)
            updated = CpuSnapshot.from_container(container)
            if updated.cpu_quota != quota:
                raise RuntimeError(
                    f"CPU limit verification failed: expected quota {quota}, "
                    f"got {updated.cpu_quota}"
                )
            print(f"CPU limit applied and verified: quota {quota}/{CPU_PERIOD_US} us")

            stats = container.stats(stream=False)
            print_stats(stats)

            time.sleep(min(args.duration, MAX_EXPERIMENT_SECONDS))
    except (docker.errors.DockerException, RuntimeError, httpx.HTTPError) as exc:
        print(f"Experiment failed: {exc}", file=sys.stderr)
        result = 1
    except Exception as exc:  # noqa: BLE001 - this is the final unexpected-failure guard
        print(f"Unexpected experiment failure: {exc}", file=sys.stderr)
        result = 1
    finally:
        cleanup_errors = restore_container(
            container,
            cpu_snapshot if cpu_change_started else None,
            pause_applied or args.pause,
        )

        container.reload()
        state = container.attrs.get("State") or {}
        final_status = str(state.get("Status", "")).lower()
        if final_status != "running":
            cleanup_errors.append(
                f"container is not running after cleanup: {final_status or 'unknown'}"
            )
        if final_status == "paused":
            cleanup_errors.append("container remains paused after cleanup")

        if args.health_url and not wait_for_http(args.health_url, args.timeout):
            cleanup_errors.append(f"health URL failed after cleanup: {args.health_url}")

        if cleanup_errors:
            print("Cleanup failures:", file=sys.stderr)
            for error in cleanup_errors:
                print(f"  - {error}", file=sys.stderr)
            result = 1
        else:
            print("Cleanup verified: container running, unpaused, and original CPU config restored")

        client.close()

    print("SPIKE C RESULT:", "PASS" if result == 0 else "FAIL")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ORBIT Spike C Docker control validation")
    parser.add_argument("--container", required=True, help="Exact Docker container name or ID")
    parser.add_argument(
        "--pause",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Pause and unpause the designated container",
    )
    parser.add_argument(
        "--cpu-limit-nanos",
        type=int,
        default=100_000_000,
        help=(
            "Temporary CPU limit in NanoCPUs, applied as period/quota "
            f"(100000000 = 10%% CPU, minimum {MIN_CPU_LIMIT_NANOS})"
        ),
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=3.0,
        help=f"Bounded observation duration in seconds (maximum {MAX_EXPERIMENT_SECONDS})",
    )
    parser.add_argument("--timeout", type=float, default=15.0, help="Health check timeout")
    parser.add_argument("--health-url", help="Optional HTTP health URL to probe after unpause")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.duration < 0 or args.duration > MAX_EXPERIMENT_SECONDS:
        parser.error(f"--duration must be between 0 and {MAX_EXPERIMENT_SECONDS}")
    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if args.cpu_limit_nanos is not None and args.cpu_limit_nanos < MIN_CPU_LIMIT_NANOS:
        parser.error(f"--cpu-limit-nanos must be at least {MIN_CPU_LIMIT_NANOS}")
    return run_experiment(args)


if __name__ == "__main__":
    raise SystemExit(main())
