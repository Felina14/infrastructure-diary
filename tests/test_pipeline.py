"""The honest tests (BUILD_PLAN.md, the measured section), at pipeline level."""

import datetime as dt

import pytest

from diary import fixtures
from diary.config import Config
from diary.delivery.delivery import LocalDelivery
from diary.models import numeric_cores
from diary.narrator.template import TemplateNarrator
from diary.pipeline import run
from diary.store import LocalStore


@pytest.fixture
def store(tmp_path):
    return LocalStore(str(tmp_path / "state"))


def _run(store, scenario, day, config=None):
    return run(
        fixtures.build_scenario(scenario),
        store=store,
        config=config or Config(),
        narrator_backend=TemplateNarrator(),
        now=day,
        delivery=LocalDelivery(),
        diarybook_enabled=False,
    )


def test_planted_events_all_three_mentioned(store):
    """Planted-events test: a deploy, an alarm fire, a cost spike — all mentioned."""
    result = _run(store, "planted", dt.date(2026, 8, 14))
    body = result.entry.body.lower()
    hits = {
        "deploy": ("deploy" in body or "checkout" in body),
        "alarm": ("alarm" in body),
        "cost_spike": ("nat" in body or "spend" in body),
    }
    assert all(hits.values()), (hits, result.entry.body)


def test_quiet_day_is_short_and_number_free(store):
    """Quiet-day test: ~2 lines, no manufactured drama, no invented numbers."""
    result = _run(store, "quiet", dt.date(2026, 8, 14))
    assert result.entry.quiet
    sentences = [s for s in result.entry.body.replace("\n", " ").split(".") if s.strip()]
    assert len(sentences) <= 2
    assert numeric_cores(result.entry.body) == set()  # no numbers on a quiet day


def test_continuity_thread_referenced_two_days_later(store):
    """Continuity test: a thread flagged one day is closed on a later, quiet day."""
    # Day 1: batch runs long -> thread opens.
    _run(store, "batch", dt.date(2026, 8, 11))
    # Day 2: batch runs long again -> thread advances, entry promises to watch it.
    r2 = _run(store, "batch", dt.date(2026, 8, 12))
    assert "metric:batch:duration" in r2.entry.promised_topics
    # Day 3: quiet — the diary MUST close the loop it promised.
    r3 = _run(store, "quiet", dt.date(2026, 8, 13))
    body = r3.entry.body.lower()
    assert "batch" in body or "duration" in body, r3.entry.body


def test_lying_narrator_is_caught_and_falls_back(store):
    """A narrator that invents a number fails the contract and the template wins."""

    class LyingNarrator:
        name = "liar"
        last_usage = {}

        def generate(self, prompt, selected, open_threads, quiet, system=""):
            # 99999 is never on any sheet — arithmetic-in-prose, must be rejected.
            return "Today the batch processed 99999 requests, a personal best."

    result = run(
        fixtures.build_scenario("batch"),
        store=store,
        config=Config(),
        narrator_backend=LyingNarrator(),
        now=dt.date(2026, 8, 14),
        delivery=LocalDelivery(),
        diarybook_enabled=False,
    )
    assert result.entry.used_fallback
    assert "99999" not in result.entry.body
    assert numeric_cores(result.entry.body) <= _allowed(result)


def _allowed(result):
    allowed = set()
    for sf in result.selected:
        allowed |= sf.fact.allowed_numbers()
    for t in result.threads:
        allowed |= numeric_cores(t.note or "")
        allowed |= numeric_cores(t.title or "")
    return allowed


def test_variance_over_n_runs(store, tmp_path):
    """Numbers: fact-sheet size and selection are stable across N=5 runs."""
    sizes = []
    for i in range(5):
        s = LocalStore(str(tmp_path / f"run{i}"))
        r = _run(s, "planted", dt.date(2026, 8, 14))
        sizes.append(len(r.selected))
    assert len(set(sizes)) == 1  # deterministic detection -> zero variance
    assert sizes[0] == 3
