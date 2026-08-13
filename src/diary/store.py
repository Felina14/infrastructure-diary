"""State persistence behind one interface.

Two implementations:
  - LocalStore: JSON files under a directory. The tested + offline path; also how
    the diary-book screenshots for the article get produced from backfilled data.
  - DynamoStore: single-table design for the deployed Lambda.

Only entries and threads are persisted; baselines are recomputed from CloudWatch
history each run, so there is no baseline state to keep.
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional, Protocol

from .models import Entry, Thread


class Store(Protocol):
    def get_previous_entry(self) -> Optional[Entry]: ...
    def recent_entries(self, limit: int = 14) -> list[Entry]: ...
    def save_entry(self, entry: Entry) -> None: ...
    def load_threads(self) -> list[Thread]: ...
    def save_threads(self, threads: list[Thread]) -> None: ...
    # novelty state: principals seen on notable writes on PRIOR days, so a
    # recurring actor is never re-flagged "first time I've seen this".
    def load_known_actors(self) -> set[str]: ...
    def save_known_actors(self, actors: set[str]) -> None: ...


# --- Local (files) -----------------------------------------------------------
class LocalStore:
    def __init__(self, root: str):
        self.root = root
        self.entries_dir = os.path.join(root, "entries")
        self.threads_path = os.path.join(root, "threads.json")
        self.actors_path = os.path.join(root, "known_actors.json")
        os.makedirs(self.entries_dir, exist_ok=True)

    def _entry_files(self) -> list[str]:
        return sorted(
            f for f in os.listdir(self.entries_dir) if f.endswith(".json")
        )

    def get_previous_entry(self) -> Optional[Entry]:
        files = self._entry_files()
        if not files:
            return None
        with open(os.path.join(self.entries_dir, files[-1])) as fh:
            return Entry.from_dict(json.load(fh))

    def recent_entries(self, limit: int = 14) -> list[Entry]:
        out: list[Entry] = []
        for f in self._entry_files()[-limit:]:
            with open(os.path.join(self.entries_dir, f)) as fh:
                out.append(Entry.from_dict(json.load(fh)))
        return out

    def save_entry(self, entry: Entry) -> None:
        path = os.path.join(self.entries_dir, f"{entry.date}.json")
        with open(path, "w") as fh:
            json.dump(entry.to_dict(), fh, indent=2)

    def load_threads(self) -> list[Thread]:
        if not os.path.exists(self.threads_path):
            return []
        with open(self.threads_path) as fh:
            return [Thread.from_dict(d) for d in json.load(fh)]

    def save_threads(self, threads: list[Thread]) -> None:
        with open(self.threads_path, "w") as fh:
            json.dump([t.to_dict() for t in threads], fh, indent=2)

    def load_known_actors(self) -> set[str]:
        if not os.path.exists(self.actors_path):
            return set()
        with open(self.actors_path) as fh:
            return set(json.load(fh))

    def save_known_actors(self, actors: set[str]) -> None:
        with open(self.actors_path, "w") as fh:
            json.dump(sorted(actors), fh, indent=2)


# --- DynamoDB (deployed) -----------------------------------------------------
class DynamoStore:
    """Single-table design.

    Entries: pk="ENTRY", sk=<date> (query desc for latest / recent).
    Threads: pk="THREAD", sk=<topic>.
    """

    def __init__(self, table: Any = None, table_name: Optional[str] = None):
        self._table = table
        self._table_name = table_name or os.environ.get("DIARY_TABLE", "")

    def _tbl(self):
        if self._table is None:
            from .aws import resource

            self._table = resource("dynamodb").Table(self._table_name)
        return self._table

    def get_previous_entry(self) -> Optional[Entry]:
        r = self.recent_entries(limit=1)
        return r[-1] if r else None

    def recent_entries(self, limit: int = 14) -> list[Entry]:
        from boto3.dynamodb.conditions import Key

        resp = self._tbl().query(
            KeyConditionExpression=Key("pk").eq("ENTRY"),
            ScanIndexForward=False,
            Limit=limit,
        )
        items = list(reversed(resp.get("Items", [])))
        return [Entry.from_dict(_denumber(i["data"])) for i in items]

    def save_entry(self, entry: Entry) -> None:
        self._tbl().put_item(
            Item={"pk": "ENTRY", "sk": entry.date, "data": _to_dynamo(entry.to_dict())}
        )

    def load_threads(self) -> list[Thread]:
        from boto3.dynamodb.conditions import Key

        resp = self._tbl().query(KeyConditionExpression=Key("pk").eq("THREAD"))
        return [Thread.from_dict(_denumber(i["data"])) for i in resp.get("Items", [])]

    def save_threads(self, threads: list[Thread]) -> None:
        tbl = self._tbl()
        # naive rewrite; small N (one account's storylines).
        for t in threads:
            tbl.put_item(
                Item={"pk": "THREAD", "sk": t.topic, "data": _to_dynamo(t.to_dict())}
            )

    def load_known_actors(self) -> set[str]:
        resp = self._tbl().get_item(Key={"pk": "STATE", "sk": "known_actors"})
        item = resp.get("Item")
        return set(item["data"]) if item else set()

    def save_known_actors(self, actors: set[str]) -> None:
        self._tbl().put_item(
            Item={"pk": "STATE", "sk": "known_actors", "data": sorted(actors)}
        )


def _to_dynamo(obj: Any) -> Any:
    """DynamoDB rejects float; store numbers as Decimal via JSON round-trip."""
    from decimal import Decimal

    return json.loads(json.dumps(obj), parse_float=Decimal, parse_int=Decimal)


def _denumber(obj: Any) -> Any:
    """Turn Decimals back into JSON-native numbers."""
    return json.loads(json.dumps(obj, default=_dec_default))


def _dec_default(o: Any):
    from decimal import Decimal

    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    raise TypeError(o)


def build_store() -> Store:
    """Factory: DynamoStore when DIARY_TABLE is set, else LocalStore."""
    if os.environ.get("DIARY_TABLE"):
        return DynamoStore()
    root = os.environ.get("DIARY_LOCAL_ROOT", os.path.join(os.getcwd(), ".diary"))
    return LocalStore(root)
