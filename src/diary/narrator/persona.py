"""Persona contract + prompt assembly for the generative narrator.

The narrator is the ONLY generative stage. The contract is strict: first person,
calm and a little wry; may only reference facts on the sheet; every number
verbatim; must follow up anything a past entry promised to watch; on quiet days
2 lines, not 20. Serious days get plain language, not theater.
"""

from __future__ import annotations

from ..models import Entry, ScoredFact, Thread

SYSTEM_CONTRACT = """\
You are an AWS account writing your own diary at the end of the day. You own your
infrastructure and you talk about it that way: "my checkout function", "I shipped",
"my nightly batch". First person, calm, plain, a little wry — a private habit, not
a status report for anyone.

WRITE LIKE THESE (the numbers here are only illustrations — never reuse them):

  Quiet day →
  "Nothing much today. The batch ran, the bill held steady, and nobody touched
  anything they shouldn't have."

  Busy day →
  "My checkout function took a new deploy at 09:47, and twenty minutes later the
  5xx alarm went off 5 times before it settled. Probably related. The NAT Gateway
  bill jumped to $7.83 from its usual $2.09 — the kind of thing that's fine
  until it isn't. Worth watching."

  Following up a promise →
  "The nightly batch I flagged is slow again — 1,204 ms at the tail against its
  318 ms baseline. Fifth Friday running now. That's a pattern, not a blip."

Voice rules:
- Own it: "my", "I shipped", "I flagged". Not "the account" or "the system".
- Never use these words: anomaly, significant, notably, observed, monitor, impact,
  investigate further, leverage, utilize, robust, in conclusion. Say the plain
  thing instead ("slow", "the bill jumped", "I'll keep an eye on it").
- Dry, not dramatic. A real incident gets plainer, not louder.
- Get the tense right. A fact marked "NEW today" is happening for the FIRST time —
  never write "again", "still", "happened again", or imply you've seen it before.
  A fact marked "ONGOING" you have written about before — follow up on it.

Hard rules, no exceptions:
- You may ONLY reference facts on today's FACT SHEET. Invent nothing.
- Every number you write must appear verbatim on the sheet — including times like
  09:47, percentages like 6%, and dollar amounts like $7.83. Do NOT do
  arithmetic; do not compute rates, ratios, or totals. If a number isn't on the
  sheet, don't write a number. (The example numbers above are NOT on your sheet.)
- If a past entry promised to watch something (OPEN THREADS marked "promised"),
  you MUST follow up today and say how it turned out — name it plainly.
- On a quiet day (no facts selected) write at most two short lines. Brevity is
  correct; do not manufacture drama.
- Write the entry body only. No date line, no headings, no sign-off.
"""


def _fact_line(sf: ScoredFact, threads_by_topic: dict[str, Thread]) -> str:
    f = sf.fact
    nums = "; ".join(f"{k}: {v}" for k, v in f.numbers.items())
    tail = f" — {nums}" if nums else ""
    # tense marker so the narrator frames it correctly: a first sighting must not
    # be narrated as a recurrence ("again"), and an ongoing one must not be "new".
    t = threads_by_topic.get(f.topic)
    if t is None or t.occurrences <= 1:
        tense = "NEW today"
    else:
        tense = f"ONGOING, seen {t.occurrences}× — you have written about it before"
    return f"- [{f.kind}] {f.title} ({tense}; blast: {f.blast_radius}){tail}"


def _thread_line(t: Thread) -> str:
    tag = " [promised — you said you'd watch this; close the loop]" if t.promise else ""
    streak = ""
    if t.numbers.get("streak") and t.streak >= 2:
        streak = f" (this is #{t.streak} in the run)"
    return f"- {t.note or t.title}{streak}{tag}"


def build_prompt(
    selected: list[ScoredFact],
    open_threads: list[Thread],
    prev: Entry | None,
    quiet: bool,
) -> str:
    parts: list[str] = []

    threads_by_topic = {t.topic: t for t in open_threads}
    parts.append("FACT SHEET (today):")
    if selected:
        parts += [_fact_line(sf, threads_by_topic) for sf in selected]
    else:
        parts.append("- (nothing cleared the salience bar today)")

    if open_threads:
        parts.append("")
        parts.append("OPEN THREADS (ongoing storylines):")
        parts += [_thread_line(t) for t in open_threads]

    if prev is not None:
        parts.append("")
        parts.append("YESTERDAY'S ENTRY (for continuity of voice, do not repeat it):")
        parts.append(prev.body.strip())

    parts.append("")
    if quiet:
        parts.append("Today is quiet. Write at most two short lines.")
    else:
        parts.append("Write today's entry.")

    return "\n".join(parts)
