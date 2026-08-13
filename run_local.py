#!/usr/bin/env python3
"""Run the whole pipeline offline against synthetic or a scripted week of data.

    python run_local.py real            # one busy day (deterministic narrator)
    python run_local.py quiet           # the quiet-day entry
    python run_local.py planted         # the planted-events test scenario
    python run_local.py week            # backfill a week -> diary-book.html
    python run_local.py real --nova     # call Amazon Nova on Bedrock for real

By default uses LocalStore + TemplateNarrator + LocalDelivery (no AWS). Pass
`--nova` (or `--bedrock`) to invoke the real narrator against Bedrock using the
felina-mam profile — set DIARY_AWS_PROFILE=felina-mam (the default below) and a
US region so the Nova inference profile resolves.
"""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

# Default the profile so a real `--nova` run just works; an explicit env wins.
os.environ.setdefault("DIARY_AWS_PROFILE", "felina-mam")

from diary import fixtures  # noqa: E402
from diary.config import Config  # noqa: E402
from diary.delivery.delivery import LocalDelivery  # noqa: E402
from diary.diarybook import render as diarybook  # noqa: E402
from diary.narrator.bedrock import NovaNarrator  # noqa: E402
from diary.narrator.template import TemplateNarrator  # noqa: E402
from diary.pipeline import run  # noqa: E402
from diary.store import LocalStore  # noqa: E402


def _fresh_store(root: str) -> LocalStore:
    if os.path.isdir(root):
        shutil.rmtree(root)
    return LocalStore(root)


def _backend(use_nova: bool):
    if use_nova:
        print(f"[narrator] Amazon Nova via Bedrock (profile={os.environ['DIARY_AWS_PROFILE']})")
        return NovaNarrator()
    return TemplateNarrator()


def run_single(scenario: str, use_nova: bool = False) -> None:
    root = os.path.join(os.getcwd(), ".diary")
    store = _fresh_store(root)
    config = Config.from_env()
    facts = fixtures.build_scenario(scenario)
    run(
        facts,
        store=store,
        config=config,
        narrator_backend=_backend(use_nova),
        now=_dt.date.today(),
        delivery=LocalDelivery(),
    )


def run_week(use_nova: bool = False) -> None:
    """A scripted week showing open -> advance -> promise -> follow-up + a quiet day."""
    root = os.path.join(os.getcwd(), ".diary-week")
    store = _fresh_store(root)
    config = Config.from_env()
    backend = _backend(use_nova)

    # Tuesday of "three weeks ago" style: just script 7 consecutive days.
    start = _dt.date.today() - _dt.timedelta(days=6)
    script = [
        ("real", 0),      # Mon: deploy + batch runs long -> opens the batch thread
        ("batch", 1),     # Tue: batch long again -> advances; template flags "worth watching"
        ("quiet", 2),     # Wed: quiet, but the promised thread must be closed
        ("batch", 3),     # Thu: batch long a third time
        ("planted", 4),   # Fri: a real incident day
        ("quiet", 5),     # Sat: quiet
        ("quiet", 6),     # Sun: quiet
    ]
    for scenario, offset in script:
        facts = fixtures.build_scenario(scenario)
        run(
            facts,
            store=store,
            config=config,
            narrator_backend=backend,
            now=start + _dt.timedelta(days=offset),
            delivery=LocalDelivery(),
        )

    page = diarybook.write_local(
        store.recent_entries(),
        os.path.join(root, "diary-book.html"),
    )
    print(f"\nDiary-book page written to: {page}")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    flags = {a for a in sys.argv[1:] if a.startswith("-")}
    use_nova = bool({"--nova", "--bedrock"} & flags)
    arg = args[0] if args else "real"
    if arg == "week":
        run_week(use_nova=use_nova)
    else:
        run_single(arg, use_nova=use_nova)


if __name__ == "__main__":
    main()
