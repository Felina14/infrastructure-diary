"""Narrator backend — Amazon Nova on Bedrock via the Converse API.

Converse is model-agnostic (same request/response shape across Bedrock models),
so the narrator isn't wired to any one provider's native JSON. Nova accepts a
`temperature` in `inferenceConfig`, so the plan's "temp low" is honored literally
(default 0.2) — while honesty stays the validator's job, not temperature's.

Default model is a Nova inference profile (`us.amazon.nova-lite-v1:0`); override
with BEDROCK_MODEL_ID. boto3 ships in the Lambda runtime, so no dependency layer.
"""

from __future__ import annotations

import os
from typing import Any, Optional

from ..models import ScoredFact, Thread

DEFAULT_MODEL_ID = "us.amazon.nova-lite-v1:0"


class NovaNarrator:
    name = "nova"

    def __init__(
        self,
        client: Any = None,
        model_id: Optional[str] = None,
        max_tokens: int = 700,
        temperature: Optional[float] = 0.2,
        top_p: Optional[float] = 0.9,
    ):
        self._client = client  # a boto3 bedrock-runtime client; injected for tests
        self.model_id = model_id or os.environ.get("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
        self.max_tokens = int(os.environ.get("NARRATOR_MAX_TOKENS", max_tokens))
        t = os.environ.get("NARRATOR_TEMPERATURE")
        self.temperature = float(t) if t not in (None, "") else temperature
        tp = os.environ.get("NARRATOR_TOP_P")
        self.top_p = float(tp) if tp not in (None, "") else top_p
        self.last_usage: dict[str, int] = {}

    def _lazy_client(self):
        if self._client is None:
            from ..aws import client  # profile-aware (felina-mam) for local runs

            self._client = client("bedrock-runtime")
        return self._client

    def _inference_config(self) -> dict[str, Any]:
        cfg: dict[str, Any] = {"maxTokens": self.max_tokens}
        if self.temperature is not None:
            cfg["temperature"] = self.temperature
        if self.top_p is not None:
            cfg["topP"] = self.top_p
        return cfg

    def generate(
        self,
        prompt: str,
        selected: list[ScoredFact],
        open_threads: list[Thread],
        quiet: bool,
        system: str = "",
    ) -> str:
        c = self._lazy_client()
        kwargs: dict[str, Any] = {
            "modelId": self.model_id,
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": self._inference_config(),
        }
        if system:
            kwargs["system"] = [{"text": system}]

        resp = c.converse(**kwargs)

        usage = resp.get("usage", {}) or {}
        self.last_usage = {
            "input_tokens": int(usage.get("inputTokens", 0)),
            "output_tokens": int(usage.get("outputTokens", 0)),
        }
        blocks = (
            resp.get("output", {}).get("message", {}).get("content", []) or []
        )
        return "".join(b.get("text", "") for b in blocks).strip()


# Backwards-compatible alias (the Converse backend works for any Bedrock model).
BedrockConverseNarrator = NovaNarrator
