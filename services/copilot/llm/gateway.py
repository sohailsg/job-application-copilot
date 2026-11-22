"""LLM gateway (FRD 6.2, FR-AGENT-001 to 007).

chat(): consent check for cloud routes, primary route, one retry on a transient failure, JSON-schema
validation with one repair retry, then the next permitted route. When no route is left the task is
queued (LlmQueued), which the worker turns into a job retry with backoff.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import asyncio
import jsonschema

from .. import telemetry
from .gate import INTERACTIVE, GpuGate
from .prompts import Prompt
from .providers import Provider, RouteError

EMBED_PREFIX = {"query": "search_query: ", "document": "search_document: "}


class LlmQueued(Exception):
    """Every permitted route failed. The caller keeps the task and tries again later."""


class BudgetExceeded(Exception):
    """The prompt does not fit the task's input budget. The caller must drop lower-ranked context."""


def estimate_tokens(text: str) -> int:
    return (len(text) + 2) // 3


def fit_to_budget(parts: list[str], budget_tokens: int) -> tuple[list[str], int]:
    """Keep parts in rank order (most relevant first) until the budget is used. Returns kept parts and the
    number dropped (FR-AGENT-005: truncate by relevance rank, not by position)."""
    kept, used = [], 0
    for part in parts:
        cost = estimate_tokens(part)
        if used + cost > budget_tokens:
            break
        kept.append(part)
        used += cost
    return kept, len(parts) - len(kept)


@dataclass
class Breaker:
    """Per-route circuit breaker (TDD 6.2 layer 7): opens after 5 failures in 60 s, for 30 s, then one probe."""
    threshold: int = 5
    window: float = 60.0
    open_for: float = 30.0
    failures: list[float] = field(default_factory=list)
    opened_at: float | None = None
    clock: Callable[[], float] = time.monotonic

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if self.clock() - self.opened_at >= self.open_for:
            self.opened_at = self.clock() - self.open_for + 1e-9  # half-open: the next failure re-opens at once
            return True
        return False

    def success(self) -> None:
        self.failures.clear()
        self.opened_at = None

    def failure(self) -> None:
        now = self.clock()
        if self.opened_at is not None:
            self.opened_at = now
            return
        self.failures = [t for t in self.failures if now - t < self.window] + [now]
        if len(self.failures) >= self.threshold:
            self.opened_at = now


ConsentCheck = Callable[[Any, str], Awaitable[bool]]
LogSink = Callable[[dict], Any]


async def _no_consent(user_id: Any, consent_type: str) -> bool:
    return False


