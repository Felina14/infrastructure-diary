# DECISIONS.md — The Infrastructure Diary

Running log of engineering decisions and what bit me. Referenced by the article's
"What bit me" section. Newest at the bottom.

## Architecture

- **One orchestrator Lambda, staged modules — not three Lambdas or Step Functions.**
  The pipeline is `collector → salience → narrator → delivery` (see BUILD_PLAN.md).
  For a single account running once a night, three Lambdas + a state machine is
  ceremony. The stages are pure Python modules behind clean interfaces; one
  `handler.py` orchestrates them. Easy to test, cheap to run, trivial to reason
  about. If a stage ever needs independent scaling/retry we can split it out.

- **The whole pipeline runs offline with zero AWS.** Every AWS touchpoint sits
  behind an interface (`Store`, narrator backend, delivery sink, collector
  clients). `LocalStore`, `TemplateNarrator`, and `LocalDelivery` let the entire
  end-to-end run against a fixture fact sheet — `python run_local.py`. This is
  how the honest tests run in CI without credentials, and how the diary-book
  screenshots for the article get generated from her real backfilled history.

- **`TemplateNarrator` is a real, deterministic narrator, not a stub.** It composes
  an honest first-person entry from the fact sheet using only sheet numbers. It
  is (a) the offline/CI narrator, (b) the quiet-day fallback, and (c) the
  fallback when the LLM draft fails the fact-sheet validator R times. Because it
  is deterministic it also makes the pipeline tests deterministic.

## Detect vs. explain (the core discipline)

- **Deterministic stages never call an LLM. The narrator is the only generative
  stage, and it may only echo facts on the sheet.** Numbers are measured once, by
  the collector, and flow through untouched. The narrator does no arithmetic; the
  validator rejects any digit in the prose that isn't verbatim on the sheet.

## Salience

- **Score = weighted, interpretable components, not a black box.** Components:
  baseline deviation (|z| capped and normalized), novelty (first-seen bonus),
  cost magnitude, blast radius, and a per-kind prior (an alarm firing is
  inherently more notable than a metric wobble). Each fact carries its component
  breakdown so the article can print the scoring table. See `salience/scorer.py`.

- **The interesting failure mode the PRD calls out is real and encoded in defaults:**
  salience without baselines flags everything (so blast/kind priors alone are kept
  low), baselines without novelty miss the new thing (so novelty is a first-class
  additive term). Weights live in `config.py` so they're tunable and visible.

- **Quiet day = nothing clears the bar.** Selection takes facts above
  `select_threshold`, capped at `top_n`. If nothing clears it and no promised
  thread is open, the day is quiet and the narrator writes ~2 lines. Brevity as
  correctness — enforced by the validator, not hoped for.

## Threads (continuity — the crown jewel)

- **A thread is keyed by a stable `topic` string, carried on every fact.** That's
  what lets "the batch job ran long" on Friday match the same storyline next
  Friday. The collector is responsible for assigning stable topics.

- **Open on first salient sighting; advance on recurrence; expire after N quiet
  days.** The PRD says "opens (repeated salient fact)"; I open on first sighting
  and only *advance* (surface prominently, compute the "3rd Friday" streak) on
  recurrence. Opening-on-first makes continuity robust and testable: a fact
  salient Tuesday leaves an open thread that Thursday's entry still sees.

- **The promise rule is derived from the entry text, per the PRD.** If yesterday's
  body referenced a thread *and* contained a watch phrase ("worth watching",
  "keep an eye"), that thread is flagged `promise=True`. Next run, promised
  threads are force-selected, and the validator **fails the draft** if the new
  body doesn't reference the promised topic. That's the loop-closing contract,
  enforced deterministically. See `salience/threads.py` + `narrator/validator.py`.

## Keeping the narrator honest

- **The fact-sheet validator is an exact-match numeric gate + a promise gate.**
  Extract every numeric token from the draft; every one must appear in the sheet's
  number set (formatting-normalized). Any stray digit → regenerate (up to R), then
  fall back to the template. No arithmetic in prose is thereby enforced
  structurally, not by asking nicely.

- **How do you validate a *time*? (the tokenizer is the whole ballgame.)** The
  first cut split on any digit run, so `14:12` became `{"14","12"}` — meaning a
  stray "14" anywhere in prose validated against a time's fragment, `p99` donated
  a free "99", and `$41.30`/`87%` collapsed to bare `41.30`/`87` (right magnitude,
  wrong quantity). The tokens have to be **atomic and unit-aware**: a clock time
  stays whole, `$` and `%` are part of the token, a digit *led* by a letter is a
  label not a measurement (`p99` → nothing), and a digit followed by a hyphen-word
  is a label too (`3-week` → nothing) while an ordinal keeps its digit (`3rd` →
  `3`, so streaks are checkable). One `numeric_cores` function does this for both
  the sheet and the draft, so "allowed" and "checked" can never drift. See
  `models.py` and `tests/test_tokenizer.py`.

