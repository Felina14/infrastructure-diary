"""Synthetic fact sheets for offline runs, tests, and the honest tests.

These stand in for a real account's telemetry when no AWS creds are present.
`build_scenario` returns a list[Fact] for a named scenario; `WEEK` is a scripted
multi-day sequence used to demonstrate continuity and to generate the diary-book
screenshot for the article.
"""

from __future__ import annotations

from .models import (
    BLAST_ACCOUNT,
    BLAST_SERVICE,
    BLAST_SINGLE,
    KIND_ALARM,
    KIND_COST,
    KIND_DEPLOY,
    KIND_METRIC,
    Fact,
)


def deploy_fact(id_="deploy:checkout") -> Fact:
    return Fact(
        id=id_,
        kind=KIND_DEPLOY,
        topic="deploy:checkout",
        title="Lambda code deploy to checkout",
        numbers={"events": "1", "at": "14:12"},
        blast_radius=BLAST_SERVICE,
        magnitude=0.4,
    )


def alarm_fact(id_="alarm:5xx") -> Fact:
    return Fact(
        id=id_,
        kind=KIND_ALARM,
        topic="alarm:checkout-5xx",
        title="alarm checkout-5xx",
        numbers={"fires": "3", "at": "14:20"},
        blast_radius=BLAST_SERVICE,
        magnitude=0.8,
    )


def cost_spike_fact(id_="cost:NATGateway") -> Fact:
    return Fact(
        id=id_,
        kind=KIND_COST,
        topic="cost:NATGateway",
        title="NAT Gateway spend",
        numbers={"yesterday": "$41.30", "7-day median": "$22.10", "change": "+87%"},
        blast_radius=BLAST_ACCOUNT,
        magnitude=0.87,
    )


def batch_duration_fact(z=3.1, id_="metric:batch") -> Fact:
    return Fact(
        id=id_,
        kind=KIND_METRIC,
        topic="metric:batch:duration",
        title="Duration on nightly-batch",
        numbers={
            "p99": "812 ms",
            "3-week baseline": "240 ms",
            "z-score": f"{z:.1f}",
        },
        blast_radius=BLAST_SERVICE,
        z_score=z,
    )


def minor_metric_fact() -> Fact:
    # deliberately below threshold — should NOT be selected.
    return Fact(
        id="metric:minor",
        kind=KIND_METRIC,
        topic="metric:minor",
        title="Invocations on a quiet function",
        numbers={"Sum": "12", "3-week baseline": "10", "z-score": "0.4"},
        blast_radius=BLAST_SINGLE,
        z_score=0.4,
    )


def build_scenario(name: str) -> list[Fact]:
    if name == "quiet":
        # nothing clears the bar
        return [minor_metric_fact()]
    if name == "planted":
        # the planted-events test: a deploy, an alarm fire, a cost spike.
        return [deploy_fact(), alarm_fact(), cost_spike_fact(), minor_metric_fact()]
    if name == "real":
        # a realistic busy-but-not-on-fire day
        return [deploy_fact(), batch_duration_fact(), minor_metric_fact()]
    if name == "batch":
        return [batch_duration_fact()]
    raise ValueError(f"unknown scenario: {name}")
