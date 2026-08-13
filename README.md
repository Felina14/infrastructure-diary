# The Infrastructure Diary

_My AWS account started keeping a diary._

Every night an agent reads the day's telemetry and writes the account's diary
entry — first person, selective, and with memory of previous days. It is **not a
summary**: it remembers (entries reference past entries), it has salience (it
selects what mattered, it doesn't list), and it has a narrator (a voice, a habit).

See [`BUILD_PLAN.md`](BUILD_PLAN.md) for the concept and [`DECISIONS.md`](DECISIONS.md)
for what bit me.

## The pipeline (deterministic detect → generative explain)

```
EventBridge (nightly)
      ▼
1. COLLECTOR   deterministic, no LLM
   metrics vs same-hour-of-week 3-week baseline (z-scores) · alarm history ·
   CloudTrail deploys/writes · Cost Explorer movers  →  FACT SHEET (typed JSON)
      ▼
2. SALIENCE    deterministic rules, no LLM
   scores each fact (baseline deviation · novelty · cost · blast radius · kind)
   · maintains THREADS (storylines that open, advance "3rd Friday", resolve,
   expire) · picks the top N + open threads · on a boring day picks nothing
      ▼
3. NARRATOR    Amazon Nova (Bedrock Converse API) — the only generative stage
   inputs: today's facts · yesterday's entry · open threads · persona contract
   may only reference facts on the sheet · every number verbatim · must close
   any loop a past entry promised · quiet days get 2 lines, not 20
      ▼
DELIVERY: SES + Slack   ·   ARCHIVE: DynamoDB + a static diary-book page on S3
```

The deterministic stages never call an LLM. The narrator is the only generative
stage, and the **fact-sheet validator** rejects any draft that writes a number
not on the sheet — so there is no arithmetic in prose, structurally.

## Quickstart (offline, no AWS, no Bedrock)

The whole pipeline runs against synthetic telemetry using a local store, a
deterministic template narrator, and a print sink.

```bash
python3 -m pytest -q          # the honest tests (26)
python3 run_local.py real     # one busy day
python3 run_local.py quiet    # the quiet-day entry
python3 run_local.py planted  # deploy + alarm + cost spike
python3 run_local.py week     # backfill a week -> .diary-week/diary-book.html
python3 run_local.py real --nova   # call Amazon Nova for real (profile felina-mam)
```

The `--nova` run invokes Amazon Nova on Bedrock through the Converse API using
the `felina-mam` profile (needs a US region with Nova model access). Everything
else stays offline.

`run_local.py week` writes the diary-book HTML page — the screenshot artifact for
the article, generated from a scripted week that opens a thread, promises to
watch it, and closes the loop on a later quiet day.

## The honest tests

Run with `make test`. They are the measured section of the article:

- **`test_pipeline.py::test_planted_events_all_three_mentioned`** — inject a
  deploy, an alarm fire, and a cost spike; the entry must mention all three.
- **`test_pipeline.py::test_quiet_day_is_short_and_number_free`** — an idle
  account gets ~2 lines and zero invented numbers. Brevity as correctness.
- **`test_pipeline.py::test_continuity_thread_referenced_two_days_later`** — a
  thread flagged one day is closed on a later, quiet day.
- **`test_pipeline.py::test_lying_narrator_is_caught_and_falls_back`** — a
  narrator that invents `99999` fails the contract and the template wins.
- **`test_salience.py` / `test_threads.py` / `test_validator.py` /
  `test_metrics.py`** — the deterministic core: scoring, storyline lifecycle,
  the numeric + promise gates, and same-hour-of-week z-scores.

## Layout

```
src/diary/
  collector/   metrics (z-scores) · alarms · deploys · cost   → fact sheet
  salience/    scorer (the scoring table) · threads (continuity)
  narrator/    persona contract · bedrock backend · template backend · validator
  delivery/    SES + Slack (+ local)
  diarybook/   the static journal page
  pipeline.py  the three stages, wired
  store.py     LocalStore (files) | DynamoStore (single table)
  handler.py   Lambda entry (nightly EventBridge target)
run_local.py   offline runner / backfill
template.yaml  SAM: Lambda + DynamoDB + S3 + schedule + IAM
```

## Deploy your own

```bash
sam build && sam deploy --guided
```

Deploy from a US region with **Amazon Nova model access enabled** in Bedrock.
Parameters worth setting: `BedrockModelId` (default `us.amazon.nova-lite-v1:0`;
also `us.amazon.nova-micro-v1:0` / `us.amazon.nova-pro-v1:0`), `MetricSpecsJson`
(the metrics to watch), and `DiarySender`/`DiaryRecipient` for email
(SES-verified). Slack is a webhook URL. Cost is dominated by the one nightly Nova
call — tokens ≈ cents per entry; the collector and storage are negligible.

For local runs against the account, use the `felina-mam` profile (the default in
`run_local.py`, overridable via `DIARY_AWS_PROFILE`/`AWS_PROFILE`).

### The narrator: Amazon Nova via the Converse API

The narrator calls Nova through Bedrock's model-agnostic **Converse** API, so it
isn't tied to a provider's native JSON. Nova accepts a `temperature`, so the
plan's low-temperature narrator is honored literally (default `0.2`). The honesty
guarantee doesn't depend on temperature — it's the validator's job. See
[`DECISIONS.md`](DECISIONS.md).

## What the diary can't see (honest residuals)

No logs in v1 (metrics/alarms/trail/cost only). Salience can miss a slow-burn
issue that never crosses a z-threshold. Narrative can mislead where a graph
wouldn't — which is why every number is measured once, by the collector, and
echoed verbatim or not at all.

**The diary's memory is only as old as its telemetry.** On my own account this
week, deploys were the whole story: the metric-anomaly path found nothing,
because the busy functions (a memlens corpus run) were only a week old and the
same-hour-of-week baseline needs three prior weeks to say anything. One of those
functions hit a **381-second** p99 duration — a genuine spike the diary stayed
silent on, because a first-week function has nothing to be a spike *against*.
That is the design working, not failing: no baseline, no claim. The metric path
is proven on fixtures (`tests/test_metrics.py`) and awaits an account with a few
weeks of rhythm behind it.
