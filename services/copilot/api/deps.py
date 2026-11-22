"""Request dependencies: bearer authentication, rate limit, HMAC check, idempotent POST handling."""
from __future__ import annotations

import hashlib
import json
import math
from functools import lru_cache
from typing import Any, Awaitable, Callable
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .. import config
from ..store import system_tx, user_tx
from .security import TokenBucket, token_hash, verify_signature

_bucket = TokenBucket()


@lru_cache(maxsize=1)
def hmac_secret() -> str:
    return config.secret("HMAC_SECRET")


async def current_user(authorization: str | None = Header(default=None)) -> UUID:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    async with system_tx() as conn:
        row = (await conn.execute(text(
            "SELECT user_id FROM session_token WHERE token_sha256 = :h AND expires_at > now()"),
            {"h": token_hash(authorization[7:].strip())})).first()
    if row is None:
        raise HTTPException(401, "invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    return row.user_id


async def limited_user(user_id: UUID = Depends(current_user)) -> UUID:
    wait = _bucket.take(str(user_id))
    if wait > 0:
        raise HTTPException(429, "rate limit exceeded", headers={"Retry-After": str(math.ceil(wait))})
    return user_id


_read_bucket = TokenBucket(rate_per_second=3, burst=40)


async def reader_user(user_id: UUID = Depends(current_user)) -> UUID:
    """Reads (GET) have their own, looser bucket, so a client polling for a result never uses up the budget its
    next write needs. Writes keep the TDD 6.2 limit of 30 per minute."""
    wait = _read_bucket.take(str(user_id))
    if wait > 0:
        raise HTTPException(429, "rate limit exceeded", headers={"Retry-After": str(math.ceil(wait))})
    return user_id


async def signed_body(request: Request, x_signature: str | None = Header(default=None)) -> bytes:
    """For calls from n8n: the body must carry a valid HMAC-SHA256 signature made with the shared secret."""
    body = await request.body()
    if not verify_signature(hmac_secret(), body, x_signature):
        raise HTTPException(401, "invalid signature")
    return body


Effect = Callable[[Any], Awaitable[tuple[int, dict]]]


async def idempotent(user_id: UUID, key: str | None, body: bytes, effect: Effect) -> JSONResponse:
    """Run `effect` once per (user, Idempotency-Key). The key row, the effect and the stored response commit
    together, so a repeated request returns the first response and changes nothing."""
    if not key or len(key) > 200:
        raise HTTPException(400, "Idempotency-Key header is required")
    request_hash = hashlib.sha256(body).hexdigest()
    async with user_tx(user_id) as conn:
        inserted = (await conn.execute(text(
            "INSERT INTO idempotency_key (user_id, key, request_sha256) VALUES (:u, :k, :h) "
            "ON CONFLICT DO NOTHING RETURNING key"), {"u": user_id, "k": key, "h": request_hash})).first()
        if inserted is None:
            row = (await conn.execute(text(
                "SELECT request_sha256, status_code, response FROM idempotency_key WHERE key = :k"), {"k": key})).first()
            if row is None or row.status_code is None:
                raise HTTPException(409, "a request with this Idempotency-Key is in progress")
            if row.request_sha256 != request_hash:
                raise HTTPException(422, "Idempotency-Key was already used with a different request body")
            return JSONResponse(row.response, status_code=row.status_code, headers={"Idempotent-Replay": "true"})
        status, payload = await effect(conn)
        await conn.execute(text(
            "UPDATE idempotency_key SET status_code = :s, response = CAST(:r AS jsonb) WHERE key = :k"),
            {"s": status, "r": json.dumps(payload), "k": key})
    return JSONResponse(payload, status_code=status)
