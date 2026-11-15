"""LLM client abstraction for extraction."""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Callable, Protocol, runtime_checkable


@runtime_checkable
class Client(Protocol):
    name: str

    def complete(self, system: str, user: str, schema: dict) -> str:
        """Return the model's raw JSON text."""
        ...


class FakeClient:
    """For tests: fn(system, user, schema) -> str. Counts calls in self.calls."""

    def __init__(
        self,
        fn: Callable[[str, str, dict], str],
        name: str = "fake",
    ) -> None:
        self.fn = fn
        self.name = name
        self.calls: list[tuple[str, str, dict]] = []

    def complete(self, system: str, user: str, schema: dict) -> str:
        self.calls.append((system, user, schema))
        return self.fn(system, user, schema)


class OllamaClient:
    def __init__(
        self,
        model: str,
        host: str | None = None,
        timeout: float = 300.0,
    ) -> None:
        self.model = model
        self.host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        self.timeout = timeout
        self.name = f"ollama:{model}"

    def complete(self, system: str, user: str, schema: dict) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": schema,
            "stream": False,
            "options": {"temperature": 0},
        }
        data = json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self.host}/api/chat",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            result = json.loads(resp.read())
        return result["message"]["content"]


class WatsonxClient:
    def __init__(self, *a, **k) -> None:
        raise NotImplementedError("watsonx client comes with #21")


def make_client(spec: str) -> Client | None:
    """'ollama:<model>' -> OllamaClient; 'fallback' -> None; else ValueError."""
    if spec == "fallback":
        return None
    if spec.startswith("ollama:"):
        model = spec[len("ollama:"):]
        return OllamaClient(model)
    raise ValueError(f"Unknown client spec: {spec!r}")
