"""Bounded fault application, automatic removal, and Docker fault adapters."""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable
from typing import Protocol, Self

from orbit.docker_control import ContainerSnapshot, DockerControlService

MAX_FAULT_DURATION_SECONDS = 300.0
logger = logging.getLogger(__name__)


class ReversibleFault(Protocol):
    name: str
    run_id: str | None

    def apply(self) -> None: ...

    def remove(self) -> None: ...


class FaultCleanupError(RuntimeError):
    """A fault could not be removed; the caller can retry recovery."""


class FaultApplicationError(RuntimeError):
    """Fault application failed and its rollback also failed."""


class FaultLease:
    """A single fault activation with a mandatory maximum lifetime."""

    def __init__(
        self,
        fault: ReversibleFault,
        run_id: str,
        duration_seconds: float,
        on_closed: Callable[[FaultLease], None],
    ) -> None:
        self.fault = fault
        self.run_id = run_id
        self.duration_seconds = duration_seconds
        self._on_closed = on_closed
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._closed = False

    @property
    def name(self) -> str:
        return self.fault.name

    def start_timer(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._timer = threading.Timer(self.duration_seconds, self._expire)
            self._timer.daemon = True
            self._timer.start()

    def _expire(self) -> None:
        try:
            self.close()
        except Exception:
            logger.exception(
                "Automatic cleanup failed for fault %s in run %s; recovery can be retried.",
                self.name,
                self.run_id,
            )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            try:
                self.fault.remove()
            except Exception as exc:
                raise FaultCleanupError(
                    f"Could not remove fault {self.name!r} for run {self.run_id!r}: {exc}"
                ) from exc
            self._closed = True
        self._on_closed(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        self.close()
        return False


class FaultController:
    """Serialize and bound fault operations for one experiment run."""

    def __init__(
        self,
        run_id: str,
        max_duration_seconds: float = MAX_FAULT_DURATION_SECONDS,
    ) -> None:
        if not run_id or run_id.strip() != run_id:
            raise ValueError("An exact, non-empty experiment run ID is required.")
        if (
            isinstance(max_duration_seconds, bool)
            or not math.isfinite(max_duration_seconds)
            or not 0 < max_duration_seconds <= MAX_FAULT_DURATION_SECONDS
        ):
            raise ValueError(
                f"max_duration_seconds must be greater than zero and at most "
                f"{MAX_FAULT_DURATION_SECONDS}."
            )
        self.run_id = run_id
        self.max_duration_seconds = max_duration_seconds
        self._lock = threading.RLock()
        self._active: FaultLease | None = None

    @property
    def active_fault(self) -> str | None:
        with self._lock:
            return None if self._active is None else self._active.name

    def apply(self, fault: ReversibleFault, duration_seconds: float) -> FaultLease:
        fault_run_id = getattr(fault, "run_id", None)
        if fault_run_id is not None and fault_run_id != self.run_id:
            raise ValueError("Fault run ID must match its FaultController run ID.")
        if (
            isinstance(duration_seconds, bool)
            or not math.isfinite(duration_seconds)
            or not 0 < duration_seconds <= self.max_duration_seconds
        ):
            raise ValueError(
                f"Fault duration must be greater than zero and at most "
                f"{self.max_duration_seconds} seconds."
            )
        lease = FaultLease(fault, self.run_id, duration_seconds, self._release)
        with self._lock:
            if self._active is not None:
                raise RuntimeError("Only one fault may be active for an ORBIT run.")
            self._active = lease
            try:
                fault.apply()
                lease.start_timer()
            except BaseException as apply_error:
                try:
                    lease.close()
                except FaultCleanupError as cleanup_error:
                    raise FaultApplicationError(
                        f"Applying fault {fault.name!r} failed ({apply_error}); "
                        f"rollback also failed ({cleanup_error}). Call recover() to retry cleanup."
                    ) from apply_error
                raise
        return lease

    def recover(self) -> None:
        with self._lock:
            active = self._active
        if active is not None:
            active.close()

    def _release(self, lease: FaultLease) -> None:
        with self._lock:
            if self._active is lease:
                self._active = None


class DockerPauseFault:
    name = "docker_pause"
    run_id = None

    def __init__(self, docker_control: DockerControlService, service: str) -> None:
        self._docker = docker_control
        self._service = service
        self._snapshot: ContainerSnapshot | None = None

    def apply(self) -> None:
        self._snapshot = self._docker.snapshot(self._service)
        self._docker.pause(self._service)

    def remove(self) -> None:
        if self._snapshot is not None:
            errors = self._docker.restore(self._service, self._snapshot)
            if errors:
                raise FaultCleanupError("; ".join(errors))


class DockerCpuLimitFault:
    name = "docker_cpu_limit"
    run_id = None

    def __init__(
        self,
        docker_control: DockerControlService,
        service: str,
        nano_cpus: int,
    ) -> None:
        self._docker = docker_control
        self._service = service
        self._nano_cpus = nano_cpus
        self._snapshot: ContainerSnapshot | None = None

    def apply(self) -> None:
        self._snapshot = self._docker.snapshot(self._service)
        self._docker.set_cpu_limit(self._service, self._nano_cpus)

    def remove(self) -> None:
        if self._snapshot is not None:
            errors = self._docker.restore(self._service, self._snapshot)
            if errors:
                raise FaultCleanupError("; ".join(errors))
