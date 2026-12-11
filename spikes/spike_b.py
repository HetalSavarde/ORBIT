"""Spike B: a Toxiproxy latency toxic slows the API's DB calls and recovers when removed."""

import json
import statistics
import sys
import time
import urllib.error
import urllib.request

API = "http://localhost:8000/orders"
TOXI = "http://localhost:8474"
TOXIC = "/proxies/postgres/toxics"
LATENCY_MS = 500
N = 10


def timed_get(url):
    start = time.perf_counter()
    with urllib.request.urlopen(url, timeout=30) as resp:
        resp.read()
        assert resp.status == 200, f"status {resp.status}"
    return (time.perf_counter() - start) * 1000


def median_ms(n=N):
    return statistics.median(timed_get(API) for _ in range(n))


def toxiproxy(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        TOXI + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def main():
    try:  # clean slate in case a previous run was interrupted
        toxiproxy("DELETE", f"{TOXIC}/spike_latency")
    except urllib.error.HTTPError:
        pass

    median_ms(5)  # warm up the connection pool
    baseline = median_ms()

    toxiproxy(
        "POST",
        TOXIC,
        {
            "name": "spike_latency",
            "type": "latency",
            "stream": "downstream",
            "toxicity": 1.0,
            "attributes": {"latency": LATENCY_MS, "jitter": 0},
        },
    )
    try:
        slowed = median_ms()
    finally:  # always remove the fault, even if something above failed
        toxiproxy("DELETE", f"{TOXIC}/spike_latency")

    time.sleep(1)
    recovered = median_ms()

    added = slowed - baseline
    rose = 0.8 * LATENCY_MS <= added <= 1.5 * LATENCY_MS
    returned = recovered <= baseline + 50

    print(f"baseline  : {baseline:7.1f} ms")
    print(f"with toxic: {slowed:7.1f} ms (added {added:.1f}, toxic = {LATENCY_MS})")
    print(f"recovered : {recovered:7.1f} ms")
    print("latency rose by about the toxic amount:", "PASS" if rose else "FAIL")
    print("returned to normal after removal     :", "PASS" if returned else "FAIL")
    sys.exit(0 if rose and returned else 1)


if __name__ == "__main__":
    main()
