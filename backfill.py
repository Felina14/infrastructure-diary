#!/usr/bin/env python3
"""Real backfill: run the collector against the real account for the last N days,
generate real entries with Nova, render the diary-book page.

    python backfill.py            # last 7 days, profile felina-mam
    python backfill.py 10         # last 10 days

What it reads (all under the felina-mam profile, in the profile's region):
  - CloudWatch alarm history   (config-free — scans the account's alarms)
  - CloudTrail notable writes  (config-free — deploys, IAM/SG changes)
  - CloudWatch Lambda metrics  (auto-discovered from list_metrics; Duration p99
                                vs same-hour-of-week 3-week baseline)

Cost Explorer is intentionally OFF for this first backfill: its single-day
historical window needs an off-by-one fix (CE's End is exclusive) and cost is #1
on the scope-cut list. Threads carry across days, so continuity is real.

Missing IAM permissions degrade to fewer facts (a warning), never a crash.
"""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
os.environ.setdefault("DIARY_AWS_PROFILE", "felina-mam")

from diary import aws  # noqa: E402
from diary.collector import alarms, deploys  # noqa: E402
from diary.collector.metrics import MetricSpec, collect_metric_facts  # noqa: E402
from diary.config import Config  # noqa: E402
from diary.diarybook import render as diarybook  # noqa: E402
from diary.models import Fact  # noqa: E402
from diary.narrator.bedrock import NovaNarrator  # noqa: E402
from diary.pipeline import run  # noqa: E402
from diary.store import LocalStore  # noqa: E402

ROOT = os.path.join(os.getcwd(), ".diary-real")


def _safe(label: str, fn):
    """Run a collector call; on any AWS error, warn and return []."""
    try:
        return fn()
    except Exception as e:  # botocore ClientError, EndpointConnectionError, etc.
        code = getattr(getattr(e, "response", {}), "get", lambda *_: {})("Error", {})
        msg = code.get("Code") if isinstance(code, dict) else None
        print(f"    ! {label}: {msg or type(e).__name__} — {str(e)[:120]}")
        return []


def discover_lambda_specs(cw, limit: int = 6) -> list[MetricSpec]:
    """Find Lambda functions that emit Duration and watch each one's p99."""
    specs: list[MetricSpec] = []
    seen: set[str] = set()
    token = None
    for _ in range(3):  # up to 3 pages
        kwargs = {"Namespace": "AWS/Lambda", "MetricName": "Duration"}
        if token:
            kwargs["NextToken"] = token
        resp = cw.list_metrics(**kwargs)
        for m in resp.get("Metrics", []):
            dims = {d["Name"]: d["Value"] for d in m.get("Dimensions", [])}
            if set(dims) != {"FunctionName"}:  # skip Resource/alias dupes
                continue
            fn = dims["FunctionName"]
            if fn in seen:
                continue
            seen.add(fn)
            specs.append(
                MetricSpec(
                    key=f"lambda:{fn}:duration",
                    namespace="AWS/Lambda",
                    metric_name="Duration",
                    stat="p99",
                    dimensions={"FunctionName": fn},
                    unit_label="ms",
                    z_threshold=2.0,
                )
            )
            if len(specs) >= limit:
                return specs
        token = resp.get("NextToken")
        if not token:
            break
    return specs


def build_day_facts(cw, ct, specs, now_dt, known_actors) -> list[Fact]:
    facts: list[Fact] = []
    if specs:
        facts += _safe("metrics", lambda: collect_metric_facts(cw, specs, now_dt))
    facts += _safe("alarms", lambda: alarms.collect_alarm_facts(cw, now_dt))
    facts += _safe(
        "deploys",
        lambda: deploys.collect_deploy_facts(ct, now_dt, known_actors=known_actors),
    )
    return facts


def actors_in(facts: list[Fact]) -> set[str]:
    seen: set[str] = set()
    for f in facts:
        seen |= set(f.detail.get("actors", []))
    return seen


class CannedNarrator:
    """Returns a previously-approved body verbatim, so a frozen day reproduces
    exactly while the deterministic detect/threads stages replay around it. Carries
    the original token count forward so a frozen day keeps its real generation cost
    (a canned day makes no LLM call of its own)."""

    name = "canned"

    def __init__(self, body: str, tokens: int | None = None):
        self.body = body
        self.last_usage: dict = (
            {"input_tokens": tokens, "output_tokens": 0} if tokens else {}
        )

    def generate(self, **_) -> str:
        return self.body


