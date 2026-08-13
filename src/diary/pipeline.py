"""The three-stage pipeline, wired end to end.

    facts (given or collected)
        -> salience.score + select   (deterministic)
        -> threads.update            (deterministic, stateful)
        -> narrator.compose          (generative, validated)
        -> persist + deliver + diary-book

Callable with a pre-built fact sheet (offline, tests, backfill) or with live AWS
clients (the Lambda). The narrator backend and delivery sink are injected.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any, Optional

from .config import Config
from .diarybook import render as diarybook
from .models import Entry, Fact
from .narrator.narrator import compose_entry
from .narrator.template import TemplateNarrator
from .salience import scorer
from .salience.threads import ThreadTracker
from .store import Store


@dataclass
class PipelineResult:
    entry: Entry
    scored: list  # list[ScoredFact], for the scoring table
    selected: list
    threads: list


def run(
    facts: list[Fact],
    store: Store,
    config: Config,
    narrator_backend: Any,
    now: _dt.date,
    delivery: Optional[Any] = None,
    diarybook_enabled: Optional[bool] = None,
) -> PipelineResult:
    # 1. SALIENCE ------------------------------------------------------------
    tracker = ThreadTracker(store.load_threads()).bind_config(config)
    promised_before = tracker.promised_topics()
    scored = scorer.score_all(facts, config)
    selected = scorer.select(scored, config, force_topics=promised_before)

    # 2. THREADS (advance only — resolve/expire happens after narration so the
    #    narrator can close a loop it promised before that thread is retired).
    touched = tracker.advance(selected, now)
    open_threads = tracker.active()

    # 3. NARRATOR ------------------------------------------------------------
    prev = store.get_previous_entry()
    result = compose_entry(
        selected,
        open_threads,
        prev,
        config,
        backend=narrator_backend,
        fallback=TemplateNarrator(),
    )

    # promise detection for tomorrow, then age today's storylines.
    tracker.apply_promises(result.body, open_threads)
    tracker.age(now, touched, promised_before)

    entry = Entry(
        date=now.isoformat(),
        body=result.body,
        quiet=result.quiet,
        selected_fact_ids=[sf.fact.id for sf in selected],
        open_thread_topics=[t.topic for t in open_threads],
        promised_topics=sorted(tracker.promised_topics()),
        tokens=result.tokens,
        cost_cents=_estimate_cost_cents(result.tokens),
        validator_attempts=result.attempts,
        used_fallback=result.used_fallback,
    )

    # 4. PERSIST + DELIVER + PUBLISH ----------------------------------------
    store.save_entry(entry)
    store.save_threads(tracker.as_list())

    if delivery is not None:
        delivery.deliver(entry)

    enabled = config.enable_diarybook if diarybook_enabled is None else diarybook_enabled
    if enabled:
        diarybook.publish(store.recent_entries(), config_enabled=True)

    return PipelineResult(entry=entry, scored=scored, selected=selected, threads=tracker.as_list())


def _estimate_cost_cents(tokens: Optional[int]) -> Optional[float]:
    """Rough cents-per-entry estimate (tokens ~= cents), for the article's numbers.

    Uses a blended ~$5/1M-token rate as a stand-in; the real figure is read from
    the model's Bedrock pricing. Tokens dominate; runtime is negligible.
    """
    if not tokens:
        return None
    return round(tokens / 1_000_000 * 500, 4)  # cents at ~$5/1M blended