- **Allowed numbers come from measured VALUES, never from parsing prose.** A subtle
  hole: thread *notes* embed stat labels ("p99", "3-week baseline"), and an
  earlier allowed-set built by tokenizing the note leaked those label fragments
  (`99`, `3`) into what the narrator was permitted to say. Now each thread carries
  a structured `numbers` dict (measured values + the streak count), and the
  allowed set is built only from selected facts' and threads' structured numbers.
  Labels can't leak; the streak "3" is sourced from the `streak` field, not an
  allowlist loophole.

- **The promise gate needs ≥2 keywords.** Closing a promise on a *single* shared
  word is too loose: yesterday promised "Lambda code deploy to checkout", today an
  unrelated `checkout-5xx` alarm fires, the word "checkout" appears, and the loop
  looks closed. So a reference requires at least two distinct title keywords (when
  the title has them), shared by both the set-side (did we promise X?) and the
  check-side (did we close X?) so they can't disagree. `models.references`.

- **The numeric gate wasn't enough — prose can lie without numbers.** A real
  quiet-day entry came back as the persona's quiet *exemplar*, copied word for
  word: "Nothing much today. The batch ran, the bill held steady, and nobody
  touched anything they shouldn't have." It sailed through the numbers-verbatim
  gate because it contains zero numbers — and it asserted facts (a batch, the
  bill, "nobody touched anything") that were never on the sheet. Two structural
  fixes: (1) the exemplars now describe a deliberately *different* account (an
  image-resize queue, a staging stack), so a parrot is visibly false against any
  real sheet; (2) a shingle gate rejects any draft that shares a 6+ word run with
  an exemplar (`validator._shingles`). Plus a prompt rule: on a quiet day, say
  only that nothing crossed the bar — do not invent reassuring nothings. The
  lesson for the article: an honesty gate that only checks numbers is blind to
  claims made without them; you also have to stop the model from copying the very
  examples you taught it with. See `narrator/validator.py` gate 4.

- **Spelled-out numbers were the next edge — now normalized.** The digit gate saw
  "6" but not "six", so a narrator that wrote "making it six in total" slipped a
  numeric claim past validation (it happened to be true — the sheet said 6 — but
  it wasn't *checked*). `numeric_cores` now normalizes spelled cardinals one–ten
  to digits, so "six" is validated exactly like "6" (and a wrong "seven" is
  caught). Deliberately **cardinals only** — ordinals like "second"/"third" are
  narrative sequence ("its third day"), not sheet values, so mapping them would
  wrongly flag honest continuity prose. The edge doesn't vanish, it *moves*:
  spelled numbers above ten ("twenty-three") still evade the gate. That is the
  article's third honesty beat, stated honestly — numbers verbatim → shingle gate
  → spelled cardinals normalized → and the tail of large spelled numbers remains
  the open edge. See `models.numeric_cores` and `tests/test_tokenizer.py`.

## Bedrock / the narrator model

- **Narrator is Amazon Nova, called through the Bedrock Converse API — not a
  provider-native invoke body.** Converse has one uniform request/response shape
  across Bedrock models, so the narrator isn't coupled to any vendor's JSON
  dialect; swapping `BEDROCK_MODEL_ID` to another Converse-capable model is a
  config change, not a code change. Default: `us.amazon.nova-lite-v1:0` (the
  `us.` prefix is a cross-region inference profile; deploy in a US region with
  Nova model access enabled). boto3 ships in the Lambda runtime, so no dependency
  layer to bundle. Response usage (`inputTokens`/`outputTokens`) feeds the
  cents-per-entry number.

- **"temp low" is now literal.** Nova accepts `temperature` in
  `inferenceConfig`, so the plan's low-temperature narrator is honored directly
  (default 0.2, via `NARRATOR_TEMPERATURE`). This is the one nicety Converse-on-
  Nova buys over the newer Claude models, which reject a non-default temperature.
  Honesty still does not depend on temperature — that's the validator's job.

- **AWS profile `felina-mam` for local runs.** All AWS access goes through
  `aws.py`, which resolves `DIARY_AWS_PROFILE` (or `AWS_PROFILE`) and a US-region
  default. Local real runs (`run_local.py <scenario> --nova`) default the profile
  to `felina-mam`; the deployed Lambda has no profile and uses its execution role.
  IAM grants `bedrock:InvokeModel`/`Converse` on both the inference-profile ARN
  and the cross-region `amazon.nova-*` foundation-model ARNs (a `us.` profile
  fans out across US regions).

## Scope-cut order (from BUILD_PLAN.md, honored in code)

Cost facts, the diary-book page, and novelty are all behind flags/config so they
can be cut without touching the core. Never cut: threads/continuity, the
validator, the quiet-day behavior, real entries from real data. All present.
