"""LLM gateway package. The only package allowed to call a model host (FR-AGENT-001)."""
from __future__ import annotations

from functools import lru_cache

from sqlalchemy import text

from .. import config, telemetry
from .gate import BATCH, INTERACTIVE, GpuGate
from .gateway import BudgetExceeded, Gateway, LlmQueued, estimate_tokens, fit_to_budget
from .prompts import Prompt, PromptRegistry, wrap_data
from .providers import build_providers

__all__ = ["BATCH", "INTERACTIVE", "BudgetExceeded", "Gateway", "GpuGate", "LlmQueued", "Prompt",
           "PromptRegistry", "estimate_tokens", "fit_to_budget", "get_gateway", "get_prompts", "wrap_data"]


async def has_consent(user_id, consent_type: str) -> bool:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        row = (await conn.execute(text(
            "SELECT 1 FROM consent_record WHERE consent_type = :t AND revoked_at IS NULL LIMIT 1"),
            {"t": consent_type})).first()
    return row is not None


def _log(event: dict) -> None:
    import asyncio
    record = telemetry.log_event(event)
    try:
        asyncio.get_running_loop().create_task(telemetry.record_llm_call(record))
    except RuntimeError:
        pass


@lru_cache(maxsize=1)
def get_gateway() -> Gateway:
    routes = config.load_yaml(config.env("LLM_ROUTES_FILE", "/app/config/llm_routes.yaml"))
    return Gateway(routes, build_providers(routes), GpuGate(config.env_int("GPU_SEMAPHORE_SIZE", 1)),
                   cloud_enabled=config.env("LLM_CLOUD_ENABLED", "false").lower() == "true",
                   consent=has_consent, log=_log)


@lru_cache(maxsize=1)
def get_prompts() -> PromptRegistry:
    return PromptRegistry(config.env("PROMPTS_DIR", "/app/prompts"))
