"""Job worker loop (TDD 6.1): two pools, idempotent handlers, retry with backoff, dead letters.

A handler is `async def run(job: Job, conn) -> dict`. It runs inside one database transaction scoped to the
job's user. The same transaction records the job key in processed_job, so a job that is delivered twice
(worker killed after commit, before completion) has its effect once and is completed with the stored result.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from sqlalchemy import text

from ..camunda import Camunda
from ..llm import LlmQueued
from ..store import system_tx, user_tx

log = logging.getLogger("copilot.worker")
BACKOFF_MS = [2000, 8000, 30000]  # FR-ORCH-004


@dataclass
class Job:
    key: str
    type: str
    variables: dict[str, Any]
    retries: int
    element_id: str
    headers: dict[str, Any]
    process_instance_key: str

    @classmethod
    def from_api(cls, raw: dict) -> "Job":
        return cls(str(raw["jobKey"]), raw["type"], raw.get("variables") or {}, int(raw.get("retries", 1)),
                   raw.get("elementId", ""), raw.get("customHeaders") or {}, str(raw.get("processInstanceKey", "")))


Handler = Callable[[Job, Any], Awaitable[dict]]
HANDLERS: dict[str, tuple[str, Handler]] = {}  # job type -> (pool, handler)


def handler(job_type: str, pool: str = "io") -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        HANDLERS[job_type] = (pool, fn)
        return fn
    return register


def backoff_ms(retries_left_before: int, configured: int = 3) -> int:
    """Backoff before the next attempt: 2 s after the first failure, then 8 s, then 30 s."""
    attempt = max(0, configured - retries_left_before)
    return BACKOFF_MS[min(attempt, len(BACKOFF_MS) - 1)]


async def run_once(job: Job, fn: Handler) -> dict:
    """Run the handler at most once per job key and return the result variables."""
    user_id = job.variables.get("user_id")
    tx = user_tx(user_id) if user_id else system_tx()
    async with tx as conn:
        inserted = (await conn.execute(text(
            "INSERT INTO processed_job (job_key, job_type) VALUES (:k, :t) ON CONFLICT DO NOTHING RETURNING job_key"),
            {"k": job.key, "t": job.type})).first()
        if inserted is None:
            row = (await conn.execute(text("SELECT result FROM processed_job WHERE job_key = :k"), {"k": job.key})).first()
            return (row.result if row else None) or {}
        result = await fn(job, conn) or {}
        await conn.execute(text("UPDATE processed_job SET result = CAST(:r AS jsonb) WHERE job_key = :k"),
                           {"r": json.dumps(result), "k": job.key})
        return result


async def dead_letter(job: Job, code: str, message: str) -> None:
    async with system_tx() as conn:
        await conn.execute(text(
            "INSERT INTO dead_letter (user_id, source, task_ref, error_code, error_message) "
            "VALUES (CAST(:u AS uuid), 'worker', :ref, :code, :msg)"),
            {"u": job.variables.get("user_id"), "ref": f"{job.type}:{job.key}:{job.element_id}", "code": code,
             "msg": message[:500]})


async def execute(camunda: Camunda, job: Job, fn: Handler) -> None:
    try:
        result = await run_once(job, fn)
    except Exception as error:  # noqa: BLE001 - every failure becomes a job failure the engine can retry
        code = "llm_queued" if isinstance(error, LlmQueued) else type(error).__name__
        retries = max(0, job.retries - 1)
        log.warning("job %s %s failed (%s), %d retries left: %s", job.type, job.key, code, retries, error)
        if retries == 0:
            try:
                await dead_letter(job, code, str(error))
            except Exception:  # noqa: BLE001
                log.exception("dead letter not written for job %s", job.key)
        try:
            await camunda.fail(job.key, retries, backoff_ms(job.retries), f"{code}: {error}")
        except Exception:  # noqa: BLE001 - the job lock expires and the engine hands the job out again
            log.exception("could not report failure of job %s", job.key)
        return
    try:
        await camunda.complete(job.key, result)
    except Exception:  # noqa: BLE001 - redelivery after the lock expires completes it from processed_job
        log.exception("could not complete job %s", job.key)


async def poll_io(camunda: Camunda, job_type: str, fn: Handler, slots: asyncio.Semaphore, worker: str,
                  max_jobs: int, job_timeout_ms: int, long_poll_ms: int) -> None:
    async def guarded(job: Job) -> None:
        async with slots:
            await execute(camunda, job, fn)

    tasks: set[asyncio.Task] = set()
    while True:
        try:
            jobs = await camunda.activate(job_type, worker, max_jobs, job_timeout_ms, long_poll_ms)
        except Exception as error:  # noqa: BLE001
            log.warning("activation of %s failed: %s", job_type, error)
            await asyncio.sleep(5)
            continue
        for raw in jobs:
            task = asyncio.create_task(guarded(Job.from_api(raw)))
            tasks.add(task)
            task.add_done_callback(tasks.discard)


async def poll_gpu(camunda: Camunda, handlers: dict[str, Handler], size: int, worker: str,
                   job_timeout_ms: int) -> None:
    """Take a GPU job only when a slot is free, so waiting jobs stay in the engine and their lock does not
    run down in memory (TDD 6.2 layer 3). Job types are polled in turn with a short request timeout."""
    slots = asyncio.Semaphore(size)

    async def guarded(job: Job, fn: Handler) -> None:
        try:
            await execute(camunda, job, fn)
        finally:
            slots.release()

    tasks: set[asyncio.Task] = set()
    while True:
        await slots.acquire()
        took = False
        for job_type, fn in handlers.items():
            try:
                jobs = await camunda.activate(job_type, worker, 1, job_timeout_ms, -1)  # negative: no long polling
            except Exception as error:  # noqa: BLE001
                log.warning("activation of %s failed: %s", job_type, error)
                await asyncio.sleep(5)
                continue
            if jobs:
                task = asyncio.create_task(guarded(Job.from_api(jobs[0]), fn))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
                took = True
                break
        if not took:
            slots.release()
            await asyncio.sleep(0.5)
