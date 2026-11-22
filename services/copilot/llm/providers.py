"""Model hosts. This package is the only place allowed to hold a model endpoint (FR-AGENT-001)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

import httpx


class RouteError(Exception):
    """The route failed in a way that the next route may not: timeout, HTTP 429 or 5xx, connection error."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass
class ChatResult:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0


class Provider(Protocol):
    async def chat(self, model: str, messages: list[dict], schema: dict, max_output_tokens: int,
                   timeout: float) -> ChatResult: ...

    async def embed(self, model: str, texts: list[str], timeout: float) -> list[list[float]]: ...


class OllamaProvider:
    def __init__(self, cfg: dict, client: httpx.AsyncClient | None = None) -> None:
        self.cfg = cfg
        self.client = client or httpx.AsyncClient(base_url=cfg["base_url"])

    async def _post(self, path: str, body: dict, timeout: float) -> dict:
        try:
            response = await self.client.post(path, json=body, timeout=timeout)
        except httpx.TimeoutException as error:
            raise RouteError("model_timeout", f"after {timeout:.0f} s") from error
        except httpx.HTTPError as error:
            raise RouteError("model_unreachable", type(error).__name__) from error
        if response.status_code == 429 or response.status_code >= 500:
            raise RouteError(f"model_http_{response.status_code}", response.text[:200])
        if response.status_code >= 400:
            raise RouteError(f"model_http_{response.status_code}", response.text[:200])
        try:
            return response.json()
        except json.JSONDecodeError as error:
            raise RouteError("model_bad_response", "not JSON") from error

    async def chat(self, model, messages, schema, max_output_tokens, timeout) -> ChatResult:
        options = {k: v for k, v in self.cfg.get("options", {}).items() if k != "keep_alive"}
        options["num_predict"] = max_output_tokens
        body = {"model": model, "stream": False, "format": schema, "messages": messages, "options": options}
        if "keep_alive" in self.cfg.get("options", {}):
            body["keep_alive"] = self.cfg["options"]["keep_alive"]
        data = await self._post(self.cfg.get("chat_path", "/api/chat"), body, timeout)
        return ChatResult(data.get("message", {}).get("content", ""), data.get("prompt_eval_count", 0),
                          data.get("eval_count", 0))

    async def embed(self, model, texts, timeout) -> list[list[float]]:
        data = await self._post(self.cfg.get("embed_path", "/api/embed"), {"model": model, "input": texts}, timeout)
        vectors = data.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise RouteError("model_bad_response", "embedding count mismatch")
        return vectors


class UnavailableProvider:
    """Stands in for a cloud host whose adapter is not built yet. Every call fails over to the next route."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def chat(self, *args, **kwargs) -> ChatResult:
        raise RouteError("provider_not_implemented", self.name)

    async def embed(self, *args, **kwargs) -> list[list[float]]:
        raise RouteError("provider_not_implemented", self.name)


def build_providers(routes: dict) -> dict[str, Provider]:
    providers: dict[str, Provider] = {}
    for name, cfg in routes["providers"].items():
        providers[name] = OllamaProvider(cfg) if name == "ollama" else UnavailableProvider(name)
    return providers
