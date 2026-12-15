# Fault-control services

The reusable control module is in `src/orbit/`. It currently supports Docker
pause/unpause, temporary NanoCPUs limits, CPU stats, Docker health polling, and
Toxiproxy latency toxics. It is the low-level service boundary for a future
runner, not a runner or persistence implementation.

## Safety boundaries

- Construct `DockerControlService` with an explicit mapping of validated ORBIT
  service names to exact Docker container names or full IDs. It pins the
  resolved container IDs; operations for an undeclared service are refused.
- The service verifies the Docker endpoint is local and pings the daemon before
  resolving any targets. TCP, SSH, HTTP, and HTTPS Docker endpoints are refused.
- Configure `ToxiproxyClient` with a local HTTP management URL and explicit
  proxy names. It refuses non-loopback hosts and won't overwrite a pre-existing
  toxic.
- `FaultController` requires a run ID, permits one active fault per instance,
  and caps each fault duration at five minutes. A `FaultLease` removes the
  fault on expiry, explicit `close()`, context exit, or `recover()`.
- CPU limits are constrained to 1 through 1,000,000,000,000 NanoCPUs; Toxiproxy
  latency is constrained to 1 through 30,000 ms, with jitter no greater than
  the configured latency.
- Applying a fault that fails triggers removal immediately. Failed cleanup is
  reported and remains retryable through `recover()`. Cleanup is idempotent
  after successful removal.
- Docker snapshots bind the serialized service, container ID, runtime status,
  and CPU settings to the exact allowlisted container. CPU faults restore the
  captured settings; pause faults restore the original running/paused state.
  Restoring a container that was originally running also waits for its Docker
  health check (if present).

## Runner integration

The runner must validate the target description, create the allowlists, and
persist each `ContainerSnapshot.to_dict()` before applying a fault. It should
then record application/removal outcomes under the same run ID and call
`FaultController.recover()` on all terminal paths. The current repository does
not yet define runner event or persisted snapshot models; this module does not
silently invent either contract.

Example:

```python
from orbit.docker_control import DockerControlService
from orbit.fault_control import DockerCpuLimitFault, FaultController

docker_control = DockerControlService.from_env({"api": "orbit-api"})
controller = FaultController(run_id="experiment-123")
try:
    snapshot = docker_control.snapshot("api")
    # Persist snapshot before applying the fault.
    lease = controller.apply(DockerCpuLimitFault(docker_control, "api", 100_000_000), 10)
    try:
        run_observation()
    finally:
        lease.close()
finally:
    try:
        controller.recover()
    finally:
        docker_control.close()
```

Toxiproxy latency uses `ToxiproxyLatencyFault` with a `ToxiproxyClient` whose
proxy allowlist is configured from the validated target. Its toxic name is
derived from the run ID, and the same lease controls its maximum lifetime.

## Validation status and limitations

Unit tests use fake Docker and HTTP clients and do not touch a production or
developer Docker environment. They verify allowlisting, local-host rejection,
snapshot restoration, automatic expiry, failed-application rollback,
retryable cleanup, and Toxiproxy toxicity ownership.

Disposable-container Spike C and sidecar Spike D could not be run in the current
environment: the Docker Desktop Linux-engine named pipe was unavailable.
Thread-based expiry cannot run if the ORBIT process or host is terminated, or
if the Docker daemon is unavailable. The runner must persist snapshots and
perform startup recovery; this module alone cannot guarantee recovery after a
process or host failure.
