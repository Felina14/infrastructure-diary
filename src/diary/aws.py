"""boto3 session/client helper that honors a named profile and region.

Local runs against the real account use the `felina-mam` profile; the deployed
Lambda has no profile and picks up its execution role. Resolution order:

    DIARY_AWS_PROFILE > AWS_PROFILE > (none — use the default chain / role)
    AWS_REGION > DIARY_REGION > us-east-1

Set `DIARY_AWS_PROFILE=felina-mam` (or `AWS_PROFILE=felina-mam`) for local runs.
"""

from __future__ import annotations

import os
from typing import Any, Optional


def _profile() -> Optional[str]:
    return os.environ.get("DIARY_AWS_PROFILE") or os.environ.get("AWS_PROFILE") or None


def _region_override() -> Optional[str]:
    # An explicit env wins; otherwise defer to the profile's configured region.
    return os.environ.get("AWS_REGION") or os.environ.get("DIARY_REGION") or None


def session() -> Any:
    import boto3

    kwargs: dict[str, Any] = {}
    profile = _profile()
    if profile:
        kwargs["profile_name"] = profile
    region = _region_override()
    if region:
        kwargs["region_name"] = region

    sess = boto3.Session(**kwargs)
    # Nova's "us." inference profile needs a US region; fall back only when
    # neither the env nor the profile supplied one.
    if not sess.region_name:
        sess = boto3.Session(region_name="us-east-1", **{k: v for k, v in kwargs.items() if k != "region_name"})
    return sess


def client(name: str) -> Any:
    return session().client(name)


def resource(name: str) -> Any:
    return session().resource(name)
