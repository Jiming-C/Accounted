"""Tests for extract/llm.py."""
from __future__ import annotations

import io
import json
from unittest.mock import patch

import pytest

from extract.llm import OllamaClient, make_client


class _FakeResponse:
    """Minimal file-like response for urllib.request.urlopen."""

    def __init__(self, data: bytes) -> None:
        self._buf = io.BytesIO(data)

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


_SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}}
_RESPONSE_BODY = json.dumps({"message": {"content": '{"a":1}'}}).encode()


def test_ollama_client_returns_content():
    """OllamaClient.complete returns the message content text."""
    captured: list[dict] = []

    def fake_urlopen(req, timeout=None):
        captured.append(json.loads(req.data))
        return _FakeResponse(_RESPONSE_BODY)

    client = OllamaClient("granite3.3:2b", host="http://localhost:11434")
    with patch("urllib.request.urlopen", fake_urlopen):
        result = client.complete("sys", "usr", _SCHEMA)

    assert result == '{"a":1}'

    body = captured[0]
    assert body["format"] == _SCHEMA
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0
    # System message must come first.
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][0]["content"] == "sys"
    assert body["messages"][1]["role"] == "user"
    assert body["messages"][1]["content"] == "usr"


def test_make_client_fallback_is_none():
    assert make_client("fallback") is None


def test_make_client_ollama_name():
    client = make_client("ollama:granite3.3:2b")
    assert client is not None
    assert client.name == "ollama:granite3.3:2b"


def test_make_client_unknown_raises():
    with pytest.raises(ValueError):
        make_client("x")


# ---------------------------------------------------------------------------
# WatsonxClient tests
# ---------------------------------------------------------------------------

import io
import time as _time
import urllib.error

import pytest

from extract.llm import QuotaExceeded, WatsonxClient, make_client, load_env

_SCHEMA2 = {"type": "object", "properties": {"a": {"type": "integer"}}}

_TOKEN_BODY = json.dumps({"access_token": "tok123", "expires_in": 3600}).encode()
_CHAT_BODY = json.dumps(
    {"choices": [{"message": {"content": '{"a":1}'}}], "usage": {"total_tokens": 67}}
).encode()


class _FakeResponse2:
    def __init__(self, data: bytes) -> None:
        self._buf = io.BytesIO(data)

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def _make_urlopen(iam_calls: list, chat_calls: list):
    """Return a fake urlopen that dispatches on URL."""
    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req.get_full_url()
        if "iam.cloud.ibm.com" in url:
            iam_calls.append(req)
            return _FakeResponse2(_TOKEN_BODY)
        else:
            chat_calls.append(req)
            return _FakeResponse2(_CHAT_BODY)
    return fake_urlopen


def test_watsonx_complete_returns_content(monkeypatch):
    """complete() returns the content string and sets tokens_used."""
    iam_calls: list = []
    chat_calls: list = []

    monkeypatch.setattr("urllib.request.urlopen", _make_urlopen(iam_calls, chat_calls))

    client = WatsonxClient(
        "ibm/granite-4-h-small",
        url="https://x",
        project_id="p",
        apikey="k",
    )
    result = client.complete("sys", "usr", _SCHEMA2)

    assert result == '{"a":1}'
    assert client.tokens_used == 67

    # Verify chat body
    body = json.loads(chat_calls[0].data)
    assert body["model_id"] == "ibm/granite-4-h-small"
    assert body["project_id"] == "p"
    assert body["temperature"] == 0
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == _SCHEMA2

    # Verify Authorization header
    assert chat_calls[0].get_header("Authorization") == "Bearer tok123"


def test_watsonx_token_cached_across_calls(monkeypatch):
    """Two complete() calls only request the IAM token once."""
    iam_calls: list = []
    chat_calls: list = []

    monkeypatch.setattr("urllib.request.urlopen", _make_urlopen(iam_calls, chat_calls))

    client = WatsonxClient(
        "ibm/granite-4-h-small",
        url="https://x",
        project_id="p",
        apikey="k",
    )
    client.complete("sys", "usr", _SCHEMA2)
    client.complete("sys", "usr", _SCHEMA2)

    assert len(iam_calls) == 1
    assert len(chat_calls) == 2


def test_watsonx_429_then_success(monkeypatch):
    """A 429 on the first attempt, then success on the second, returns content."""
    iam_calls: list = []
    chat_calls: list = []
    attempt = [0]

    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req.get_full_url()
        if "iam.cloud.ibm.com" in url:
            iam_calls.append(req)
            return _FakeResponse2(_TOKEN_BODY)
        chat_calls.append(req)
        attempt[0] += 1
        if attempt[0] == 1:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(b"rate limited"))
        return _FakeResponse2(_CHAT_BODY)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("time.sleep", lambda s: None)

    client = WatsonxClient(
        "ibm/granite-4-h-small",
        url="https://x",
        project_id="p",
        apikey="k",
    )
    result = client.complete("sys", "usr", _SCHEMA2)
    assert result == '{"a":1}'


def test_watsonx_missing_apikey_raises(monkeypatch, tmp_path):
    """Missing apikey raises ValueError naming WATSONX_APIKEY."""
    monkeypatch.delenv("WATSONX_APIKEY", raising=False)
    monkeypatch.delenv("WATSONX_URL", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)
    # Pass a nonexistent .env path so the real .env is never read
    nonexistent = tmp_path / "no.env"

    # Patch load_env in llm module to use the nonexistent path
    import extract.llm as llm_mod
    original_load_env = llm_mod.load_env
    monkeypatch.setattr(llm_mod, "load_env", lambda path=None: original_load_env(nonexistent))

    with pytest.raises(ValueError, match="WATSONX_APIKEY"):
        WatsonxClient("ibm/granite-4-h-small", url="https://x", project_id="p")


def test_make_client_watsonx_name(monkeypatch):
    """make_client('watsonx:ibm/granite-4-h-small').name == 'watsonx:ibm/granite-4-h-small'."""
    monkeypatch.setenv("WATSONX_URL", "https://x")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "p")
    monkeypatch.setenv("WATSONX_APIKEY", "k")

    client = make_client("watsonx:ibm/granite-4-h-small")
    assert client is not None
    assert client.name == "watsonx:ibm/granite-4-h-small"


def test_watsonx_403_quota_raises_quota_exceeded(monkeypatch):
    """HTTP 403 with token_quota_reached body raises QuotaExceeded."""
    _QUOTA_BODY = json.dumps({"errors": [{"code": "token_quota_reached"}]}).encode()

    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req.get_full_url()
        if "iam.cloud.ibm.com" in url:
            return _FakeResponse2(_TOKEN_BODY)
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO(_QUOTA_BODY))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    client = WatsonxClient(
        "ibm/granite-4-h-small",
        url="https://x",
        project_id="p",
        apikey="k",
    )
    with pytest.raises(QuotaExceeded, match="token_quota_reached"):
        client.complete("sys", "usr", _SCHEMA2)
