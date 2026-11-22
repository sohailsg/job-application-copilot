"""GPU admission (TDD 6.2 layer 4): at most `size` local model calls at once, interactive before batch."""
from __future__ import annotations

import asyncio
import heapq
import itertools
from contextlib import asynccontextmanager

INTERACTIVE, BATCH = 0, 1


class GpuGate:
    def __init__(self, size: int) -> None:
        self._free = size
        self._waiters: list[tuple[int, int, asyncio.Future]] = []
        self._order = itertools.count()
        self._lock = asyncio.Lock()

    async def acquire(self, priority: int = INTERACTIVE) -> None:
        async with self._lock:
            if self._free > 0 and not self._waiters:
                self._free -= 1
                return
            fut = asyncio.get_running_loop().create_future()
            heapq.heappush(self._waiters, (priority, next(self._order), fut))
        try:
            await fut
        except asyncio.CancelledError:
            # Cancelled after release() handed us the slot: pass it on instead of losing it.
            if fut.done() and not fut.cancelled():
                await self.release()
            raise

    async def release(self) -> None:
        async with self._lock:
            while self._waiters:
                _, _, fut = heapq.heappop(self._waiters)
                if not fut.done():
                    fut.set_result(None)
                    return
            self._free += 1

    @asynccontextmanager
    async def slot(self, priority: int = INTERACTIVE):
        await self.acquire(priority)
        try:
            yield
        finally:
            await self.release()
