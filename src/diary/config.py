"""Tunable configuration for the pipeline.

Weights and thresholds live here so the salience model is visible and the
article can print them. Everything is overridable from the environment so the
same code runs in the Lambda and on a laptop.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _f(name: str, default: float) -> float:
    v = os.environ.get(name)
    return float(v) if v not in (None, "") else default


def _i(name: str, default: int) -> int:
    v = os.environ.get(name)
    return int(v) if v not in (None, "") else default


@dataclass
class Config:
    # --- salience weights (per-component contribution to the score) ---------
    w_baseline: float = 1.0  # how much |z| deviation matters
    w_novelty: float = 0.6  # first-seen bonus (added, not multiplied)
    w_cost: float = 0.5  # cost movement
    w_blast: float = 0.4  # blast radius scaling
    z_cap: float = 4.0  # |z| beyond this is already "as loud as it gets"

    # per-kind prior: an alarm firing is inherently notable; a metric wobble
    # needs its z-score to earn attention.
    kind_prior: dict = field(
        default_factory=lambda: {
            "alarm": 0.8,
            "deploy": 0.5,
            "cost_mover": 0.3,
            "metric_anomaly": 0.1,
        }
    )

    # --- selection ----------------------------------------------------------
    select_threshold: float = 0.9  # a fact must clear this to make the entry
    top_n: int = 6  # cap on facts per entry

    # --- threads ------------------------------------------------------------
    expire_days: int = 6  # an untouched thread expires after this many days

    # --- narrator -----------------------------------------------------------
    max_validator_retries: int = 2
    quiet_max_sentences: int = 2

    # --- feature flags (scope-cut order from BUILD_PLAN.md) -----------------
    enable_cost: bool = True
    enable_novelty: bool = True
    enable_diarybook: bool = True

    @classmethod
    def from_env(cls) -> "Config":
        c = cls()
        c.w_baseline = _f("W_BASELINE", c.w_baseline)
        c.w_novelty = _f("W_NOVELTY", c.w_novelty)
        c.w_cost = _f("W_COST", c.w_cost)
        c.w_blast = _f("W_BLAST", c.w_blast)
        c.z_cap = _f("Z_CAP", c.z_cap)
        c.select_threshold = _f("SELECT_THRESHOLD", c.select_threshold)
        c.top_n = _i("TOP_N", c.top_n)
        c.expire_days = _i("EXPIRE_DAYS", c.expire_days)
        c.max_validator_retries = _i("MAX_VALIDATOR_RETRIES", c.max_validator_retries)
        c.quiet_max_sentences = _i("QUIET_MAX_SENTENCES", c.quiet_max_sentences)
        c.enable_cost = os.environ.get("ENABLE_COST", "1") != "0"
        c.enable_novelty = os.environ.get("ENABLE_NOVELTY", "1") != "0"
        c.enable_diarybook = os.environ.get("ENABLE_DIARYBOOK", "1") != "0"
        return c
