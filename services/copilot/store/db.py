from __future__ import annotations

from contextlib import asynccontextmanager
from functools import lru_cache
from typing import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from .. import config


@lru_cache(maxsize=1)
def engine() -> AsyncEngine:
    """Runtime engine. Connects as copilot_app, which has no BYPASSRLS and cannot create tables."""
    return create_async_engine(
        config.database_url(),
        pool_size=config.env_int("DB_POOL_SIZE", 5),
        max_overflow=5,
        pool_pre_ping=True,
        connect_args={"options": "-c statement_timeout=5000"},
    )


@asynccontextmanager
async def user_tx(user_id: UUID | str) -> AsyncIterator[AsyncConnection]:
    """One transaction that can see and write only this user's rows."""
    async with engine().begin() as conn:
        await conn.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(UUID(str(user_id)))})
        yield conn


@asynccontextmanager
async def system_tx() -> AsyncIterator[AsyncConnection]:
    """One transaction with no user. Row-level security hides every user-scoped row; only the platform
    tables without a policy (accounts, tokens, outbox, processed jobs, dead letters, prompts) are usable."""
    async with engine().begin() as conn:
        yield conn