def _load_stored(root: str) -> dict[str, dict]:
    """Load {date: {body, tokens}} for frozen replay."""
    import glob
    import json as _json

    out: dict[str, dict] = {}
    for f in glob.glob(os.path.join(root, "entries", "*.json")):
        d = _json.load(open(f))
        out[d["date"]] = {"body": d["body"], "tokens": d.get("tokens")}
    return out


def _parse_args() -> tuple[int, "_dt.datetime", set[str]]:
    days, end, regen = 7, None, set()
    for a in sys.argv[1:]:
        if a.isdigit():
            days = int(a)
        elif a.startswith("--end="):
            end = _dt.datetime.combine(
                _dt.date.fromisoformat(a.split("=", 1)[1]),
                _dt.time(23, 59, 59),
                tzinfo=_dt.timezone.utc,
            )
        elif a.startswith("--regen="):
            regen = {s for s in a.split("=", 1)[1].split(",") if s}
    return days, end or _dt.datetime.now(_dt.timezone.utc), regen


def main() -> None:
    days, today, regen = _parse_args()
    # freeze mode: reuse approved bodies for days NOT in --regen (loaded before we
    # clear the store). Empty regen set = regenerate everything.
    frozen = _load_stored(ROOT) if regen else {}

    config = Config.from_env()
    config.enable_cost = False  # see module docstring

    sess = aws.session()
    region = sess.region_name
    try:
        ident = sess.client("sts").get_caller_identity()
        who = f"{ident['Account']} ({ident['Arn'].split('/')[-1]})"
    except Exception as e:
        print(f"Could not verify identity: {e}")
        return

    print(f"Backfill — account {who}, region {region}, profile "
          f"{os.environ.get('DIARY_AWS_PROFILE')}, last {days} days\n")

    cw = sess.client("cloudwatch")
    ct = sess.client("cloudtrail")

    specs = _safe("discover Lambda metrics", lambda: discover_lambda_specs(cw))
    if specs:
        print(f"Watching {len(specs)} Lambda function(s): "
              f"{', '.join(s.dimensions['FunctionName'] for s in specs)}\n")
    else:
        print("No Lambda Duration metrics found in this region "
              "(metric anomalies will be empty; alarms + deploys still scanned).\n")

    if regen:
        print(f"Freeze mode: regenerating {sorted(regen)} with Nova; "
              f"reusing approved bodies for the rest.\n")

    if os.path.isdir(ROOT):
        shutil.rmtree(ROOT)
    store = LocalStore(ROOT)
    narrator = NovaNarrator()

    for offset in range(days - 1, -1, -1):
        day = (today - _dt.timedelta(days=offset)).date()
        day_str = day.isoformat()
        now_dt = today if offset == 0 else _dt.datetime.combine(
            day, _dt.time(23, 59, 59), tzinfo=_dt.timezone.utc
        )

        # seed novelty from principals seen on PRIOR days, then record today's.
        known = store.load_known_actors()
        facts = build_day_facts(cw, ct, specs, now_dt, known)
        store.save_known_actors(known | actors_in(facts))
        kinds: dict[str, int] = {}
        for f in facts:
            kinds[f.kind] = kinds.get(f.kind, 0) + 1
        sheet = ", ".join(f"{k}×{v}" for k, v in kinds.items()) or "nothing"

        # freeze: a day not slated for regen reuses its approved body verbatim,
        # carrying its original token count forward so its cost is preserved.
        is_frozen = bool(regen) and day_str not in regen and day_str in frozen
        backend = (
            CannedNarrator(frozen[day_str]["body"], frozen[day_str]["tokens"])
            if is_frozen
            else narrator
        )

        result = run(
            facts,
            store=store,
            config=config,
            narrator_backend=backend,
            now=day,
            delivery=None,
            diarybook_enabled=False,
        )
        e = result.entry

        tag = "  [frozen]" if is_frozen else ("  [regen]" if regen else "")
        print("=" * 64)
        print(f"{day}   fact sheet: {sheet}  →  selected {len(result.selected)}"
              f"{tag}{'  [QUIET]' if e.quiet else ''}"
              f"{'  [fallback]' if e.used_fallback else ''}")
        print("-" * 64)
        print(e.body)
        print()

    page = diarybook.write_local(store.recent_entries(days), os.path.join(ROOT, "diary-book.html"))
    print("=" * 64)
    print(f"Diary-book page: {page}")


if __name__ == "__main__":
    main()
