import datetime as dt

from diary import fixtures
from diary.config import Config
from diary.models import ADVANCING, EXPIRED, OPEN, RESOLVED
from diary.salience import scorer
from diary.salience.threads import ThreadTracker


def _scored_select(name, config):
    scored = scorer.score_all(fixtures.build_scenario(name), config)
    return scorer.select(scored, config)


def test_thread_opens_on_first_sighting():
    config = Config()
    tracker = ThreadTracker().bind_config(config)
    tracker.update(_scored_select("batch", config), dt.date(2026, 8, 11))
    t = tracker.threads["metric:batch:duration"]
    assert t.status == OPEN
    assert t.occurrences == 1


def test_thread_advances_and_counts_weekday_streak():
    config = Config()
    tracker = ThreadTracker().bind_config(config)
    # three consecutive Fridays a week apart
    for wk in range(3):
        day = dt.date(2026, 8, 14) + dt.timedelta(weeks=wk)  # Aug 14 is a Friday
        assert day.weekday() == 4
        tracker.update(_scored_select("batch", config), day)
    t = tracker.threads["metric:batch:duration"]
    assert t.status == ADVANCING
    assert t.occurrences == 3
    assert t.streak == 3
    assert "3rd Friday" in t.note


def test_thread_expires_after_quiet_gap():
    config = Config(expire_days=3)
    tracker = ThreadTracker().bind_config(config)
    tracker.update(_scored_select("batch", config), dt.date(2026, 8, 11))
    # nothing seen for 5 days
    tracker.update([], dt.date(2026, 8, 16))
    assert tracker.threads["metric:batch:duration"].status == EXPIRED


def test_promise_is_set_and_then_resolved():
    config = Config()
    tracker = ThreadTracker().bind_config(config)
    day = dt.date(2026, 8, 11)
    tracker.update(_scored_select("batch", config), day)
    surfaced = tracker.active()
    # an entry that references the batch thread and promises to watch it
    tracker.apply_promises("The batch duration is worth watching.", surfaced)
    assert tracker.promised_topics() == {"metric:batch:duration"}

    # next day it goes quiet: a promised, now-quiet thread resolves (held fine)
    tracker.update([], day + dt.timedelta(days=1))
    assert tracker.threads["metric:batch:duration"].status == RESOLVED


def test_promise_requires_both_reference_and_watch_phrase():
    config = Config()
    tracker = ThreadTracker().bind_config(config)
    tracker.update(_scored_select("batch", config), dt.date(2026, 8, 11))
    surfaced = tracker.active()
    # references the thread but makes no promise
    tracker.apply_promises("The batch duration was high today.", surfaced)
    assert tracker.promised_topics() == set()
