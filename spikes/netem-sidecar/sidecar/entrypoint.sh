#!/bin/bash
# NOT USED by spikes/netem-sidecar/run_spike.py (it calls `tc` directly).
# The checks below measure over loopback (127.0.0.1), which netem on eth0 does not
# affect, so the latency numbers here do NOT prove the delay worked. Use run_spike.py.
set -Eeuo pipefail

LATENCY_MS="${LATENCY_MS:-100}"
SAMPLE_COUNT="${SAMPLE_COUNT:-5}"
INTERFACE="${INTERFACE:-}"

cleanup_done=false

find_interface() {
  if [[ -n "${INTERFACE}" ]]; then
    printf '%s' "${INTERFACE}"
  else
    ip route | awk '/default/ {print $5; exit}'
  fi
}

remove_fault() {
  local interface="$1"
  if [[ "${cleanup_done}" == "true" ]]; then
    return 0
  fi
  if tc qdisc show dev "${interface}" | grep -q " qdisc netem "; then
    tc qdisc del dev "${interface}" root
  fi
  cleanup_done=true
}

trap 'remove_fault "${INTERFACE_USED:-eth0}"' EXIT
trap 'remove_fault "${INTERFACE_USED:-eth0}"; exit 130' INT TERM

INTERFACE_USED="$(find_interface)"
if [[ -z "${INTERFACE_USED}" ]]; then
  echo "Could not determine the shared network interface" >&2
  exit 1
fi

echo "Checking initial connectivity..."
curl --fail --silent --show-error --max-time 2 http://127.0.0.1:8080/ >/dev/null

measure_latency() {
  local label="$1"
  local total=0
  local -i i
  local elapsed
  echo "${label}:"
  for ((i=1; i<=SAMPLE_COUNT; i++)); do
    elapsed="$(curl --fail --silent --output /dev/null --max-time 2 \
      --write-out '%{time_total}' http://127.0.0.1:8080/)"
    total=$((total + $(awk "BEGIN {printf \"%.0f\", ${elapsed} * 1000}")))
    echo "  sample ${i}: ${elapsed} s"
  done
  awk "BEGIN {printf \"  average: %.3f ms\\n\", ${total}/${SAMPLE_COUNT}}"
}

measure_latency "Baseline"

echo "Applying ${LATENCY_MS} ms netem latency on ${INTERFACE_USED}"
tc qdisc replace dev "${INTERFACE_USED}" root netem delay "${LATENCY_MS}ms"
tc qdisc show dev "${INTERFACE_USED}" | grep "qdisc netem"

measure_latency "With latency"
curl --fail --silent --show-error --max-time 2 http://127.0.0.1:8080/ >/dev/null

echo "Removing netem impairment..."
tc qdisc del dev "${INTERFACE_USED}" root
cleanup_done=true

if tc qdisc show dev "${INTERFACE_USED}" | grep -q " qdisc netem "; then
  echo "Netem qdisc still present after explicit removal" >&2
  exit 1
fi

measure_latency "After removal"
echo "Reachability and cleanup check only (loopback; does NOT prove latency rose). Run run_spike.py for the real test."
