"""Save a confirmed profile: one profile_item per evidence line (bullet or skill), each embedded once with the
configured model (FR-AGENT-004). Used by the save-profile worker (next step) and by the seed command."""
from __future__ import annotations

import json

from sqlalchemy import text

from ..llm import get_gateway
from ..llm.gate import BATCH


async def save_profile(conn, user_id, lines: list[dict], years_experience: float, trace_id: str) -> int:
    """lines: [{"kind": "bullet"|"skill", "title": str, "text": str}]. Returns the new profile version."""
    version = (await conn.execute(text("SELECT coalesce(max(profile_version), 0) + 1 AS v FROM candidate_profile"))).one().v
    vectors, model_id = await get_gateway().embed([l["text"] for l in lines], "document", user_id=user_id,
                                                  trace_id=trace_id, priority=BATCH)
    await conn.execute(text("INSERT INTO candidate_profile (user_id, profile_version, status) "
                            "VALUES (CAST(:u AS uuid), :v, 'confirmed')"), {"u": str(user_id), "v": version})
    await conn.execute(text(
        "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, data) "
        "VALUES (CAST(:u AS uuid), :v, 'meta', true, CAST(:d AS jsonb))"),
        {"u": str(user_id), "v": version, "d": json.dumps({"years_experience": years_experience})})
    for line, vector in zip(lines, vectors):
        item = (await conn.execute(text(
            "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, data) "
            "VALUES (CAST(:u AS uuid), :v, :t, true, CAST(:d AS jsonb)) RETURNING item_id"),
            {"u": str(user_id), "v": version, "t": line["kind"],
             "d": json.dumps({"text": line["text"], "title": line.get("title")})})).one()
        await conn.execute(text(
            "INSERT INTO profile_item_embedding (item_id, user_id, embedding, embedding_model_id) "
            "VALUES (:i, CAST(:u AS uuid), CAST(:v AS vector), :m)"),
            {"i": item.item_id, "u": str(user_id), "v": "[" + ",".join(f"{x:.7f}" for x in vector) + "]", "m": model_id})
    return version
