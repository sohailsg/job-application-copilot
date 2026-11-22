"""copilot-worker entry point: job pools, outbox dispatcher and the liveness heartbeat."""
from __future__ import annotations

import asyncio
import logging
import socket
from pathlib import Path

from .. import config, telemetry
from ..camunda import Camunda
from ..llm import get_prompts
from ..store import system_tx
from . import handlers  # noqa: F401 - registers the handlers
from ..match import workers as _match_workers  # noqa: F401
from ..profile import workers as _profile_workers  # noqa: F401
from ..resume import workers as _resume_workers  # noqa: F401
from ..apply import workers as _apply_workers  # noqa: F401
from ..track import workers as _track_workers  # noqa: F401
from . import outbox
from .runner import HANDLERS, poll_gpu, poll_io

ALIVE = Path("/tmp/worker.alive")
log = logging.getLogger("copilot.worker")


async def heartbeat() -> None:
    """The Compose health check treats a file older than one minute as unhealthy."""
    while True:
        ALIVE.touch()
        await asyncio.sleep(10)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    telemetry.prune()
    async with system_tx() as conn:
        await get_prompts().sync(conn)

    camunda = Camunda()
    worker = f"copilot-worker-{socket.gethostname()}"
    job_timeout = config.env_int("WORKER_JOB_TIMEOUT_MS", 120000)
    long_poll = config.env_int("WORKER_LONG_POLL_MS", 30000)
    io_size = config.env_int("WORKER_MAX_JOBS_IO", 8)
    gpu_size = config.env_int("WORKER_MAX_JOBS_GPU", 1)

    io_slots = asyncio.Semaphore(io_size)
    tasks = [asyncio.create_task(heartbeat()), asyncio.create_task(outbox.run(camunda))]
    for job_type, (pool, fn) in HANDLERS.items():
        if pool == "io":
            tasks.append(asyncio.create_task(
                poll_io(camunda, job_type, fn, io_slots, f"{worker}-io", io_size, job_timeout, long_poll)))
    gpu_handlers = {t: fn for t, (pool, fn) in HANDLERS.items() if pool == "gpu"}
    if gpu_handlers:
        tasks.append(asyncio.create_task(poll_gpu(camunda, gpu_handlers, gpu_size, f"{worker}-gpu", job_timeout)))
    log.info("worker started: io=%s gpu=%s", [t for t, (p, _) in HANDLERS.items() if p == "io"], list(gpu_handlers))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
