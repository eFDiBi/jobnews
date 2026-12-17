"""OpenAI-compatible fallback providers (Groq, OpenRouter) used when Gemini is unavailable."""
import json
import logging
import os
import re
import time
from types import SimpleNamespace
from typing import Any, List, Optional, Tuple

import httpx

from jobnews.config import ProviderConfig

logger = logging.getLogger(__name__)

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class ProviderError(Exception):
    """Every model of a provider failed (or the provider is unusable)."""


def _clean_json_text(text: str) -> str:
    """Remove reasoning blocks and markdown fences around a JSON payload."""
    text = _THINK_RE.sub("", text).strip()
    match = _FENCE_RE.match(text)
    if match:
        text = match.group(1).strip()
    if not text.startswith(("{", "[")):
        start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
        end = max(text.rfind("}"), text.rfind("]"))
        if start >= 0 and end > start:
            text = text[start : end + 1]
    return text


class OpenAICompatProvider:
    """Chat-completions client for one provider; walks its models in order."""

    def __init__(self, cfg: ProviderConfig, api_key: str):
        self.name = cfg.name
        self.base_url = cfg.base_url.rstrip("/")
        self.models = list(cfg.models)
        self.min_interval = cfg.min_seconds_between_calls
        self.timeout = cfg.timeout_seconds
        self._api_key = api_key
        self._last_call_ts = 0.0

    @classmethod
    def from_config(cls, cfg: ProviderConfig) -> Optional["OpenAICompatProvider"]:
        key = os.environ.get(cfg.api_key_env, "").strip()
        if not key:
            logger.warning("[Provider:%s] %s is not set; provider disabled.", cfg.name, cfg.api_key_env)
            return None
        return cls(cfg, key)

    def _post(self, payload: dict) -> httpx.Response:
        elapsed = time.monotonic() - self._last_call_ts
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_call_ts = time.monotonic()
        return httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json=payload,
            timeout=self.timeout,
        )

    def generate(
        self, system: str, prompt: str, schema: Any, temperature: Optional[float]
    ) -> Tuple[str, str]:
        """Return ``(model, json_text)``; the text is validated against ``schema`` when given."""
        system_text = system or ""
        if schema is not None:
            system_text += (
                "\n\nResponde SOLO con un objeto JSON valido (sin texto adicional ni markdown) "
                "que cumpla este JSON Schema:\n"
                + json.dumps(schema.model_json_schema(), ensure_ascii=False)
            )
        messages = []
        if system_text.strip():
            messages.append({"role": "system", "content": system_text.strip()})
        messages.append({"role": "user", "content": prompt})

        failures: List[str] = []
        for model in self.models:
            payload: dict = {"model": model, "messages": messages}
            if temperature is not None:
                payload["temperature"] = temperature
            if schema is not None:
                payload["response_format"] = {"type": "json_object"}
            try:
                resp = self._post(payload)
                if resp.status_code == 400 and "response_format" in payload:
                    payload.pop("response_format")
                    resp = self._post(payload)
            except httpx.HTTPError as exc:
                failures.append(f"{model}: {type(exc).__name__}")
                continue
            if resp.status_code in (401, 403):
                raise ProviderError(f"{self.name}: authentication rejected (HTTP {resp.status_code})")
            if resp.status_code == 402:
                raise ProviderError(f"{self.name}: credits depleted (HTTP 402)")
            if resp.status_code != 200:
                failures.append(f"{model}: HTTP {resp.status_code}")
                continue
            try:
                content = resp.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                content = None
            if not content:
                failures.append(f"{model}: empty response")
                continue
            text = _clean_json_text(content) if schema is not None else content
            if schema is not None:
                try:
                    schema.model_validate_json(text)
                except Exception:  # noqa: BLE001 - pydantic ValidationError or bad JSON
                    failures.append(f"{model}: invalid JSON for schema")
                    continue
            return model, text
        raise ProviderError(f"{self.name}: all models failed ({'; '.join(failures) or 'no models'})")


def text_response(text: str) -> Any:
    """Minimal stand-in for a genai response (call sites only read ``.text``)."""
    return SimpleNamespace(text=text)
