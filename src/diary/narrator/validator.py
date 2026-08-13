"""The fact-sheet contract, enforced deterministically.

Two gates:
  1. Numbers verbatim — every numeric token in the prose must appear on the
     sheet. This forbids arithmetic in prose structurally: the narrator can't
     write a number it wasn't handed. (From Second Reader's playbook.)
  2. Promise follow-up — if a thread was promised ("worth watching") yesterday,
     today's body must reference it, closing the loop.
  3. Quiet-day brevity — an entry with nothing selected must be short.

`check` returns (ok, problems); the narrator regenerates on failure and falls
back to the deterministic template after R attempts.
"""

from __future__ import annotations

import re

from ..models import numeric_cores, references
from .threads_ref import ThreadLike

# A few numbers are always safe to say without being on the sheet. Kept empty —
# the contract is strict. When streak ordinals arrive ("3rd Friday"), the "3" is
# sourced from the thread's `streak` field onto the sheet, NOT from a loophole here.
_ALWAYS_ALLOWED: set[str] = set()


def check(
    body: str,
    allowed_numbers: set[str],
    promised: list[ThreadLike],
    quiet: bool,
    quiet_max_sentences: int = 2,
) -> tuple[bool, list[str]]:
    problems: list[str] = []
    allowed = set(allowed_numbers) | _ALWAYS_ALLOWED

    # 1. numbers verbatim
    stray = numeric_cores(body) - allowed
    if stray:
        problems.append(
            f"unsourced numbers in prose: {sorted(stray)} "
            f"(sheet allows {sorted(allowed)})"
        )

    # 2. promise follow-up — every promised thread must be clearly referenced
    #    (>=2 keywords), so an incidental word collision can't fake loop-closure.
    low = body.lower()
    for t in promised:
        if not references(t.title, low):
            problems.append(
                f"promised thread not closed: '{t.title}' unreferenced"
            )

    # 3. quiet-day brevity
    if quiet:
        sentences = [s for s in re.split(r"[.!?\n]+", body) if s.strip()]
        if len(sentences) > quiet_max_sentences:
            problems.append(
                f"quiet day too long: {len(sentences)} sentences "
                f"(max {quiet_max_sentences})"
            )

    return (not problems, problems)
