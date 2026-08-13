"""Lambda entry point — the nightly EventBridge target.

Collects the fact sheet from live AWS, runs the pipeline, persists, delivers,
and publishes the diary-book page. Metric specs are supplied via the
DIARY_METRIC_SPECS env var (JSON) so the watched metrics are configuration.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from typing import Any

from . import aws
from .collector.collector import AwsClients, build_fact_sheet
from .collector.metrics import MetricSpec
from .config import Config
from .delivery.delivery import build_delivery
from .narrator.bedrock import NovaNarrator
from .pipeline import run
from .store import build_store


def _load_metric_specs() -> list[MetricSpec]:
    raw = os.environ.get("DIARY_METRIC_SPECS", "[]")
    specs = []
    for d in json.loads(raw):
        specs.append(MetricSpec(**d))
    return specs


def lambda_handler(event: dict | None = None, context: Any = None) -> dict:
    config = Config.from_env()
    now = _dt.datetime.now(_dt.timezone.utc)

    # aws.client is profile-aware: it uses DIARY_AWS_PROFILE/AWS_PROFILE locally
    # (felina-mam) and the execution role in Lambda.
    clients = AwsClients(
        cloudwatch=aws.client("cloudwatch"),
        cloudtrail=aws.client("cloudtrail"),
        cost_explorer=aws.client("ce") if config.enable_cost else None,
    )
    store = build_store()

    # seed novelty from principals seen on prior nights so a recurring actor is
    # never re-flagged "first time I've seen this".
    known = store.load_known_actors()
    facts = build_fact_sheet(
        clients, _load_metric_specs(), now, config, known_actors=known
    )
    new_actors = set()
    for f in facts:
        new_actors |= set(f.detail.get("actors", []))
    store.save_known_actors(known | new_actors)

    result = run(
        facts,
        store=store,
        config=config,
        narrator_backend=NovaNarrator(),
        now=now.date(),
        delivery=build_delivery(),
    )
    return {
        "date": result.entry.date,
        "quiet": result.entry.quiet,
        "facts": len(facts),
        "selected": len(result.selected),
        "used_fallback": result.entry.used_fallback,
        "body": result.entry.body,
    }
