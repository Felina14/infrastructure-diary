"""Threads — the diary remembers.

A storyline opens on the first salient sighting of a topic, advances on
recurrence (computing "3rd Friday in a row" streaks), resolves when a promised
storyline goes quiet, and expires after N untouched days. The promise rule —
if yesterday said "worth watching", today MUST close the loop — is enforced
here (force-selection) and in the validator (fail if unreferenced).
"""

from __future__ import annotations

import datetime as _dt
import re

from ..config import Config
from ..models import (
    ACTIVE_STATUSES,
    ADVANCING,
    EXPIRED,
    OPEN,
    RESOLVED,
    Fact,
    ScoredFact,
    Thread,
    references,
)

# Phrases that constitute a promise to follow up.
_WATCH_RE = re.compile(
    r"\b(worth watching|keep an eye|keeping an eye|watching (this|it|that|to see)"
    r"|see if it holds|see if this holds|check .* tomorrow|revisit tomorrow)\b",
    re.IGNORECASE,
)


def _parse_date(s: str) -> _dt.date:
    return _dt.date.fromisoformat(s)


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


class ThreadTracker:
    """Owns the set of storylines. Pure; caller persists `self.threads`."""

    def __init__(self, threads: list[Thread] | None = None):
        self.threads: dict[str, Thread] = {t.topic: t for t in (threads or [])}

    # -- persistence helpers --------------------------------------------------
    def as_list(self) -> list[Thread]:
        return list(self.threads.values())

    def active(self) -> list[Thread]:
        return [t for t in self.threads.values() if t.is_active()]

    def promised_topics(self) -> set[str]:
        return {t.topic for t in self.threads.values() if t.promise and t.is_active()}

    # -- the daily step -------------------------------------------------------
    def update(self, selected: list[ScoredFact], today: _dt.date) -> None:
        """Combined advance + age (used by unit tests and simple callers).

        The pipeline calls `advance` and `age` separately so the narrator can
        close a promised loop *before* that thread is resolved. See DECISIONS.md.
        """
        promised_before = self.promised_topics()
        touched = self.advance(selected, today)
        self.age(today, touched, promised_before)

    def advance(self, selected: list[ScoredFact], today: _dt.date) -> set[str]:
        """Open new threads and advance recurring ones. Returns touched topics."""
        touched: set[str] = set()
        for sf in selected:
            fact = sf.fact
            touched.add(fact.topic)
            t = self.threads.get(fact.topic)
            if t is None:
                self.threads[fact.topic] = Thread(
                    topic=fact.topic,
                    title=fact.title,
                    status=OPEN,
                    opened_on=today.isoformat(),
                    last_seen_on=today.isoformat(),
                    weekday=today.weekday(),
                    occurrences=1,
                    streak=1,
                    note=self._first_note(fact),
                    numbers=dict(fact.numbers),
                )
                continue
            self._advance(t, fact, today)
        return touched

    def age(
        self, today: _dt.date, touched: set[str], promised_before: set[str]
    ) -> None:
        """Resolve promised-but-quiet storylines; expire stale ones."""
        for t in self.threads.values():
            if t.topic in touched or not t.is_active():
                continue
            last = _parse_date(t.last_seen_on)
            gap = (today - last).days
            if t.topic in promised_before:
                # a promised storyline that went quiet has held: resolve it (the
                # narrator has already closed the loop with the good news).
                t.status = RESOLVED
                t.note = f"{t.title} held fine — no movement today"
                t.promise = False
            elif gap >= self.config_expire:
                t.status = EXPIRED

    # `update` reads expire threshold lazily so a Tracker can be built without a
    # Config in simple tests; wire it via `bind_config`.
    config_expire: int = 6

    def bind_config(self, config: Config) -> "ThreadTracker":
        self.config_expire = config.expire_days
        return self

    # -- internals ------------------------------------------------------------
    def _advance(self, t: Thread, fact: Fact, today: _dt.date) -> None:
        last = _parse_date(t.last_seen_on)
        t.occurrences += 1
        t.status = ADVANCING
        t.title = fact.title or t.title

        # weekday streak: consecutive same-weekday recurrences ~1 week apart.
        if today.weekday() == t.weekday and 6 <= (today - last).days <= 8:
            t.streak += 1
        elif today.weekday() != t.weekday:
            # different weekday breaks the "every Friday" framing
            t.streak = 1

        t.last_seen_on = today.isoformat()
        # structured numbers the narrator may reuse and the validator will allow:
        # today's measured values, plus the streak count so "3rd Friday" is sourced.
        t.numbers = dict(fact.numbers)
        if t.streak >= 2 and today.weekday() == t.weekday:
            t.numbers["streak"] = str(t.streak)
        t.note = self._advance_note(t, fact, today)

    def _first_note(self, fact: Fact) -> str:
        nums = ", ".join(f"{k} {v}" for k, v in fact.numbers.items())
        return f"first seen: {fact.title} ({nums})" if nums else f"first seen: {fact.title}"

    def _advance_note(self, t: Thread, fact: Fact, today: _dt.date) -> str:
        weekday_name = today.strftime("%A")
        nums = ", ".join(f"{k} {v}" for k, v in fact.numbers.items())
        if t.streak >= 2 and today.weekday() == t.weekday:
            head = f"{t.title}, {_ordinal(t.streak)} {weekday_name} in a row"
        else:
            head = f"{t.title}, day {t.occurrences}"
        return f"{head} ({nums})" if nums else head

    # -- the promise rule -----------------------------------------------------
    def apply_promises(self, body: str, surfaced: list[Thread]) -> None:
        """After the entry is written, flag threads the diary promised to watch.

        A thread earns `promise=True` when the body both references it (its title
        keyword appears) and contains a watch phrase. Cleared threads lose it.
        """
        has_watch = bool(_WATCH_RE.search(body))
        low = body.lower()
        for t in self.threads.values():
            if t.status == RESOLVED:
                t.promise = False
                continue
            if not t.is_active():
                continue
            referenced = references(t.title, low)
            t.promise = bool(has_watch and referenced and t in surfaced)
