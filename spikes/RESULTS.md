# Spike results

| Spike | Date | OS | Docker version | Run by | Result | Numbers / notes |
|---|---|---|---|---|---|---|
| A | 2026-12-10 | Windows 11, Docker Desktop (WSL2) | 28.5.1 | Hetal | PASS | /health, GET and POST /orders return 200; /products returns db then cache; Toxiproxy log shows API connection |
| B | 2026-12-10 | Windows 11, Docker Desktop (WSL2) | 28.5.1 | Hetal | PASS | baseline 16.4 ms, with 500 ms toxic 520.0 ms (added 503.6), recovered 13.4 ms |
| A | | macOS | | | | |
| B | | macOS | | | | |
| A | | Linux | | | | |
| B | | Linux | | | | |
| C | | | | | | |
| D | | | | | | | 