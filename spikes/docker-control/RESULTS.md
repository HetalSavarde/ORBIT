# Spike C - Host-side Docker Control

## Objective

Validate that host-side Python can explicitly control one disposable Docker container:
pause/unpause it, temporarily modify CPU limits, read Docker stats, and restore the
original CPU and runtime state.

## Environment

- Operating system: Windows (current workspace)
- Docker version: Not available; the Docker Desktop Linux-engine named pipe was unavailable
- Python version: Not recorded
- Docker SDK version: Not recorded
- Relevant configuration: No disposable container was available

## Test Cases

| Test | Expected result | Actual result | Status |
|---|---|---|---|
| Pause container | Container becomes paused | Not run; local Docker daemon unavailable | NOT TESTED |
| Unpause container | Container returns to running | Not run; local Docker daemon unavailable | NOT TESTED |
| Apply CPU limit | Temporary limit is applied | Not run; local Docker daemon unavailable | NOT TESTED |
| Read CPU stats | CPU information is readable | Not run; local Docker daemon unavailable | NOT TESTED |
| Restore CPU config | Original settings are restored exactly | Not run; local Docker daemon unavailable | NOT TESTED |
| Recovery verification | Target remains running and healthy | Not run; local Docker daemon unavailable | NOT TESTED |

## Observations

The reusable service implementation is in `src/orbit/docker_control.py`; its
allowlisting, local-host refusal, pause/unpause and snapshot restoration are
covered by mocked unit tests. No disposable-container integration execution
has been performed.

- `pytest -q tests\test_docker_control.py tests\test_fault_control.py`: 24 passed (mock clients)
- `docker version --format '{{.Server.Version}}'`: failed because the Docker Desktop
  Linux-engine named pipe `npipe:////./pipe/dockerDesktopLinuxEngine` was unavailable

## Limitations

- Docker Desktop containers run inside the Linux VM on Windows and macOS.
- A container must be explicitly named or identified.
- Remote Docker hosts are refused.
- A Docker health check or an explicitly supplied HTTP health URL is required for
  application-health verification.

## Safety Notes

- The script refuses remote Docker endpoints.
- Only `--container` is addressed; it never selects the first running container.
- CPU and pause state are captured and cleanup is attempted in `finally`.
- Cleanup can be invoked repeatedly, and restoration is bounded by CLI timeouts.
- The script cannot guarantee cleanup after Docker daemon or host failure.

## Conclusion

NOT TESTED. Acceptance is pending a local Docker daemon and an explicitly
designated disposable container.
