# Spike D - Netem Sidecar

This disposable Compose spike proves that a separate sidecar can add and remove
network latency by modifying `tc`/`netem` in a target container's network namespace.

## Run

From this directory:

```powershell
docker compose up --abort-on-container-exit --exit-code-from sidecar
```

Then remove the disposable project resources:

```powershell
docker compose down
```

The project uses an isolated Compose network. It does not change the user's
network configuration or contact external networks. The sidecar has only
`NET_ADMIN`, not privileged mode.

## What it does

1. Starts the target and waits for its health check.
2. Measures same-network HTTP latency before fault.
3. Adds a 100 ms delay on the shared network interface.
4. Measures latency during the fault.
5. Explicitly deletes the root `tc` qdisc.
6. Measures latency again and verifies no target qdisc remains.
7. Traps termination and performs cleanup if interrupted.

## Limitations

- This experiment has not yet claimed cross-platform pass/fail status.
- Docker Desktop on Windows/macOS executes Linux `tc` inside the Linux VM.
- Cleanup cannot be guaranteed after Docker daemon or host failure.
