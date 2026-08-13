"""Compose an entry: build prompt → generate → validate → retry → fall back.

Keeps the narrator honest without trusting it: any draft that fails the
fact-sheet contract is regenerated up to R times, then replaced by the
deterministic template (which passes by construction).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from ..config import Config
from ..models import Entry, ScoredFact, Thread
from . import validator
from .persona import EXEMPLARS, SYSTEM_CONTRACT, build_prompt
from .template import TemplateNarrator


@dataclass
class NarrationResult:
    body: str
    quiet: bool
    attempts: int
    used_fallback: bool
    tokens: Optional[int]
    problems: list[str]


def _allowed_numbers(selected: list[ScoredFact], threads: list[Thread]) -> set[str]:
    """Allowed numbers come only from MEASURED values — today's selected facts
    and each open thread's structured `numbers` (measured values + streak). Never
    from parsing prose, so stat labels like "p99"/"3-week" can't leak fragments in.
    """
    allowed: set[str] = set()
    for sf in selected:
        allowed |= sf.fact.allowed_numbers()
    for t in threads:
        allowed |= t.allowed_numbers()
    return allowed


def compose_entry(
    selected: list[ScoredFact],
    open_threads: list[Thread],
    prev: Entry | None,
    config: Config,
    backend: Any,
    fallback: Optional[Any] = None,
) -> NarrationResult:
    quiet = len(selected) == 0
    promised = [t for t in open_threads if t.promise]
    allowed = _allowed_numbers(selected, open_threads)
    prompt = build_prompt(selected, open_threads, prev, quiet)
    fallback = fallback or TemplateNarrator()

    last_problems: list[str] = []
    max_attempts = config.max_validator_retries + 1
    for attempt in range(1, max_attempts + 1):
        body = backend.generate(
            prompt=prompt,
            selected=selected,
            open_threads=open_threads,
            quiet=quiet,
            system=SYSTEM_CONTRACT,
        )
        ok, problems = validator.check(
            body,
            allowed,
            promised,
            quiet,
            quiet_max_sentences=config.quiet_max_sentences,
            exemplars=EXEMPLARS,
        )
        if ok:
            tokens = _tokens(backend)
            return NarrationResult(body.strip(), quiet, attempt, False, tokens, [])
        last_problems = problems

    # every attempt failed the contract → deterministic fallback.
    body = fallback.generate(
        prompt=prompt,
        selected=selected,
        open_threads=open_threads,
        quiet=quiet,
        system=SYSTEM_CONTRACT,
    )
    return NarrationResult(
        body.strip(), quiet, max_attempts, True, None, last_problems
    )


def _tokens(backend: Any) -> Optional[int]:
    usage = getattr(backend, "last_usage", None)
    if not usage:
        return None
    return int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
