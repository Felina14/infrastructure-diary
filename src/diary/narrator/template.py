"""TemplateNarrator — a deterministic narrator.

Not a stub: it composes an honest first-person entry from the fact sheet using
only sheet numbers, references promised threads (closing the loop), and stays
short on quiet days. It is the offline/CI narrator, the quiet-day path, and the
validator fallback. Because it's deterministic it makes the pipeline tests
deterministic too.
"""

from __future__ import annotations

from ..models import ScoredFact, Thread


class TemplateNarrator:
    name = "template"

    def generate(
        self,
        prompt: str,
        selected: list[ScoredFact],
        open_threads: list[Thread],
        quiet: bool,
        system: str = "",
    ) -> str:
        if quiet or not selected:
            return self._quiet(open_threads)
        return self._busy(selected, open_threads)

    # -- quiet day: at most two lines ----------------------------------------
    def _quiet(self, open_threads: list[Thread]) -> str:
        promised = [t for t in open_threads if t.promise]
        if promised:
            t = promised[0]
            # close the loop we promised, briefly.
            kw = _keyword(t.title)
            return f"Quiet day. The {kw} I said I'd watch held fine — nothing moved."
        return "Quiet day. Nothing worth writing home about."

    # -- busy day ------------------------------------------------------------
    def _busy(self, selected: list[ScoredFact], open_threads: list[Thread]) -> str:
        lines: list[str] = []
        selected_topics = {sf.fact.topic for sf in selected}
        promised_topics = {t.topic for t in open_threads if t.promise}

        # follow up promised threads first — the loop-closing contract.
        for t in [t for t in open_threads if t.promise]:
            kw = _keyword(t.title)
            still = next((sf for sf in selected if sf.fact.topic == t.topic), None)
            if still:
                nums = _nums(still)
                lines.append(
                    f"The {kw} I flagged is still with me{(' — ' + nums) if nums else ''}."
                )
            else:
                lines.append(f"The {kw} I said I'd watch settled down today.")

        # the day's facts, most salient first.
        openers = ["Today I", "I also", "And I", "Then I"]
        for i, sf in enumerate(selected):
            # skip a fact already spoken for by a promise follow-up above
            if any(
                t.promise and t.topic == sf.fact.topic for t in open_threads
            ) and lines:
                continue
            verb = _verb(sf)
            nums = _nums(sf)
            opener = openers[min(i, len(openers) - 1)]
            clause = f"{opener} {verb} {sf.fact.title}"
            if nums:
                clause += f" — {nums}"
            lines.append(clause + ".")

        # open a watch on a storyline that actually moved today and wasn't just
        # closed as a promise — this is what creates continuity next day.
        advancing = [
            t
            for t in open_threads
            if t.status == "advancing"
            and t.topic in selected_topics
            and t.topic not in promised_topics
        ]
        if advancing:
            t = advancing[0]
            lines.append(f"The {_keyword(t.title)} is worth watching.")

        return " ".join(lines)


def _nums(sf: ScoredFact) -> str:
    return ", ".join(f"{v}" for v in sf.fact.numbers.values())


def _verb(sf: ScoredFact) -> str:
    kind = sf.fact.kind
    return {
        "alarm": "had an alarm on",
        "deploy": "shipped a change to",
        "cost_mover": "watched the bill move on",
        "metric_anomaly": "saw something off in",
    }.get(kind, "noticed")


def _keyword(title: str) -> str:
    # A short referential phrase carrying >=2 distinctive keywords, so the
    # template's own output clears the validator's stricter promise gate.
    from ..models import title_keywords

    words = title_keywords(title)
    return " ".join(words[:2]) if words else title
