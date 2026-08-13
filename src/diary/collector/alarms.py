"""CloudWatch alarm history for the day: fires, durations, co-firings."""

from __future__ import annotations

import datetime as _dt
from typing import Any

from ..models import BLAST_SERVICE, KIND_ALARM, Fact


def collect_alarm_facts(cw: Any, now: _dt.datetime) -> list[Fact]:
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    resp = cw.describe_alarm_history(
        HistoryItemType="StateUpdate",
        StartDate=day_start,
        EndDate=now,
        ScanBy="TimestampAscending",
    )
    # group state transitions per alarm, count ALARM entries.
    fires: dict[str, list[_dt.datetime]] = {}
    for item in resp.get("AlarmHistoryItems", []):
        summary = item.get("HistorySummary", "")
        if "to ALARM" not in summary:
            continue
        name = item["AlarmName"]
        fires.setdefault(name, []).append(item["Timestamp"])

    facts: list[Fact] = []
    for name, times in fires.items():
        count = len(times)
        first = min(times)
        facts.append(
            Fact(
                id=f"alarm:{name}:{day_start.date().isoformat()}",
                kind=KIND_ALARM,
                topic=f"alarm:{name}",
                title=f"alarm {name}",
                numbers={
                    "fires": str(count),
                    "at": first.strftime("%H:%M"),
                },
                blast_radius=BLAST_SERVICE,
                magnitude=min(1.0, 0.4 + 0.2 * count),
                detail={"co_firing": len(fires) > 1},
            )
        )
    return facts
