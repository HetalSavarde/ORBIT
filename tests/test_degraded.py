from orbit.degraded import is_degraded


def test_down_is_degraded():
    assert is_degraded(None, 0.0, False, 40)


def test_latency_over_3x_baseline():
    assert is_degraded(130, 0.0, True, 40)
    assert not is_degraded(120, 0.0, True, 40)


def test_error_rate_over_5_percent():
    assert is_degraded(40, 0.06, True, 40)
    assert not is_degraded(40, 0.05, True, 40)
