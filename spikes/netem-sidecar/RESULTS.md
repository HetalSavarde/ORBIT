# Spike D - Network Fault Using a Netem Sidecar

## Objective

Validate that a separate disposable sidecar sharing the target network namespace
can apply, observe, and explicitly remove temporary network latency.

## Environment

- Operating system: Not yet tested
- Docker version: Not yet tested
- Python version: Not applicable to host control
- Docker SDK version: Not applicable
- Relevant configuration: `orbit-netem-spike-network`, 100 ms netem delay

## Test Cases

| Test | Expected result | Actual result | Status |
|---|---|---|---|
| Apply network latency | Latency increases | Not yet tested | NOT TESTED |
| Remove network latency | Normal network behavior returns | Not yet tested | NOT TESTED |
| Recovery verification | Target remains running and healthy | Not yet tested | NOT TESTED |

## Observations

No Docker integration execution has been performed.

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

NOT TESTED. Acceptance is pending Docker Desktop/Linux execution.
