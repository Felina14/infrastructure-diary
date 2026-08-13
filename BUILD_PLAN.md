# My AWS Account Started Keeping a Diary — Build Plan

_Cloud Ops week. Every night, an agent reads the day's telemetry and writes the
account's diary entry — first person, selective, and with memory of previous days.
Delivered with your morning coffee._

Concept name: **The Infrastructure Diary**. Working title: _"My AWS Account Started
Keeping a Diary."_ Publish Sun Aug 16; comment on the Cloud Ops 4x4 when it drops
(~Aug 17–18).

Disclosed prior art (cite in article): AWS's own "Using Generative AI to Gain
Insights into CloudWatch Logs" (stateless summarization) and marketplace plain-English
security summaries. The diary differs structurally: **memory** (entries reference past
entries), **salience** (it selects what mattered, it doesn't list), **narrator**
(first person, a voice, a habit — not a report).

---

## The three-stage pipeline (deterministic detect → generative explain)

```
EventBridge (nightly, e.g. 05:30 local)
        ▼
1. COLLECTOR Lambda  — deterministic, no LLM
   · GetMetricData: key metrics vs same-hour-of-week 3-week baseline (z-scores)
   · CloudWatch alarm history for the day (fires, durations, co-firings)
   · CloudTrail lookup: deploys & notable writes (UpdateFunctionCode, CFN
     Update/CreateStack, IAM changes, security-group changes)
   · Cost Explorer: yesterday's spend vs trailing-7-day median, top movers
   → emits FACT SHEET: typed JSON list of events with measured numbers
        ▼
2. SALIENCE scorer  — deterministic rules, no LLM
   · scores each fact: baseline deviation, novelty (first-seen), cost, blast radius
   · maintains THREADS (DynamoDB): ongoing storylines — "batch job ran long,
     3rd consecutive Friday", "the new scaling limit, watched since Aug 12"
   · picks the day's top N facts + open threads; on a boring day, picks nothing
        ▼
3. NARRATOR  — Bedrock (temp low), the only generative stage
   inputs: today's selected facts · yesterday's entry · open threads · persona
   contract: first person, calm and a little wry; may ONLY reference facts on the
   sheet; every number verbatim from the sheet; must follow up on anything a past
   entry promised to watch; on quiet days writes 2 lines, not 20
        ▼
DELIVERY: SES email + Slack webhook · ARCHIVE: DynamoDB + a tiny static
"diary book" page on S3/CloudFront (entries in a readable journal layout — the
screenshot artifact for the article)
```

## What makes it technically deep (the article's deep-dive sections)

1. **Salience is editorial judgment, computed.** What "mattered today" as z-scores
   against the account's own weekly rhythm, novelty detection (first-seen API
   callers/event types), and cost deltas. The interesting failure mode: salience
   without baselines flags everything; baselines without novelty miss the new thing.
   Show the scoring table. This section is the real engineering.
2. **Continuity — the diary remembers.** The THREADS mechanism: how a storyline
   opens (repeated salient fact), advances ("3rd Friday in a row"), resolves
   ("held fine today"), and expires. Plus the promise rule: if the diary wrote
   "worth watching", tomorrow's entry MUST close the loop. Stateful narrative over
   stateless telemetry — the thing summaries can't do, and the invention's core.
3. **Keeping the narrator honest.** The fact-sheet contract: numbers verbatim, no
   arithmetic in prose, entries regenerated if any number in the draft fails an
   exact-match check against the sheet (deterministic validator, from Second
   Reader's playbook). Persona design without drama: serious days get plain
   language, not theater.

## The honest tests (Fri — the measured section)

- **Planted-events test:** inject 3 notable events (a deploy, an alarm fire, a cost
  spike); the entry must mention all 3. Report hit rate.
- **The quiet-day test** ("a demo that never fails proves nothing"): on an idle
  account the diary must write ~2 lines, not hallucinate drama. Show the quiet entry
  in the article — brevity as correctness.
- **Continuity test:** a thread planted Tue must be referenced correctly Thu.
- **Numbers:** cost per entry (tokens ≈ cents), collector runtime, fact-sheet size.
  Run N=5, show variance.

## Day plan (today = Tue Aug 11)

- **Tue — spike:** collector against HER real account (it has genuine activity:
  deploys, alarms, Lambdas from recent weeks). Does the fact sheet come out clean?
  Is CloudTrail lookup fast enough nightly (2 TPS limit is fine)? One end-to-end
  entry with a crude prompt. DECISIONS.md from minute one.
- **Wed — salience + threads:** scoring rules, DynamoDB threads table, quiet-day
  behavior. This is the hard day.
- **Thu — narrator:** persona prompt, fact-sheet contract + validator, yesterday's
  entry in context, promise rule. Delivery (SES/Slack) + the diary-book page.
- **Fri — measure:** the three tests above + numbers. Record/screenshot the
  diary-book page with a week of real entries (backfill by running collector over
  the past 5 days' data — the account's real history makes real entries).
- **Sat — write. Sun — publish.**

## Article skeleton (her voice)

1. Cold open: the morning dashboard ritual — three tabs, forty widgets, and the
   honest confession that she stopped reading them. Everyone has.
2. The idea, named: what if the account wrote a diary instead? A real entry, shown
   immediately (the hook is the artifact).
3. Prior art, disclosed: summaries exist. Why a diary is not a summary: memory,
   salience, narrator.
4. Deep dive 1: computing "what mattered" (salience + baselines + novelty).
5. Deep dive 2: the threads — teaching the narrator to remember (the crown jewel).
6. Deep dive 3: keeping it honest (fact-sheet contract, validator, quiet days).
7. A week of my account's real diary (screenshots — including the quiet day).
8. What bit me (DECISIONS.md).
9. Honest residuals: what the diary can't see (no logs in v1), salience misses,
   where narrative could mislead vs a graph, retention limits on baselines.
10. Deploy your own (SAM, one command, cost table — cents/day), cleanup, repo,
    references.

Title candidates:
- "My AWS Account Started Keeping a Diary"
- "The Infrastructure Diary: Narrative as an Observability Interface"
  (subtitle carries the searchable half)

## Scope-cut order

1. Cut Cost Explorer facts (keep metrics + alarms + deploys).
2. Cut the diary-book web page (Slack/email delivery only; screenshot from Slack).
3. Cut novelty detection (keep baselines + threads).
4. NEVER cut: threads/continuity, the fact-sheet validator, the quiet-day test,
   real entries from her real account.
