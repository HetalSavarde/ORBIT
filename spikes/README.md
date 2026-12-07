# Validation spikes (SRS section 12)
Run on Windows, macOS and Linux before feature work. Each spike is a tiny script plus a RESULTS.md table.

| Spike | Pass condition |
|---|---|
| A. Stack boots | `docker compose up`; an order request returns 200 |
| B. Toxiproxy | Latency toxic slows API DB calls, returns to normal when removed |
| C. Host-side Docker control | Host Python pauses/unpauses API, updates CPU limit, streams stats |
| D. netem sidecar | Sidecar sharing target network namespace adds latency, then removes it |

## Spike C: host-side Docker control

Prerequisites:

- Docker with a disposable Linux container already running.
- Python 3.11+ with `docker` and `httpx`.
- A local Docker endpoint. Remote TCP/SSH hosts are refused.

Install and run from the repository root:

```powershell
python -m pip install -e .
python -m pip install -r spikes/docker-control/requirements.txt
python spikes/docker-control/test_container_control.py --container <explicit-container-name>
```

Optional HTTP health verification:

```powershell
python spikes/docker-control/test_container_control.py --container <name> --health-url http://127.0.0.1:<port>/health
```

The script pauses and unpauses the designated container, applies a temporary
100,000,000 NanoCPU limit, reads Docker stats, restores the captured CPU fields,
and verifies final running/unpaused state. Override the limit with
`--cpu-limit-nanos`, and bound observation with `--duration` (maximum 300 seconds).

Ordinary pytest runs do not contact Docker. Real Docker integration is manual and
requires an explicit disposable container.

## Spike D: netem sidecar

Prerequisites:

- Docker Compose.
- Linux containers, or Docker Desktop with WSL2 on Windows.

Run from the repository root:

```powershell
docker compose -f spikes/netem-sidecar/docker-compose.yml up --abort-on-container-exit --exit-code-from sidecar
docker compose -f spikes/netem-sidecar/docker-compose.yml down
```

The sidecar adds and explicitly removes 100 ms netem delay. It requests only
`NET_ADMIN` capability and uses an isolated Compose network.

Results remain `NOT TESTED` until a real Docker run supplies evidence:

- [Spike C results](docker-control/RESULTS.md)
- [Spike D results](netem-sidecar/RESULTS.md)
