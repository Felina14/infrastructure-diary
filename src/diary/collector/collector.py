"""Assemble the FACT SHEET: typed list of events with measured numbers.

Deterministic, no LLM. Pulls from CloudWatch metrics, alarm history, CloudTrail,
and (optionally) Cost Explorer, and returns a flat list[Fact].
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any

from ..config import Config
from ..models import Fact
from . import alarms, cost, deploys
from .metrics import MetricSpec, collect_metric_facts


@dataclass
class AwsClients:
    cloudwatch: Any
    cloudtrail: Any
    cost_explorer: Any = None


def build_fact_sheet(
    clients: AwsClients,
    metric_specs: list[MetricSpec],
    now: _dt.datetime,
    config: Config,
    known_actors: set[str] | None = None,
) -> list[Fact]:
    facts: list[Fact] = []
    facts += collect_metric_facts(clients.cloudwatch, metric_specs, now)
    facts += alarms.collect_alarm_facts(clients.cloudwatch, now)
    facts += deploys.collect_deploy_facts(clients.cloudtrail, now, known_actors)
    if config.enable_cost and clients.cost_explorer is not None:
        facts += cost.collect_cost_facts(clients.cost_explorer, now)
    return facts
