"""LLM client abstraction for extraction."""
from __future__ import annotations

import json
import os
import time
import urllib.request
import urllib.parse
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable

REPO_ROOT = Path(__file__).resolve().parents[1]


class QuotaExceeded(RuntimeError):
    """The provider refused the call because the token quota is used up."""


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


def load_env(path: Path | None = None) -> dict[str, str]:
    """KEY=VALUE lines from REPO_ROOT/.env (skip blanks and # comments). Missing file -> {}.
    os.environ values win over the file."""
    env_path = path if path is not None else REPO_ROOT / ".env"
    file_vars: dict[str, str] = {}
    try:
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    k, _, v = line.partition("=")
                    file_vars[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    result = dict(file_vars)
    result.update({k: v for k, v in os.environ.items() if k in file_vars or k.startswith("WATSONX_")})
    return result


class WatsonxClient:
    def __init__(
        self,
        model_id: str,
        url: str | None = None,
        project_id: str | None = None,
        apikey: str | None = None,
        timeout: float = 120.0,
        max_tokens: int = 1500,
    ) -> None:
        env = load_env()
        self.model_id = model_id
        self.url = url or env.get("WATSONX_URL")
        self.project_id = project_id or env.get("WATSONX_PROJECT_ID")
        self._apikey = apikey or env.get("WATSONX_APIKEY")
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.name = f"watsonx:{model_id}"
        self.tokens_used = 0
        self.calls = 0

        if not self.url:
            raise ValueError("Missing required variable: WATSONX_URL")
        if not self.project_id:
            raise ValueError("Missing required variable: WATSONX_PROJECT_ID")
        if not self._apikey:
            raise ValueError("Missing required variable: WATSONX_APIKEY")

        self._token_value: str | None = None
        self._token_expires_at: float = 0.0

    def _token(self) -> str:
        """Cache the IAM token; refresh when less than 300 s remain."""
        if self._token_value is not None and time.time() < self._token_expires_at - 300:
            return self._token_value
        data = urllib.parse.urlencode({
            "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
            "apikey": self._apikey,
        }).encode()
        req = urllib.request.Request(
            "https://iam.cloud.ibm.com/identity/token",
            data=data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            result = json.loads(resp.read())
        self._token_value = result["access_token"]
        self._token_expires_at = time.time() + result["expires_in"]
        return self._token_value

    def complete(self, system: str, user: str, schema: dict) -> str:
        """POST to watsonx chat endpoint; return raw JSON string from the model."""
        body = {
            "model_id": self.model_id,
            "project_id": self.project_id,
            "max_tokens": self.max_tokens,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "record", "schema": schema, "strict": True},
            },
        }
        url = f"{self.url}/ml/v1/text/chat?version=2024-10-08"
        delays = [2, 4, 8]
        last_exc: Exception | None = None
        for attempt in range(len(delays) + 1):
            token = self._token()
            data = json.dumps(body).encode()
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    r = json.loads(resp.read())
                content = r["choices"][0]["message"]["content"]
                self.tokens_used += r["usage"]["total_tokens"]
                self.calls += 1
                return content
            except urllib.error.HTTPError as exc:
                if exc.code in (429,) or exc.code >= 500:
                    last_exc = exc
                    if attempt < len(delays):
                        time.sleep(delays[attempt])
                        continue
                    body_text = exc.read().decode(errors="replace")
                    raise RuntimeError(
                        f"watsonx HTTP {exc.code} after retries: {body_text}"
                    ) from exc
                body_text = exc.read().decode(errors="replace")
                if exc.code == 403 and "token_quota_reached" in body_text:
                    raise QuotaExceeded(
                        f"watsonx token quota reached: {body_text}"
                    ) from exc
                raise RuntimeError(f"watsonx HTTP {exc.code}: {body_text}") from exc
        raise RuntimeError("watsonx: exhausted retries") from last_exc


def make_client(spec: str) -> Client | None:
    """'ollama:<model>' -> OllamaClient; 'watsonx:<model_id>' -> WatsonxClient; 'fallback' -> None; else ValueError."""
    if spec == "fallback":
        return None
    if spec.startswith("ollama:"):
        model = spec[len("ollama:"):]
        return OllamaClient(model)
    if spec.startswith("watsonx:"):
        model_id = spec[len("watsonx:"):]
        return WatsonxClient(model_id)
    raise ValueError(f"Unknown client spec: {spec!r}")
