"""Fallback to external providers (Groq, OpenRouter) when the Gemini chain fails."""
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from pydantic import BaseModel

from jobnews.config import ProviderConfig
from jobnews.llm_client import GeminiBrain
from jobnews.llm_providers import OpenAICompatProvider, ProviderError


class Out(BaseModel):
    value: int


class _GeminiModels:
    def __init__(self, exc):
        self.exc = exc

    def generate_content(self, model, contents, config):
        raise self.exc


def _provider(name="p", models=("m1", "m2")):
    cfg = ProviderConfig(name=name, base_url="https://x/v1", api_key_env="K", models=list(models), min_seconds_between_calls=0)
    return OpenAICompatProvider(cfg, "key")


def _brain(gemini_exc, providers):
    brain = GeminiBrain.__new__(GeminiBrain)
    brain.cascade = ["g1"]
    brain.fallback_model = "g1"
    brain.min_interval = 0.0
    brain._last_call_ts = 0.0
    brain.client = SimpleNamespace(models=_GeminiModels(gemini_exc))
    brain.quota_errors = 0
    brain.ok_calls = 0
    brain.external_providers = tuple(providers)
    return brain


def _http(status, content=None):
    body = {"choices": [{"message": {"content": content}}]} if content is not None else {}
    return httpx.Response(status, json=body, request=httpx.Request("POST", "https://x/v1/chat/completions"))


CFG = SimpleNamespace(system_instruction="sys", response_schema=Out, temperature=0.1)


def test_billing_error_falls_back_to_provider():
    brain = _brain(Exception("402 prepayment credits"), [_provider()])
    with patch("jobnews.llm_providers.httpx.post", return_value=_http(200, '{"value": 3}')) as post:
        resp = brain._generate_with_retry("g1", "prompt", CFG)
    assert Out.model_validate_json(resp.text).value == 3
    assert post.call_args.kwargs["json"]["model"] == "m1"
    assert brain.quota_errors == 0
    assert brain.ok_calls == 1


def test_no_providers_still_raises():
    brain = _brain(Exception("402 prepayment credits"), [])
    with pytest.raises(Exception, match="402"):
        brain._generate_with_retry("g1", "prompt", CFG)


def test_non_availability_error_does_not_fall_back():
    brain = _brain(Exception("400 INVALID_ARGUMENT"), [_provider()])
    with patch("jobnews.llm_providers.httpx.post") as post:
        with pytest.raises(Exception, match="400"):
            brain._generate_with_retry("g1", "prompt", CFG)
    post.assert_not_called()


def test_invalid_schema_output_moves_to_next_model_and_strips_fences():
    responses = [_http(200, "not json"), _http(200, '```json\n{"value": 7}\n```')]
    with patch("jobnews.llm_providers.httpx.post", side_effect=responses):
        model, text = _provider().generate("s", "p", Out, None)
    assert model == "m2"
    assert Out.model_validate_json(text).value == 7


def test_auth_error_abandons_provider_and_next_provider_is_used():
    brain = _brain(Exception("429 RESOURCE_EXHAUSTED"), [_provider("a"), _provider("b")])
    responses = [_http(401), _http(200, '{"value": 1}')]
    with patch("jobnews.llm_providers.httpx.post", side_effect=responses) as post:
        resp = brain._generate_with_retry("g1", "prompt", CFG)
    assert Out.model_validate_json(resp.text).value == 1
    assert post.call_count == 2


def test_400_retries_without_response_format():
    responses = [_http(400), _http(200, '{"value": 2}')]
    with patch("jobnews.llm_providers.httpx.post", side_effect=responses) as post:
        _provider().generate("s", "p", Out, None)
    assert "response_format" not in post.call_args.kwargs["json"]


def test_all_providers_fail_raises_original_gemini_error():
    brain = _brain(Exception("402 prepayment credits"), [_provider()])
    with patch("jobnews.llm_providers.httpx.post", return_value=_http(500)):
        with pytest.raises(Exception, match="402"):
            brain._generate_with_retry("g1", "prompt", CFG)


def test_provider_raises_when_all_models_fail():
    with patch("jobnews.llm_providers.httpx.post", side_effect=httpx.ConnectError("boom")):
        with pytest.raises(ProviderError):
            _provider().generate("s", "p", Out, None)


def test_init_loads_providers_with_api_key(monkeypatch):
    """GeminiBrain.__init__ must populate external_providers; providers without a key are skipped."""
    from jobnews.config import load_config

    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    cfg = load_config()
    brain = GeminiBrain(cfg)
    assert [p.name for p in brain.external_providers] == ["groq"]
