"""CloudTrail lookup: deploys & notable writes.

UpdateFunctionCode, CFN Create/UpdateStack, IAM changes, security-group changes.
The 2 TPS LookupEvents limit is fine for a once-nightly scan of one day.
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from ..models import BLAST_ACCOUNT, BLAST_SERVICE, KIND_DEPLOY, Fact

# event name -> (human label, blast radius, novelty-worthy)
NOTABLE = {
    "UpdateFunctionCode20150331v2": ("Lambda code deploy", BLAST_SERVICE, False),
    "UpdateFunctionCode": ("Lambda code deploy", BLAST_SERVICE, False),
    "CreateStack": ("CloudFormation create", BLAST_SERVICE, True),
    "UpdateStack": ("CloudFormation update", BLAST_SERVICE, False),
    "AuthorizeSecurityGroupIngress": ("security-group opened", BLAST_ACCOUNT, True),
    "RevokeSecurityGroupIngress": ("security-group tightened", BLAST_ACCOUNT, False),
    "PutRolePolicy": ("IAM policy change", BLAST_ACCOUNT, True),
    "AttachRolePolicy": ("IAM policy attached", BLAST_ACCOUNT, True),
    "CreateAccessKey": ("new access key", BLAST_ACCOUNT, True),
}


def collect_deploy_facts(
    ct: Any,
    now: _dt.datetime,
    known_actors: set[str] | None = None,
    max_pages: int = 5,
) -> list[Fact]:
    """Scan the day's notable write events.

    Filters server-side with a LookupAttributes query PER notable event name,
    rather than paging the whole day's CloudTrail and filtering client-side.
    Notable writes are rare, so each query returns almost nothing — this stays
    well inside the 2 TPS LookupEvents budget even on a busy account.

    `known_actors` seeds novelty detection: a first-seen principal on a sensitive
    call is flagged novel.
    """
    known_actors = known_actors or set()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # aggregate by event name.
    agg: dict[str, dict[str, Any]] = {}
    for name in NOTABLE:
        kwargs: dict[str, Any] = {
            "StartTime": day_start,
            "EndTime": now,
            "LookupAttributes": [
                {"AttributeKey": "EventName", "AttributeValue": name}
            ],
            "MaxResults": 50,
        }
        for _ in range(max_pages):
            resp = ct.lookup_events(**kwargs)
            for ev in resp.get("Events", []):
                # the API matches EventName exactly, but guard anyway
                if ev.get("EventName") != name:
                    continue
                actor = ev.get("Username", "?")
                bucket = agg.setdefault(
                    name, {"count": 0, "actors": set(), "first": ev["EventTime"]}
                )
                bucket["count"] += 1
                bucket["actors"].add(actor)
                bucket["first"] = min(bucket["first"], ev["EventTime"])
            token = resp.get("NextToken")
            if not token:
                break
            kwargs["NextToken"] = token

    facts: list[Fact] = []
    for name, info in agg.items():
        label, blast, novelty_worthy = NOTABLE[name]
        novel = novelty_worthy and any(a not in known_actors for a in info["actors"])
        facts.append(
            Fact(
                id=f"deploy:{name}:{day_start.date().isoformat()}",
                kind=KIND_DEPLOY,
                topic=f"deploy:{name}",
                title=label,
                numbers={
                    "events": str(info["count"]),
                    "at": info["first"].strftime("%H:%M"),
                },
                blast_radius=blast,
                novel=novel,
                magnitude=0.6 if blast == BLAST_ACCOUNT else 0.4,
                detail={"actors": sorted(info["actors"])},
            )
        )
    return facts
