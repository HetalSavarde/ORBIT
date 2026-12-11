"""Degraded rule (SRS section 7, decision D10). Good first core-logic task to extend."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Thresholds:
    p95_multiplier: float = 3.0
    error_rate: float = 0.05


def is_degraded(
    p95_ms: float | None,
    error_rate: float,
    up: bool,
    baseline_p95_ms: float,
    t: Thresholds = Thresholds(),
) -> bool:
    if not up:
        return True
    if error_rate > t.error_rate:
        return True
    return p95_ms is not None and p95_ms > t.p95_multiplier * baseline_p95_ms
