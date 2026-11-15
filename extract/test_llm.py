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
