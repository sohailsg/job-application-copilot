"""Job handlers registered in M1. Later milestones add one module per FRD 6.3 row and import it here."""
from __future__ import annotations

import json
from typing import Any, Awaitable, Callable

from sqlalchemy import text

from .runner import Job, handler


Hook = Callable[[Job, Any], Awaitable[dict | None]]
NOTIFY_HOOKS: dict[str, Hook] = {}  # BPMN element id -> work done before the inbox event (adds to its ref)
LEARN_HOOKS: dict[str, Hook] = {}   # BPMN element id -> learn task that does more than record one signal


def on_notify(*element_ids: str) -> Callable[[Hook], Hook]:
    def register(fn: Hook) -> Hook:
        for e in element_ids:
            NOTIFY_HOOKS[e] = fn
        return fn
    return register


def on_learn(*element_ids: str) -> Callable[[Hook], Hook]:
    def register(fn: Hook) -> Hook:
        for e in element_ids:
            LEARN_HOOKS[e] = fn
        return fn
    return register


async def add_inbox(conn, user_id, kind: str, ref: dict) -> None:
    """Hold a client-bound event for the user (FR-ORCH-006). The client reads it in order by seq."""
    await conn.execute(text("INSERT INTO inbox (user_id, kind, ref) VALUES (CAST(:u AS uuid), :k, CAST(:r AS jsonb))"),
                       {"u": str(user_id), "k": kind, "r": json.dumps(ref)})


@handler("copilot.ping", pool="io")
async def ping(job: Job, conn) -> dict:
    """Diagnostic round trip: API -> outbox -> engine -> worker -> inbox."""
    await add_inbox(conn, job.variables["user_id"], "ping", {"ping_id": job.variables["ping_id"]})
    return {"pong": True}
