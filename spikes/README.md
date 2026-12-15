# Validation spikes (SRS section 12)

Run on Windows, macOS and Linux before feature work. Each spike is a tiny script or a short manual check, plus a row in `RESULTS.md` for every OS it is run on.

| Spike | Pass condition | How to run | Status |
|---|---|---|---|
| A. Stack boots | `docker compose up`; an order request returns 200 | See below | Done on Windows |
| B. Toxiproxy | Latency toxic slows API DB calls, returns to normal when removed | `python spikes/spike_b.py` | Done on Windows |
| C. Host-side Docker control | Host Python pauses/unpauses API, updates CPU limit, streams stats | Package service implemented; disposable-container validation blocked because local Docker daemon is unavailable | Open |
| D. netem sidecar | Sidecar sharing target network namespace adds latency, then removes it | Compose config passes; runtime untested because local Docker daemon is unavailable | Open |

## Spike A: stack boots
```bash
cd examples/sample-shop
docker compose up --build -d
docker compose ps                              # 4 services running, postgres healthy
curl -i http://localhost:8000/orders           # 200
curl -i -X POST http://localhost:8000/orders   # 200
curl http://localhost:8000/products            # "source":"db", then "cache" on the second call
docker compose logs toxiproxy                  # shows "Accepted client" from the API
docker compose down                            # add -v only for this throwaway dev stack
```
On Windows PowerShell use `curl.exe` instead of `curl`, or run the commands in WSL.

## Spike B: Toxiproxy latency
Run from the repo root with the stack up:
```bash
python spikes/spike_b.py
```
The script adds a 500 ms latency toxic, checks the extra latency is about 500 ms, removes the toxic and checks latency returns to baseline. It exits 0 on pass.

## Notes
- Toxiproxy rejects browser-like User-Agents ("User agent not allowed"). PowerShell's `Invoke-RestMethod` triggers this; add `-UserAgent "orbit"`, or use `curl.exe`, Python or WSL.
- The sample API uses `AUTOCOMMIT` so each query is one round trip. Without it, a latency toxic adds a multiple of its value to each request.
- Add a row to `RESULTS.md` every time a spike is run on a new OS or machine.
