# Spike results

Validation spikes from SRS section 12. Each spike is tracked per operating system. Add a row to the table whenever someone runs it on a new machine.

## Results

| Spike | Date | OS | Docker | Run by | Result | Numbers |
|---|---|---|---|---|---|---|
| A. Stack boots | 2026-12-10 | Windows, Docker Desktop (WSL2) | 28.5.1 | Hetal | PASS | /health, GET and POST /orders return 200; /products returns db then cache; Toxiproxy log shows the API connection |
| B. Toxiproxy | 2026-12-10 | Windows, Docker Desktop (WSL2) | 28.5.1 | Hetal | PASS | baseline 16.4 ms, with 500 ms toxic 520.0 ms (+503.6), recovered 13.4 ms |
| C. Host-side Docker control | <date> | Windows, Docker Desktop (WSL2) | 28.5.1 | Hetal | PASS | <paste: pause/unpause, CPU quota applied and restored, stats line> |
| D. netem sidecar | 2026-12-21 | Windows, Docker Desktop (WSL2) | 28.5.1 | Hetal | PASS | baseline 8.1 ms, with 100 ms netem 307.7 ms, recovered 4.5 ms |
| A | | macOS | | | | |
| B | | macOS | | | | |
| C | | macOS | | | | |
| D | | macOS | | | | |
| A | | Linux | | | | |
| B | | Linux | | | | |
| C | | Linux | | | | |
| D | | Linux | | | | |

## How to rerun

**A. Stack boots** (from `examples/sample-shop`)
```bash
docker compose up --build -d
docker compose ps                              # 4 services running, postgres healthy
curl -i http://localhost:8000/orders           # 200
curl -i -X POST http://localhost:8000/orders   # 200
curl http://localhost:8000/products            # "source":"db", then "cache"
docker compose logs toxiproxy                  # shows "Accepted client" from the API
```
On Windows PowerShell use `curl.exe`, or run in WSL.

**B. Toxiproxy** (repo root, sample stack up)
```bash
python spikes/spike_b.py
```

**C. Host-side Docker control** (uses a throwaway container, not the sample stack)
```bash
docker run -d --name orbit-spike-target -p 8081:80 nginx:alpine
python spikes/docker-control/test_container_control.py --container orbit-spike-target --health-url http://localhost:8081
docker inspect orbit-spike-target --format "{{.State.Status}} quota={{.HostConfig.CpuQuota}}"   # running, quota 0 or -1
docker rm -f orbit-spike-target
```

**D. netem sidecar**
```bash
cd spikes/netem-sidecar
python run_spike.py
docker compose down
```

Each script prints PASS or FAIL and exits non-zero on failure.

## Findings

- **Toxiproxy rejects browser-like User-Agents** ("User agent not allowed"). PowerShell's `Invoke-RestMethod` triggers this; use `curl.exe`, Python or WSL, or add `-UserAgent "orbit"`.
- **The sample API uses `AUTOCOMMIT`** so each query is one network round trip. Without it, a latency toxic adds a multiple of its value to each request.
- **docker-py's `container.update()` has no `nano_cpus` argument.** CPU limits use `cpu_period` and `cpu_quota`. `update(cpu_quota=0)` means "leave unchanged", so an unlimited quota is restored with `-1`. Containers created with `--cpus` cannot be restored this way, so the code refuses them.
- **Netem latency must be measured from outside the target's network namespace.** Measuring over loopback (127.0.0.1) is unaffected by netem on `eth0` and prints a false PASS.
- **Netem adds more than its configured delay to an HTTP request** (about 300 ms for 100 ms in our run), probably because every packet the target sends is delayed and a request sends several. Toxiproxy adds the configured amount almost exactly. This explanation is unverified. BYO docs should say that netem latency exceeds the configured value.
- On Windows and macOS the sidecar runs inside Docker Desktop's Linux VM.
- Memory limits (FR-9) have not yet been exercised in a spike.
