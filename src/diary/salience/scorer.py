"""Salience — editorial judgment, computed.

'What mattered today' as an interpretable weighted score. Each component is kept
separate so the article can print the scoring table and so the failure mode the
PRD names is visible: baseline deviation alone flags everything, novelty alone
misses the recurring thing, so they are combined additively with a per-kind
prior that keeps low-signal metric wobble quiet until its z-score earns it.
"""

from __future__ import annotations

from ..config import Config
from ..models import BLAST_WEIGHT, Fact, ScoredFact


def score_fact(fact: Fact, config: Config) -> ScoredFact:
    """Score one fact, returning the per-component breakdown."""
    comps: dict[str, float] = {}

    # baseline deviation: |z| normalized to [0,1] then weighted.
    z = abs(fact.z_score) if fact.z_score is not None else 0.0
    comps["baseline"] = min(z / config.z_cap, 1.0) * config.w_baseline

    # novelty: first-seen callers / event types. Additive, first-class term.
    comps["novelty"] = (
        config.w_novelty if (fact.novel and config.enable_novelty) else 0.0
    )

    # cost movement, carried as intrinsic magnitude for cost facts.
    if fact.kind == "cost_mover" and config.enable_cost:
        comps["cost"] = fact.magnitude * config.w_cost
    else:
        comps["cost"] = 0.0

    # blast radius: an account-wide fact outranks a single-resource one.
    comps["blast"] = BLAST_WEIGHT.get(fact.blast_radius, 0.3) * config.w_blast

    # per-kind prior: alarms/deploys are inherently notable; metric wobble is not.
    prior = config.kind_prior.get(fact.kind, 0.0)
    # non-metric facts also fold in their intrinsic magnitude (alarm severity,
    # deploy scope) so a big deploy outweighs a trivial one.
    if fact.kind != "metric_anomaly":
        prior += fact.magnitude * 0.5
    comps["kind_prior"] = prior

    score = sum(comps.values())
    return ScoredFact(fact=fact, score=round(score, 4), components=comps)


def score_all(facts: list[Fact], config: Config) -> list[ScoredFact]:
    return [score_fact(f, config) for f in facts]


def select(
    scored: list[ScoredFact],
    config: Config,
    force_topics: set[str] | None = None,
) -> list[ScoredFact]:
    """Pick the day's top facts.

    Facts clearing `select_threshold` (capped at `top_n`), *plus* any fact whose
    topic is a promised open thread (`force_topics`) — the diary must close loops
    it opened, even on an otherwise quiet day. On a boring day with no forced
    topics this returns nothing: the quiet day.
    """
    force_topics = force_topics or set()
    ranked = sorted(scored, key=lambda s: s.score, reverse=True)

    chosen: list[ScoredFact] = []
    seen: set[str] = set()
    for sf in ranked:
        forced = sf.fact.topic in force_topics
        clears = sf.score >= config.select_threshold
        if (clears and len(chosen) < config.top_n) or forced:
            if sf.fact.id not in seen:
                chosen.append(sf)
                seen.add(sf.fact.id)
    return chosen