class Gateway:
    def __init__(self, routes: dict, providers: dict[str, Provider], gate: GpuGate, *,
                 cloud_enabled: bool = False, consent: ConsentCheck = _no_consent,
                 log: LogSink = telemetry.log_event, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self.routes, self.providers, self.gate = routes, providers, gate
        self.cloud_enabled, self.consent, self.log, self.sleep = cloud_enabled, consent, log, sleep
        self.breakers: dict[str, Breaker] = {}

    # -- routing -----------------------------------------------------------------------------------------
    def _route_list(self, model_class: str) -> list[str]:
        cfg = self.routes["models"][model_class]
        return [cfg["primary"], *cfg.get("fallback", [])]

    async def _permitted(self, route: str, user_id: Any) -> str | None:
        """Return None if the route may be called, otherwise the reason it is skipped."""
        provider = route.split(":", 1)[0]
        cfg = self.routes["providers"].get(provider)
        if cfg is None or provider not in self.providers:
            return "unknown_provider"
        if cfg.get("data_class") == "cloud":
            if not self.cloud_enabled:
                return "cloud_disabled"
            if not await self.consent(user_id, self.routes["policy"]["cloud_requires_consent"]):
                return "no_cloud_consent"
        if not self.breakers.setdefault(route, Breaker()).allow():
            return "circuit_open"
        return None

    def _is_local(self, route: str) -> bool:
        return self.routes["providers"][route.split(":", 1)[0]].get("data_class") == "local"

    async def _call(self, route: str, priority: int, fn: Callable[[Provider, str], Awaitable[Any]]) -> Any:
        provider_name, model = route.split(":", 1)
        provider = self.providers[provider_name]
        attempts = 1 + int(self.routes["gateway"].get("retry", {}).get("attempts", 0))
        backoff = float(self.routes["gateway"].get("retry", {}).get("backoff_seconds", 2))
        for attempt in range(attempts):
            try:
                if self._is_local(route):
                    async with self.gate.slot(priority):
                        result = await fn(provider, model)
                else:
                    result = await fn(provider, model)
                self.breakers[route].success()
                return result
            except RouteError:
                self.breakers[route].failure()
                if attempt + 1 == attempts:
                    raise
                await self.sleep(backoff)

    def _emit(self, **event: Any) -> None:
        self.log(event)

    # -- chat --------------------------------------------------------------------------------------------
    async def chat(self, task: str, system: str, user: str, schema: dict, *, user_id: Any,
                   trace_id: str | None = None, priority: int = INTERACTIVE, prompt: Prompt | None = None) -> dict:
        task_cfg = self.routes["tasks"][task]
        trace_id = trace_id or uuid.uuid4().hex
        base = {"trace_id": trace_id, "user_hash": telemetry.user_hash(user_id), "task_id": task,
                "prompt": prompt.ref() if prompt else None, "cache_hit": False}
        if estimate_tokens(system) + estimate_tokens(user) > task_cfg["max_input_tokens"]:
            self._emit(**base, route="none", model_id=None, latency_ms=0, validation="failed",
                       error_code="input_budget_exceeded")
            raise BudgetExceeded(f"{task}: prompt exceeds {task_cfg['max_input_tokens']} input tokens")

        timeout = float(task_cfg.get("timeout_seconds", self.routes["gateway"]["request_timeout_seconds"]))
        repairs = int(self.routes["gateway"].get("json_repair_retries", 1))
        for route in self._route_list(task_cfg["model"]):
            skip = await self._permitted(route, user_id)
            if skip:
                self._emit(**base, route=route, model_id=None, latency_ms=0, validation="failed", error_code=skip)
                continue
            messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            for attempt in range(1 + repairs):
                started = time.monotonic()
                event = {**base, "route": route, "model_id": route.split(":", 1)[1]}
                try:
                    result = await self._call(route, priority, lambda p, m: p.chat(
                        m, messages, schema, task_cfg["max_output_tokens"], timeout))
                except RouteError as error:
                    self._emit(**event, latency_ms=int((time.monotonic() - started) * 1000), validation="failed",
                               error_code=error.code)
                    break
                latency = int((time.monotonic() - started) * 1000)
                tokens = {"tokens_in": result.tokens_in, "tokens_out": result.tokens_out}
                problem = self._validate(result.text, schema)
                if problem is None:
                    self._emit(**event, **tokens, latency_ms=latency, validation="repaired" if attempt else "ok",
                               error_code=None)
                    return json.loads(result.text)
                self._emit(**event, **tokens, latency_ms=latency, validation="failed", error_code="schema_invalid")
                messages = messages[:2] + [
                    {"role": "assistant", "content": result.text},
                    {"role": "user", "content": "Your answer did not match the required JSON schema: "
                                                f"{problem}. Answer again with corrected JSON only."}]
        raise LlmQueued(f"{task}: no route succeeded")

    @staticmethod
    def _validate(raw: str, schema: dict) -> str | None:
        try:
            jsonschema.validate(json.loads(raw), schema)
            return None
        except json.JSONDecodeError as error:
            return f"invalid JSON ({error.msg})"
        except jsonschema.ValidationError as error:
            return error.message[:300]

    # -- embeddings --------------------------------------------------------------------------------------
    async def embed(self, texts: list[str], kind: str, *, user_id: Any, trace_id: str | None = None,
                    priority: int = INTERACTIVE, batch_size: int = 16) -> tuple[list[list[float]], str]:
        """Return vectors and the embedding model id. Vectors of different model ids must never be compared
        (FR-AGENT-004), so callers store and filter by the returned id."""
        cfg = self.routes["models"]["embedder"]
        trace_id = trace_id or uuid.uuid4().hex
        base = {"trace_id": trace_id, "user_hash": telemetry.user_hash(user_id), "task_id": f"embed_{kind}",
                "prompt": None, "cache_hit": False}
        prefixed = [EMBED_PREFIX[kind] + t for t in texts]
        for route in self._route_list("embedder"):
            skip = await self._permitted(route, user_id)
            if skip:
                self._emit(**base, route=route, model_id=None, latency_ms=0, validation="failed", error_code=skip)
                continue
            started = time.monotonic()
            vectors: list[list[float]] = []
            try:
                # One gate slot per batch, so an interactive call waits at most one batch (TDD 6.2 layer 6).
                for i in range(0, len(prefixed), batch_size):
                    chunk = prefixed[i:i + batch_size]
                    vectors += await self._call(route, priority, lambda p, m, c=chunk: p.embed(m, c, 30.0))
            except RouteError as error:
                self._emit(**base, route=route, model_id=route.split(":", 1)[1],
                           latency_ms=int((time.monotonic() - started) * 1000), validation="failed",
                           error_code=error.code)
                continue
            if any(len(v) != cfg["dimension"] for v in vectors):
                self._emit(**base, route=route, model_id=route.split(":", 1)[1],
                           latency_ms=int((time.monotonic() - started) * 1000), validation="failed",
                           error_code="embedding_dimension")
                continue
            self._emit(**base, route=route, model_id=route.split(":", 1)[1],
                       latency_ms=int((time.monotonic() - started) * 1000), validation="ok", error_code=None)
            return vectors, route
        raise LlmQueued("embed: no route succeeded")
