"""Minimal structural type the validator needs from a thread."""

from __future__ import annotations

from typing import Protocol


class ThreadLike(Protocol):
    title: str
    topic: str
