import pytest

import app.main as main


@pytest.fixture(autouse=True)
def detectors(client):
    """Use the test baseline (limit 14.0) and the fake forest."""


@pytest.mark.parametrize("value, z_score, fixed", [
    (7.0, False, False),
    (14.0, False, False),  # the limit itself is still normal
    (14.1, True, False),
    (30.0, True, False),
    (30.1, True, True),
])
def test_limits(value, z_score, fixed):
    verdicts = main.detect(value, [])
    assert verdicts["z_score_limit"] == 14.0
    assert verdicts["z_score"] is z_score
    assert verdicts["fixed_threshold"] is fixed


def test_isolation_forest_verdict():
    assert main.detect(20.0, [])["isolation_forest"] is True
    assert main.detect(7.0, [])["isolation_forest"] is False


@pytest.mark.parametrize("points, available", [(0, False), (39, False), (40, True)])
def test_rolling_needs_enough_history(points, available):
    verdicts = main.detect(20.0, [7.0] * points)
    assert (verdicts["rolling"] is not None) is available
    assert (verdicts["rolling_limit"] is not None) is available


def test_rolling_limit_uses_minimum_spread():
    # Constant history has zero spread, so the 2-point minimum applies: 7 + 3 * 2.
    assert main.detect(7.0, [7.0] * 60)["rolling_limit"] == 13.0


def test_rolling_limit_uses_scaled_median_deviation():
    # Median 20, median absolute deviation 10: 20 + 3 * 10 * 1.4826.
    assert main.detect(7.0, [10.0, 20.0, 30.0] * 20)["rolling_limit"] == 64.48


def test_z_score_decides_when_recent_spikes_hide_an_anomaly():
    """Regression: the rolling limit once decided, and missed loads that followed a spike."""
    verdicts = main.detect(27.0, [10.0, 20.0, 30.0] * 20)
    assert verdicts["rolling"] is False
    assert main.decide(verdicts) == (True, 14.0, "z_score")


def test_rolling_alone_does_not_raise_an_anomaly():
    verdicts = main.detect(13.5, [7.0] * 60)
    assert verdicts["rolling"] is True
    assert main.decide(verdicts)[0] is False
