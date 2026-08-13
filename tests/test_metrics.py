import datetime as dt

from diary.collector.metrics import MetricSpec, compute_zscore, metric_fact_from_series


def test_zscore_flat_baseline_is_zero():
    # a flat baseline can't distinguish signal; we say nothing rather than divide by 0
    assert compute_zscore(500.0, [200.0, 200.0, 200.0]) == 0.0


def test_zscore_detects_spike():
    z = compute_zscore(500.0, [200.0, 210.0, 190.0])
    assert z > 3.0


def test_zscore_needs_enough_history():
    assert compute_zscore(500.0, [200.0]) == 0.0


def _spec():
    return MetricSpec(
        key="batch:duration",
        namespace="AWS/Lambda",
        metric_name="Duration",
        stat="p99",
        dimensions={"FunctionName": "nightly-batch"},
        unit_label="ms",
        z_threshold=2.0,
    )


def test_metric_fact_emitted_on_same_hour_of_week_spike():
    peak = dt.datetime(2026, 8, 14, 2, 0)  # Friday 02:00
    day = {peak: 812.0}
    # same hour on the previous three Fridays, all ~240
    history = {
        peak - dt.timedelta(weeks=w): v for w, v in [(1, 240.0), (2, 250.0), (3, 235.0)]
    }
    fact = metric_fact_from_series(_spec(), day, history)
    assert fact is not None
    assert fact.topic == "metric:batch:duration"
    assert "812" in fact.numbers["p99"]
    assert fact.z_score > 2.0


def test_metric_fact_suppressed_when_within_baseline():
    peak = dt.datetime(2026, 8, 14, 2, 0)
    day = {peak: 245.0}
    history = {
        peak - dt.timedelta(weeks=w): v for w, v in [(1, 240.0), (2, 250.0), (3, 235.0)]
    }
    assert metric_fact_from_series(_spec(), day, history) is None
