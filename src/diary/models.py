"""Typed data model shared across every stage.

The fact sheet is the contract between the deterministic detect stages and the
generative narrator: a list of `Fact`s carrying *measured* numbers as already-
formatted strings. The narrator may only echo these; the validator enforces it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

# --- Fact kinds --------------------------------------------------------------
KIND_METRIC = "metric_anomaly"
KIND_ALARM = "alarm"
KIND_DEPLOY = "deploy"
KIND_COST = "cost_mover"

# --- Blast radius (how far a fact reaches) -----------------------------------
BLAST_SINGLE = "single-resource"
BLAST_SERVICE = "service"
BLAST_ACCOUNT = "account"

BLAST_WEIGHT = {BLAST_SINGLE: 0.3, BLAST_SERVICE: 0.6, BLAST_ACCOUNT: 1.0}

# A measured numeric token, kept ATOMIC and UNIT-AWARE so the validator can't be
# fooled by fragments. The design (see DECISIONS.md, "how do you validate a time"):
#   - a leading `$` and a trailing `%` are part of the token — "$41.30" != "41.30",
#     "87%" != "87" (same magnitude, different quantity, must not collapse);
#   - a clock time stays whole — "14:12" is one token, never {"14","12"}, so a
#     stray "14" elsewhere in prose does NOT validate against a time's fragments;
#   - a digit run glued to a letter *before* it is a label, not a measurement, so
#     "p99" yields nothing (the "99" never enters the allowed set);
#   - a digit run followed by a hyphen-word is a label too — "3-week" yields
#     nothing — while an ordinal ("3rd") keeps its "3" so streaks can be checked.
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.$])"          # not mid-number and not a label prefix (p99)
    r"\$?"                          # optional currency prefix, part of the token
    r"\d[\d,]*(?:\.\d+)?"          # the number, thousands commas allowed
    r"(?::\d{2})?"                 # optional :MM so clock times stay atomic
    r"%?"                          # optional percent suffix, part of the token
    r"(?!-)"                        # not a hyphen-label like 3-week
)


# Cardinal number-words are counts too, and a spelled-out "six" would otherwise
# slip the digit gate (see DECISIONS.md — the spelled-number edge). We normalize
# CARDINALS only; ordinals ("second", "third") are narrative sequence, not sheet
# values, so mapping them would wrongly flag "its third day". The edge doesn't
# vanish — it moves to spelled numbers above ten ("twenty").
_WORD_NUM = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
}
_WORD_RE = re.compile(r"\b(" + "|".join(_WORD_NUM) + r")\b")


def numeric_cores(text: str) -> set[str]:
    """Every measured numeric token in `text`, normalized.

    One tokenizer shared by fact-sheet building and draft-checking, so what is
    allowed and what is checked can never drift. Commas dropped; trailing decimal
    zeros dropped ("12.0" == "12", "$41.30" == "$41.3"); `$`, `%`, and `:` are
    preserved so unit and time distinctions survive; spelled cardinals one–ten are
    normalized to digits so "six" is checked exactly like "6".
    """
    out: set[str] = set()
    for m in _NUM_RE.finditer(text):
        tok = m.group(0)
        prefix = "$" if tok.startswith("$") else ""
        rest = tok[1:] if prefix else tok
        suffix = "%" if rest.endswith("%") else ""
        core = (rest[:-1] if suffix else rest).replace(",", "")
        if ":" not in core and "." in core:  # times aren't decimals
            core = core.rstrip("0").rstrip(".")
        if core:
            out.add(prefix + core + suffix)
    for m in _WORD_RE.finditer(text.lower()):
        out.add(_WORD_NUM[m.group(1)])
    return out


# --- keyword reference (used to open/close promised storylines) --------------
_STOP = {"the", "a", "an", "of", "in", "on", "and", "job", "new", "to"}


def title_keywords(title: str) -> list[str]:
    """Distinctive words in a thread title (drops short/common tokens)."""
    return [
        w
        for w in re.findall(r"[a-zA-Z][a-zA-Z0-9]+", title.lower())
        if w not in _STOP and len(w) > 2
    ]


def references(title: str, body_lower: str) -> bool:
    """Does `body_lower` clearly refer to a thread with this title?

    Requires at least TWO distinct keyword hits when the title has two or more —
    so an incidental word collision ("checkout" from an unrelated alarm) can't
    accidentally close a promise about a "Lambda code deploy to checkout".
    """
    kws = title_keywords(title)
    if not kws:
        return False
    need = min(2, len(set(kws)))
    hits = sum(1 for kw in set(kws) if kw in body_lower)
    return hits >= need


@dataclass
class Fact:
    """One measured event on the day, with its numbers as verbatim strings."""

    id: str
    kind: str
    topic: str  # stable storyline key, e.g. "lambda:checkout:duration"
    title: str  # short human label, e.g. "checkout Lambda p99 latency"
    numbers: dict[str, str] = field(default_factory=dict)  # label -> "12 min", "$4.20"
    blast_radius: str = BLAST_SINGLE
    novel: bool = False
    z_score: Optional[float] = None  # baseline deviation, if a metric fact
    magnitude: float = 0.0  # 0..1 intrinsic importance for non-metric facts
    detail: dict[str, Any] = field(default_factory=dict)

    def allowed_numbers(self) -> set[str]:
        cores: set[str] = set()
        for v in self.numbers.values():
            cores |= numeric_cores(str(v))
        return cores

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScoredFact:
    fact: Fact
    score: float
    components: dict[str, float]  # per-component contribution, for the table

    @property
    def topic(self) -> str:
        return self.fact.topic


# --- Thread statuses ---------------------------------------------------------
OPEN = "open"
ADVANCING = "advancing"
RESOLVED = "resolved"
EXPIRED = "expired"

ACTIVE_STATUSES = (OPEN, ADVANCING)


@dataclass
class Thread:
    """An ongoing storyline the diary remembers across days."""

    topic: str
    title: str
    status: str = OPEN
    opened_on: str = ""  # ISO date
    last_seen_on: str = ""  # ISO date
    weekday: int = 0  # weekday of opening, for "3rd Friday" streaks
    occurrences: int = 1
    streak: int = 1  # consecutive same-weekday recurrences
    note: str = ""  # latest one-line context handed to the narrator
    numbers: dict[str, str] = field(default_factory=dict)  # measured values + streak
    promise: bool = False  # yesterday's entry said "worth watching"

    def allowed_numbers(self) -> set[str]:
        cores: set[str] = set()
        for v in self.numbers.values():
            cores |= numeric_cores(str(v))
        return cores

    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Thread":
        return cls(**{k: d[k] for k in d if k in cls.__dataclass_fields__})


@dataclass
class Entry:
    """A single diary entry plus the provenance that produced it."""

    date: str  # ISO date
    body: str
    quiet: bool = False
    selected_fact_ids: list[str] = field(default_factory=list)
    open_thread_topics: list[str] = field(default_factory=list)
    promised_topics: list[str] = field(default_factory=list)
    tokens: Optional[int] = None
    cost_cents: Optional[float] = None
    validator_attempts: int = 1
    used_fallback: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Entry":
        return cls(**{k: d[k] for k in d if k in cls.__dataclass_fields__})
