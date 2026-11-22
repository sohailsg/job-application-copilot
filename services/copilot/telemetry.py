"""Local structured log (FR-LOG-001): one JSONL file per day under ${COPILOT_HOME}/logs, with redaction."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

from . import config

log = logging.getLogger("copilot")
MAX_BYTES = 50 * 1024 * 1024
MAX_AGE_DAYS = 30

_REDACTIONS = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [token]"),
    (re.compile(r"\b(?:sk|pk|key|tok)[-_][A-Za-z0-9_-]{16,}\b"), "[token]"),
    (re.compile(r"(?<![\w.])\+?\d[\d\s().-]{8,}\d(?![\w.])"), "[phone]"),
]
# Identifiers and numbers the log needs intact; values of these keys are never redacted.
_SAFE_KEYS = {"ts", "trace_id", "user_hash", "sha256", "latency_ms", "tokens_in", "tokens_out", "version"}


def redact(value: Any, key: str | None = None) -> Any:
    if key in _SAFE_KEYS:
        return value
    if isinstance(value, str):
        for pattern, replacement in _REDACTIONS:
            value = pattern.sub(replacement, value)
        return value
    if isinstance(value, dict):
        return {k: redact(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def user_hash(user_id: Any) -> str:
    return hashlib.sha256(str(user_id).encode()).hexdigest()[:16]


def _log_file(directory: Path, now: datetime) -> Path:
    base = directory / f"{now:%Y-%m-%d}.jsonl"
    part, path = 0, base
    while path.exists() and path.stat().st_size >= MAX_BYTES:
        part += 1
        path = directory / f"{now:%Y-%m-%d}.{part}.jsonl"
    return path


def prune(directory: Path | None = None) -> None:
    directory = directory or config.copilot_home() / "logs"
    cutoff = time.time() - MAX_AGE_DAYS * 86400
    for path in directory.glob("*.jsonl"):
        if path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)


def log_event(event: dict[str, Any], directory: Path | None = None) -> dict[str, Any]:
    """Append one redacted event. Never raises: a full disk must not fail the task being logged."""
    now = datetime.now(timezone.utc)
    record = redact({"ts": now.isoformat(timespec="milliseconds"), **event})
    try:
        directory = directory or config.copilot_home() / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        with _log_file(directory, now).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    except OSError as error:
        log.warning("log_event not written: %s", error)
    return record


async def record_llm_call(event: dict[str, Any]) -> None:
    """Mirror a gateway log event into llm_call_metric for the operator dashboard. Best effort."""
    from .store import system_tx
    prompt = event.get("prompt") or {}
    try:
        async with system_tx() as conn:
            await conn.execute(text(
                "INSERT INTO llm_call_metric (trace_id, user_hash, task_id, route, model_id, prompt_name, "
                "prompt_version, tokens_in, tokens_out, latency_ms, cache_hit, validation, error_code) VALUES "
                "(:trace_id, :user_hash, :task_id, :route, :model_id, :pn, :pv, :tokens_in, :tokens_out, "
                ":latency_ms, :cache_hit, :validation, :error_code)"),
                {"trace_id": event["trace_id"], "user_hash": event["user_hash"], "task_id": event["task_id"],
                 "route": event["route"], "model_id": event.get("model_id"), "pn": prompt.get("name"),
                 "pv": prompt.get("version"), "tokens_in": event.get("tokens_in", 0),
                 "tokens_out": event.get("tokens_out", 0), "latency_ms": event["latency_ms"],
                 "cache_hit": event.get("cache_hit", False), "validation": event["validation"],
                 "error_code": event.get("error_code")})
    except Exception as error:  # noqa: BLE001 - metrics must never fail a task
        log.warning("llm_call_metric not written: %s", error)
