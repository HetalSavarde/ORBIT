import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from orbit.docker_control import SafetyError
from orbit.fault_control import (
    FaultApplicationError,
    FaultCleanupError,
    FaultController,
)
from orbit.toxiproxy import ToxiproxyClient, ToxiproxyLatencyFault


class RecordingFault:
    name = "recording"

    def __init__(self, fail_apply=False, fail_remove=False):
        self.fail_apply = fail_apply
        self.fail_remove = fail_remove
        self.applied = 0
        self.removed = 0

    def apply(self):
        self.applied += 1
        if self.fail_apply:
            raise RuntimeError("application failed")

    def remove(self):
        self.removed += 1
        if self.fail_remove:
            raise RuntimeError("removal failed")


class FakeHttpxClient:
    def __init__(self):
        self.calls = []
        self.toxics = []

    def get(self, url):
        self.calls.append(("GET", url, None))
        return httpx.Response(200, json=self.toxics, request=httpx.Request("GET", url))

    def post(self, url, json):
        self.calls.append(("POST", url, json))
        self.toxics.append(json)
        return httpx.Response(200, json=json, request=httpx.Request("POST", url))

    def delete(self, url):
        self.calls.append(("DELETE", url, None))
        self.toxics = []
        return httpx.Response(204, request=httpx.Request("DELETE", url))

    def close(self):
        return None


def test_fault_lease_removes_exactly_once_and_recovery_is_idempotent():
    controller = FaultController("run-123")
    fault = RecordingFault()
    lease = controller.apply(fault, 1)

    lease.close()
    lease.close()
    controller.recover()

    assert fault.applied == 1
    assert fault.removed == 1
    assert controller.active_fault is None


def test_fault_is_removed_after_its_mandatory_duration():
    controller = FaultController("run-123")
    removed = threading.Event()

    class TimedFault(RecordingFault):
        def remove(self):
            super().remove()
            removed.set()

    fault = TimedFault()
    controller.apply(fault, 0.02)

    assert removed.wait(1)
    assert controller.active_fault is None


def test_failed_application_attempts_rollback():
    controller = FaultController("run-123")
    fault = RecordingFault(fail_apply=True)

    with pytest.raises(RuntimeError, match="application failed"):
        controller.apply(fault, 1)

    assert fault.applied == 1
    assert fault.removed == 1
    assert controller.active_fault is None


def test_recovery_waits_for_in_progress_fault_application():
    controller = FaultController("run-123")
    apply_started = threading.Event()
    finish_apply = threading.Event()
    recovery_started = threading.Event()
    removed = threading.Event()

    class BlockingFault(RecordingFault):
        def apply(self):
            apply_started.set()
            if not finish_apply.wait(1):
                raise TimeoutError("test timed out waiting to finish apply")

        def remove(self):
            super().remove()
            removed.set()

    fault = BlockingFault()

    def recover():
        recovery_started.set()
        controller.recover()

    with ThreadPoolExecutor(max_workers=2) as executor:
        apply_future = executor.submit(controller.apply, fault, 2)
        assert apply_started.wait(1)
        recovery_future = executor.submit(recover)
        assert recovery_started.wait(1)
        time.sleep(0.02)
        assert not removed.is_set()

        finish_apply.set()
        apply_future.result(timeout=1)
        recovery_future.result(timeout=1)

    assert removed.is_set()
    assert controller.active_fault is None


def test_failed_application_with_failed_rollback_remains_recoverable():
    controller = FaultController("run-123")
    fault = RecordingFault(fail_apply=True, fail_remove=True)

    with pytest.raises(FaultApplicationError, match="recover"):
        controller.apply(fault, 1)
    assert controller.active_fault == "recording"

    fault.fail_remove = False
    controller.recover()
    controller.recover()
    assert fault.removed == 2
    assert controller.active_fault is None


def test_cleanup_failure_can_be_retried():
    controller = FaultController("run-123")
    fault = RecordingFault(fail_remove=True)
    lease = controller.apply(fault, 1)

    with pytest.raises(FaultCleanupError):
        lease.close()
    assert controller.active_fault == "recording"

    fault.fail_remove = False
    controller.recover()
    assert controller.active_fault is None


def test_controller_rejects_overlapping_or_unbounded_faults():
    controller = FaultController("run-123", max_duration_seconds=2)
    first = controller.apply(RecordingFault(), 1)

    with pytest.raises(RuntimeError, match="one fault"):
        controller.apply(RecordingFault(), 1)
    with pytest.raises(ValueError, match="at most"):
        controller.apply(RecordingFault(), 3)

    first.close()

    for duration in (float("nan"), math.inf, True):
        with pytest.raises(ValueError):
            controller.apply(RecordingFault(), duration)


def test_toxiproxy_fault_run_id_must_match_controller():
    toxiproxy = ToxiproxyClient("http://localhost:8474", {"postgres"}, client=FakeHttpxClient())
    fault = ToxiproxyLatencyFault(toxiproxy, "postgres", "other-run", 500)

    with pytest.raises(ValueError, match="must match"):
        FaultController("run-123").apply(fault, 1)


def test_toxiproxy_latency_fault_is_allowlist_and_local_only():
    http = FakeHttpxClient()
    toxiproxy = ToxiproxyClient("http://127.0.0.1:8474", {"postgres"}, client=http)
    fault = ToxiproxyLatencyFault(toxiproxy, "postgres", "run-123", 500)
    controller = FaultController("run-123")
    lease = controller.apply(fault, 1)

    assert http.calls[1][0] == "POST"
    assert http.calls[1][2]["attributes"] == {"latency": 500, "jitter": 0}
    lease.close()
    assert http.calls[-1][0] == "DELETE"

    with pytest.raises(SafetyError, match="not in the ORBIT allowlist"):
        ToxiproxyLatencyFault(toxiproxy, "redis", "run-123", 500)
    with pytest.raises(SafetyError, match="local HTTP"):
        ToxiproxyClient("http://toxiproxy.example:8474", {"postgres"}, client=http)
    with pytest.raises(ValueError, match="latency_ms"):
        ToxiproxyLatencyFault(toxiproxy, "postgres", "run-123", 0)


def test_toxiproxy_does_not_replace_or_remove_an_existing_toxic():
    http = FakeHttpxClient()
    toxic = {
        "name": "orbit-run-123-latency",
        "type": "latency",
        "stream": "downstream",
        "toxicity": 1.0,
        "attributes": {"latency": 500, "jitter": 0},
    }
    http.toxics.append(toxic)
    toxiproxy = ToxiproxyClient("http://localhost:8474", {"postgres"}, client=http)
    fault = ToxiproxyLatencyFault(toxiproxy, "postgres", "run-123", 500)

    with pytest.raises(SafetyError, match="already exists"):
        FaultController("run-123").apply(fault, 1)

    assert [call[0] for call in http.calls] == ["GET"]
    assert http.toxics == [toxic]


def test_toxiproxy_partial_application_is_removed():
    class PostThenFailHttpClient(FakeHttpxClient):
        def post(self, url, json):
            super().post(url, json)
            raise RuntimeError("response was lost after toxic creation")

    http = PostThenFailHttpClient()
    toxiproxy = ToxiproxyClient("http://localhost:8474", {"postgres"}, client=http)
    fault = ToxiproxyLatencyFault(toxiproxy, "postgres", "run-123", 500)

    with pytest.raises(RuntimeError, match="response was lost"):
        FaultController("run-123").apply(fault, 1)

    assert [call[0] for call in http.calls] == ["GET", "POST", "DELETE"]
    assert http.toxics == []
