# Validation spikes (SRS section 12)
Run on Windows, macOS and Linux before feature work. Each spike is a tiny script plus a RESULTS.md table.

| Spike | Pass condition |
|---|---|
| A. Stack boots | `docker compose up`; an order request returns 200 |
| B. Toxiproxy | Latency toxic slows API DB calls, returns to normal when removed |
| C. Host-side Docker control | Host Python pauses/unpauses API, updates CPU limit, streams stats |
| D. netem sidecar | Sidecar sharing target network namespace adds latency, then removes it |
