"""Transactional outbox (FR-ORCH-003). A request writes its rows and an outbox row in one transaction;
this dispatcher publishes the row to the engine afterwards. The outbox id is the message id, so the engine
drops a second publish of the same row."""
from __future__ import annotations

import asyncio
import json
import logging

from sqlalchemy import text

from ..camunda import Camunda
from ..store import system_tx

log = logging.getLogger("copilot.outbox")


async def enqueue_message(conn, user_id, name: str, correlation_key: str, variables: dict) -> None:
    """Call inside the transaction that makes the change the message announces. Variables hold IDs only."""
    await conn.execute(text(
        "INSERT INTO outbox (user_id, kind, payload) VALUES (CAST(:u AS uuid), 'camunda_message', CAST(:p AS jsonb))"),
        {"u": str(user_id), "p": json.dumps({"name": name, "correlationKey": correlation_key,
                                             "variables": variables})})


async def enqueue_instance(conn, user_id, process_id: str, variables: dict) -> None:
    """Start a process instance after this transaction commits (ToBe3b has a plain start event)."""
    await conn.execute(text(
        "INSERT INTO outbox (user_id, kind, payload) VALUES (CAST(:u AS uuid), 'camunda_instance', CAST(:p AS jsonb))"),
        {"u": str(user_id), "p": json.dumps({"processDefinitionId": process_id, "variables": variables})})


async def _publish(camunda: Camunda, kind: str, payload: dict, outbox_id: str) -> None:
    if kind == "camunda_instance":
        await camunda.create_instance(payload["processDefinitionId"], payload["variables"])
    else:
        await camunda.publish_message(payload["name"], payload["correlationKey"], payload["variables"],
                                      message_id=outbox_id)


async def dispatch_batch(camunda: Camunda, limit: int = 20) -> int:
    published = 0
    async with system_tx() as conn:
        rows = (await conn.execute(text(
            "SELECT outbox_id, kind, payload FROM outbox WHERE published_at IS NULL AND attempts < 20 "
            "ORDER BY created_at LIMIT :n FOR UPDATE SKIP LOCKED"), {"n": limit})).all()
        for row in rows:
            try:
                await _publish(camunda, row.kind, row.payload, str(row.outbox_id))
            except Exception as error:  # noqa: BLE001
                await conn.execute(text("UPDATE outbox SET attempts = attempts + 1, last_error = :e WHERE outbox_id = :i"),
                                   {"e": str(error)[:300], "i": row.outbox_id})
                continue
            await conn.execute(text("UPDATE outbox SET published_at = now() WHERE outbox_id = :i"), {"i": row.outbox_id})
            published += 1
    return published


async def run(camunda: Camunda, idle_seconds: float = 1.0) -> None:
    while True:
        try:
            count = await dispatch_batch(camunda)
        except Exception:  # noqa: BLE001
            log.exception("outbox dispatch failed")
            count = 0
        if count == 0:
            await asyncio.sleep(idle_seconds)
