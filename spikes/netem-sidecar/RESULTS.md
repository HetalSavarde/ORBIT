# Spike D - Network Fault Using a Netem Sidecar

## Objective

Validate that a separate disposable sidecar sharing the target network namespace
can apply, observe, and explicitly remove temporary network latency.

## Environment

- Operating system: Windows (current workspace)
- Docker version: Not available; the Docker Desktop Linux-engine named pipe was unavailable
- Python version: Not applicable to host control
- Docker SDK version: Not applicable
- Relevant configuration: `orbit-netem-spike-network`, 100 ms netem delay

## Test Cases

| Test | Expected result | Actual result | Status |
|---|---|---|---|
| Apply network latency | Latency increases | Not run; local Docker daemon unavailable | NOT TESTED |
| Remove network latency | Normal network behavior returns | Not run; local Docker daemon unavailable | NOT TESTED |
| Recovery verification | Target remains running and healthy | Not run; local Docker daemon unavailable | NOT TESTED |

## Observations

`docker compose -f spikes\netem-sidecar\docker-compose.yml config` passed.
`bash -n spikes\netem-sidecar\sidecar\entrypoint.sh` could not run because WSL
could not start `/bin/bash`. No Docker integration execution has been performed.
The sidecar source and Compose configuration were inspected, but their network-
namespace and `tc` behaviour remain unvalidated.

## Limitations

- On Windows/macOS the sidecar runs in Docker Desktop's Linux VM.
- The target is reachable only from the isolated Compose network and loopback in
  the shared network namespace.
- Cleanup cannot be guaranteed after Docker daemon or host failure.

## Safety Notes

- The sidecar receives only `NET_ADMIN`.
- Privileged mode is not used.
- The project is disposable and isolated.
- Cleanup deletes only the netem root qdisc on the sidecar/target shared interface.
- An EXIT/INT/TERM trap attempts cleanup if the sidecar is interrupted.

## Conclusion

NOT TESTED. Acceptance is pending a working Docker Desktop/Linux engine.
