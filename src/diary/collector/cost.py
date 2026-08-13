"""Cost Explorer: yesterday's spend vs the trailing-7-day median, top movers.

First on the scope-cut list (BUILD_PLAN.md), so it sits behind config.enable_cost.
"""

from __future__ import annotations

import datetime as _dt
import statistics
from typing import Any

from ..models import BLAST_ACCOUNT, KIND_COST, Fact


def median_delta_fact(
    service: str, yesterday: float, trailing: list[float], threshold_pct: float = 25.0
) -> Fact | None:
    """Pure: emit a cost fact if yesterday moved beyond `threshold_pct` of median."""
    if not trailing:
        return None
    med = statistics.median(trailing)
    if med <= 0:
        return None
    delta_pct = (yesterday - med) / med * 100.0
    if abs(delta_pct) < threshold_pct:
        return None
    return Fact(
        id=f"cost:{service}",
        kind=KIND_COST,
        topic=f"cost:{service}",
        title=f"{service} spend",
        numbers={
            "yesterday": f"${yesterday:.2f}",
            "7-day median": f"${med:.2f}",
            "change": f"{delta_pct:+.0f}%",
        },
        blast_radius=BLAST_ACCOUNT,
        magnitude=min(1.0, abs(delta_pct) / 100.0),
        detail={"delta_pct": delta_pct},
    )


def collect_cost_facts(ce: Any, now: _dt.datetime, threshold_pct: float = 25.0) -> list[Fact]:
    end = now.date()
    start = end - _dt.timedelta(days=8)
    resp = ce.get_cost_and_usage(
        TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
        Granularity="DAILY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )
    # build per-service daily series.
    series: dict[str, list[float]] = {}
    days = resp.get("ResultsByTime", [])
    for day in days:
        for grp in day.get("Groups", []):
            svc = grp["Keys"][0]
            amt = float(grp["Metrics"]["UnblendedCost"]["Amount"])
            series.setdefault(svc, []).append(amt)

    facts: list[Fact] = []
    for svc, vals in series.items():
        if len(vals) < 2:
            continue
        yesterday = vals[-1]
        trailing = vals[:-1]
        f = median_delta_fact(svc, yesterday, trailing, threshold_pct)
        if f is not None:
            facts.append(f)
    # keep only the top movers by magnitude.
    facts.sort(key=lambda f: f.magnitude, reverse=True)
    return facts[:3]
