"""Spike D: netem on the target's eth0 delays traffic arriving from another container."""

import statistics
import subprocess
import sys

NET = "orbit-netem-spike-network"
TARGET = "orbit-netem-target"
SIDECAR_IMAGE = "orbit-netem-spike-sidecar"
LATENCY_MS = 100
SAMPLES = 5


def sh(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def sample_ms():
    out = sh(
        "docker",
        "run",
        "--rm",
        "--network",
        NET,
        "curlimages/curl",
        "-s",
        "-o",
        "/dev/null",
        "-w",
        "%{time_total}",
        f"http://{TARGET}:8080/",
    )
    return float(out) * 1000


def average():
    return statistics.mean(sample_ms() for _ in range(SAMPLES))


def tc(*args):
    return sh(
        "docker",
        "run",
        "--rm",
        "--network",
        f"container:{TARGET}",
        "--cap-add",
        "NET_ADMIN",
        "--entrypoint",
        "tc",
        SIDECAR_IMAGE,
        *args,
    )


def main():
    sh("docker", "compose", "build")
    sh("docker", "compose", "up", "-d", "target")
    sample_ms()  # warm up
    baseline = average()
    tc("qdisc", "replace", "dev", "eth0", "root", "netem", "delay", f"{LATENCY_MS}ms")
    try:
        slowed = average()
    finally:  # always remove the fault
        tc("qdisc", "del", "dev", "eth0", "root")
    left_over = "netem" in tc("qdisc", "show", "dev", "eth0")
    recovered = average()

    rose = slowed - baseline >= 0.8 * LATENCY_MS
    returned = recovered <= baseline + 30 and not left_over
    print(f"baseline {baseline:.1f} ms | with netem {slowed:.1f} ms | recovered {recovered:.1f} ms")
    print("latency rose by about the netem delay:", "PASS" if rose else "FAIL")
    print("returned to normal, no rule left    :", "PASS" if returned else "FAIL")
    sys.exit(0 if rose and returned else 1)


if __name__ == "__main__":
    main()
