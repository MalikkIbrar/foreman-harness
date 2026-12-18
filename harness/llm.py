"""Optional LLM. DeepSeek (OpenAI-compatible) or Anthropic, chosen by which key is in the environment; otherwise None and
the harness uses its deterministic offline planner. Plain HTTPS calls - no SDK needed, no key in code."""
from __future__ import annotations

import json
from typing import Optional

import httpx

from harness.config import env


class LLM:
    def __init__(self, provider: str, key: str, model: str):
        self.provider, self.key, self.model, self.name = provider, key, model, f"{provider}:{model}"

    def complete(self, system: str, user: str, max_tokens: int = 900) -> str:
        if self.provider == "deepseek":
            r = httpx.post("https://api.deepseek.com/chat/completions", timeout=60, headers={"Authorization": f"Bearer {self.key}"},
                           json={"model": self.model, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=60, headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"},
                       json={"model": self.model, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        return r.json()["content"][0]["text"]

    def json(self, system: str, user: str) -> dict:
        out = self.complete(system + " Reply with JSON only.", user)
        return json.loads(out[out.index("{"): out.rindex("}") + 1])


def get_llm() -> Optional[LLM]:
    if env("DEEPSEEK_API_KEY"):
        return LLM("deepseek", env("DEEPSEEK_API_KEY"), env("LLM_MODEL", "deepseek-chat"))
    if env("ANTHROPIC_API_KEY"):
        return LLM("anthropic", env("ANTHROPIC_API_KEY"), env("LLM_MODEL", "claude-sonnet-5-5"))
    return None
