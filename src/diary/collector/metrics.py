"""Metric anomalies vs. the account's own weekly rhythm.

The baseline is same-hour-of-week over the trailing 3 weeks (a Friday 2pm is
compared to the last three Friday 2pms, not to Sunday 3am). The z-score of the
target day's peak hour against that baseline is the detection signal. z-score
math is a pure function so it is unit-tested directly.
"""

from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass
from typing import Any, Optional

from ..models import BLAST_SERVICE, KIND_METRIC, Fact


def compute_zscore(current: float, history: list[float]) -> float:
    """z-score of `current` against `history` (population std).

    Returns 0.0 when there isn't enough history or the baseline is flat — we do
    not fabricate a signal from a degenerate baseline (that's the "baselines
    without novelty miss the new thing" failure the PRD warns about; a flat
    baseline means we can't say anything, so we say nothing).
    """
    if len(history) < 2:
        return 0.0
    mean = sum(history) / len(history)
    var = sum((h - mean) ** 2 for h in history) / len(history)
    std = math.sqrt(var)
    if std == 0:
        return 0.0
    return (current - mean) / std


@dataclass
class MetricSpec:
    key: str  # stable topic suffix, e.g. "checkout:duration"
    namespace: str  # e.g. "AWS/Lambda"
    metric_name: str  # e.g. "Duration"
    stat: str  # e.g. "p99", "Average", "Sum"
    dimensions: dict[str, str]  # e.g. {"FunctionName": "checkout"}
    unit_label: str  # for the fact sheet, e.g. "ms"
    z_threshold: float = 2.0
    blast: str = BLAST_SERVICE


def _same_hour_of_week_baseline(
    series: dict[_dt.datetime, float], peak_ts: _dt.datetime, weeks: int = 3
) -> list[float]:
    """Values at the same weekday+hour on each of the previous `weeks` weeks."""
    out: list[float] = []
    for w in range(1, weeks + 1):
        ts = peak_ts - _dt.timedelta(weeks=w)
        if ts in series:
            out.append(series[ts])
    return out


def _peak(series: dict[_dt.datetime, float]) -> Optional[tuple[_dt.datetime, float]]:
    if not series:
        return None
    ts = max(series, key=lambda k: series[k])
    return ts, series[ts]


def metric_fact_from_series(
    spec: MetricSpec,
    day_series: dict[_dt.datetime, float],
    history_series: dict[_dt.datetime, float],
) -> Optional[Fact]:
    """Build a Fact if the day's peak deviates beyond the spec's z-threshold.

    Pure — takes hourly series, so it is testable without CloudWatch.
    `day_series`/`history_series` map hour-timestamp -> value.
    """
    peak = _peak(day_series)
    if peak is None:
        return None
    peak_ts, peak_val = peak
    baseline = _same_hour_of_week_baseline(history_series, peak_ts)
    z = compute_zscore(peak_val, baseline)
    if abs(z) < spec.z_threshold:
        return None
    mean = (sum(baseline) / len(baseline)) if baseline else peak_val
    return Fact(
        id=f"metric:{spec.key}:{peak_ts.date().isoformat()}",
        kind=KIND_METRIC,
        topic=f"metric:{spec.key}",
        title=f"{spec.metric_name} on {_dim_label(spec)}",
        numbers={
            spec.stat: f"{_fmt(peak_val)} {spec.unit_label}".strip(),
            "3-week baseline": f"{_fmt(mean)} {spec.unit_label}".strip(),
            "z-score": f"{z:.1f}",
        },
        blast_radius=spec.blast,
        z_score=z,
        detail={"peak_ts": peak_ts.isoformat()},
    )


def _dim_label(spec: MetricSpec) -> str:
    return ", ".join(spec.dimensions.values()) or spec.namespace


def _fmt(v: float) -> str:
    return f"{v:.0f}" if abs(v) >= 10 or v == int(v) else f"{v:.1f}"


# --- CloudWatch-backed collection (deployed path) ----------------------------
def collect_metric_facts(
    cw: Any,
    specs: list[MetricSpec],
    now: _dt.datetime,
    baseline_weeks: int = 3,
) -> list[Fact]:
    """Pull hourly series for the target day + 3 prior weeks via GetMetricData."""
    facts: list[Fact] = []
    start = (now - _dt.timedelta(weeks=baseline_weeks + 1)).replace(
        minute=0, second=0, microsecond=0
    )
    for spec in specs:
        series = _get_hourly(cw, spec, start, now)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day = {ts: v for ts, v in series.items() if ts >= day_start}
        hist = {ts: v for ts, v in series.items() if ts < day_start}
        fact = metric_fact_from_series(spec, day, hist)
        if fact is not None:
            facts.append(fact)
    return facts


def _get_hourly(
    cw: Any, spec: MetricSpec, start: _dt.datetime, end: _dt.datetime
) -> dict[_dt.datetime, float]:
    query: dict[str, Any] = {
        "Id": "m1",
        "MetricStat": {
            "Metric": {
                "Namespace": spec.namespace,
                "MetricName": spec.metric_name,
                "Dimensions": [
                    {"Name": k, "Value": v} for k, v in spec.dimensions.items()
                ],
            },
            "Period": 3600,
            "Stat": spec.stat if spec.stat not in ("p99", "p95", "p90") else spec.stat,
        },
    }
    resp = cw.get_metric_data(
        MetricDataQueries=[query], StartTime=start, EndTime=end, ScanBy="TimestampAscending"
    )
    result = resp["MetricDataResults"][0]
    out: dict[_dt.datetime, float] = {}
    for ts, val in zip(result.get("Timestamps", []), result.get("Values", [])):
        # normalise to the top of the hour
        out[ts.replace(minute=0, second=0, microsecond=0)] = float(val)
    return out
