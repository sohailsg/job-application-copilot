"""Handlers for the upper half of ToBe1: extract, build-profile, save-profile (FRD 6.3).

Flow: extract writes unconfirmed profile_item rows at staging version 0 (one per evidence line, with the source
document); build-profile adds the points that are new to the master profile as draft version n; the user edits and
confirms in the client; save-profile embeds the confirmed lines and marks the version confirmed."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import text

from .. import config
from ..llm import LlmQueued, fit_to_budget, get_gateway, get_prompts, wrap_data
from ..llm.gate import BATCH
from ..rules import merge as rm
from ..worker.runner import Job, handler
from . import structure
from .contact import extract_links, merge, parse_contact
from .parse import Rejected, clean_line, detect, extract_text, grounded

PROFILE_EXTRACTION = {
    "type": "object", "required": ["items", "skills", "years_experience"], "additionalProperties": False,
    "properties": {
        "years_experience": {"type": "number", "minimum": 0, "maximum": 60},
        "skills": {"type": "array", "maxItems": 60, "items": {"type": "string", "maxLength": 80}},
        "items": {"type": "array", "maxItems": 30, "items": {
            "type": "object", "required": ["type", "title", "bullets"], "additionalProperties": False,
            "properties": {"type": {"enum": ["experience", "project", "education"]},
                           "title": {"type": "string", "maxLength": 200},
                           "bullets": {"type": "array", "maxItems": 12, "items": {"type": "string", "maxLength": 400}}}}}}}
STAGING = 0
SECTION_TITLE = {"education": "Education", "achievement": "Achievements", "certification": "Certifications",
                 "activity": "Activities"}
INPUT_TOKENS = 2800


async def _insert_line(conn, user_id, doc_id, kind: str, data: dict) -> None:
    await conn.execute(text(
        "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, source_doc_id, data) "
        "VALUES (CAST(:u AS uuid), :v, :t, false, :d, CAST(:x AS jsonb))"),
        {"u": str(user_id), "v": STAGING, "t": kind, "d": doc_id, "x": json.dumps(data)})


@handler("copilot.extract", pool="io")
async def extract(job: Job, conn) -> dict:
    """AI_Extract: parse every received file of the batch and extract grounded profile lines. A bad file is
    marked with its reason and the rest of the batch continues (EX-01)."""
    user_id, batch_id = job.variables["user_id"], job.variables["batch_id"]
    docs = (await conn.execute(text(
        "SELECT doc_id, filename, storage_path FROM source_document "
        "WHERE batch_id = CAST(:b AS uuid) AND parse_status = 'received' ORDER BY created_at"), {"b": batch_id})).all()
    prompt = get_prompts().get("extract_profile")
    budget_chars = (INPUT_TOKENS - len(prompt.text) // 3) * 3
    for doc in docs:
        try:
            data = (Path(config.copilot_home()) / "files" / doc.storage_path).read_bytes()
            kind = detect(data, doc.filename)
            source = extract_text(data, kind)
            contact = parse_contact(source, extract_links(data, kind))
        except (Rejected, OSError) as error:
            status = f"failed:{error}" if isinstance(error, Rejected) else "failed:unreadable"
            await conn.execute(text("UPDATE source_document SET parse_status = :s WHERE doc_id = :d"),
                               {"s": status, "d": doc.doc_id})
            continue
        parsed = structure.parse_resume(source)
        if structure.enough(parsed):  # read by its headings: instant, and every line is copied from the file
            for item in parsed["items"]:
                await _insert_line(conn, user_id, doc.doc_id, "bullet", item)
            for skill in parsed["skills"]:
                await _insert_line(conn, user_id, doc.doc_id, "skill", {"text": skill, "title": "Skills"})
            await _insert_line(conn, user_id, doc.doc_id, "meta",
                               {"years_experience": parsed["years_experience"], "contact": contact})
            await conn.execute(text("UPDATE source_document SET parse_status = :s WHERE doc_id = :d"),
                               {"s": f"parsed:{len(parsed['items']) + len(parsed['skills'])}:0", "d": doc.doc_id})
            continue
        result = await get_gateway().chat("AI_Extract", prompt.text, wrap_data(source[:budget_chars]),
                                          PROFILE_EXTRACTION, user_id=user_id, trace_id=job.key, prompt=prompt,
                                          priority=BATCH)
        kept = dropped = 0
        extras = [(i["section"], i["text"]) for i in parsed["items"] if i["section"] in SECTION_TITLE]
        extra_keys = {rm.key(line) for _, line in extras}
        has_education = any(section == "education" for section, _ in extras)
        for item in result["items"]:
            if item["type"] == "education" and has_education:
                continue  # the file's own education lines are used
            for bullet in map(clean_line, item["bullets"]):
                if rm.key(bullet) in extra_keys:
                    continue  # added below under its own heading
                if bullet and grounded(bullet, source):
                    await _insert_line(conn, user_id, doc.doc_id, "bullet", {"text": bullet, "title": item["title"],
                                                                            "section": item["type"]})
                    kept += 1
                else:
                    dropped += 1
        for section, line in extras:
            await _insert_line(conn, user_id, doc.doc_id, "bullet",
                               {"text": line, "title": SECTION_TITLE[section], "section": section})
            kept += 1
        for skill in result["skills"]:
            if grounded(skill, source):
                await _insert_line(conn, user_id, doc.doc_id, "skill", {"text": skill, "title": "Skills"})
                kept += 1
            else:
                dropped += 1
        await _insert_line(conn, user_id, doc.doc_id, "meta", {"years_experience": result["years_experience"],
                                                                 "contact": contact})
        await conn.execute(text("UPDATE source_document SET parse_status = :s WHERE doc_id = :d"),
                           {"s": f"parsed:{kept}:{dropped}", "d": doc.doc_id})
    return {}


@handler("copilot.build-profile", pool="io")
async def build_profile(job: Job, conn) -> dict:
    """AI_Build: add the staging rows to the master profile. Draft version n starts as a copy of the newest
    profile; a point from the new files is added only when it does not repeat one already there."""
    user_id = job.variables["user_id"]
    select = ("SELECT item_id, item_type, source_doc_id, data FROM profile_item WHERE profile_version = :v "
              "ORDER BY created_at, item_id")
    rows = (await conn.execute(text(select), {"v": STAGING})).all()
    if not rows:
        raise ValueError("nothing was extracted from the uploaded files")
    latest = (await conn.execute(text("SELECT max(profile_version) AS v FROM candidate_profile"))).one().v
    newest = (await conn.execute(text(
        "SELECT max(profile_version) AS v FROM candidate_profile WHERE status <> 'discarded'"))).one().v
    old = [] if newest is None else (await conn.execute(text(select), {"v": newest})).all()
    version = (latest or 0) + 1
    await conn.execute(text("INSERT INTO candidate_profile (user_id, profile_version, status) "
                            "VALUES (CAST(:u AS uuid), :v, 'draft')"), {"u": str(user_id), "v": version})
    old_lines = [r for r in old if r.item_type != "meta"]
    new_lines = [r for r in rows if r.item_type != "meta"]
    bullets = [r.data["text"] for r in old_lines + new_lines if r.item_type == "bullet"]
    vectors: dict[str, list[float]] = {}
    if bullets:
        try:
            found, _ = await get_gateway().embed(bullets, "document", user_id=user_id, trace_id=job.key,
                                                 priority=BATCH)
            vectors = dict(zip(bullets, found))
        except LlmQueued:
            pass  # without embeddings, repeats are still found by their words

    def point(r) -> dict:
        return {"kind": r.item_type, "text": r.data["text"], "vector": vectors.get(r.data["text"])}

    for r in old_lines:
        await conn.execute(text(
            "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, source_doc_id, data) "
            "VALUES (CAST(:u AS uuid), :v, :t, false, :d, CAST(:x AS jsonb))"),
            {"u": str(user_id), "v": version, "t": r.item_type, "d": r.source_doc_id, "x": json.dumps(r.data)})
    pool = [r.data["text"] for r in old_lines]
    skipped, added = [], 0
    for i, same_as in rm.plan([point(r) for r in old_lines], [point(r) for r in new_lines]):
        row = new_lines[i]
        if same_as is None:
            pool.append(row.data["text"])
            added += 1
            await conn.execute(text("UPDATE profile_item SET profile_version = :v WHERE item_id = :i"),
                               {"v": version, "i": row.item_id})
        else:
            if row.item_type == "bullet" and rm.key(row.data["text"]) != rm.key(pool[same_as]):
                skipped.append({"text": row.data["text"], "same_as": pool[same_as]})
            await conn.execute(text("DELETE FROM profile_item WHERE item_id = :i"), {"i": row.item_id})
    before = next((r.data for r in old if r.item_type == "meta"), {})
    years, contacts = 0.0, [before.get("contact") or {}]  # what the user already reviewed wins
    for row in rows:
        if row.item_type == "meta":
            years = max(years, float(row.data.get("years_experience", 0)))
            contacts.append(row.data.get("contact") or {})
            await conn.execute(text("DELETE FROM profile_item WHERE item_id = :i"), {"i": row.item_id})
    if before:
        years = float(before.get("years_experience") or 0) or years
    meta = {"years_experience": years, "contact": merge(contacts),
            "merge": {"added": added, "repeats": len(new_lines) - added, "skipped": skipped[:40]}}
    await conn.execute(text(
        "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, data) "
        "VALUES (CAST(:u AS uuid), :v, 'meta', false, CAST(:d AS jsonb))"),
        {"u": str(user_id), "v": version, "d": json.dumps(meta)})
    return {"draft_id": str(version)}


@handler("copilot.save-profile", pool="io")
async def save_profile(job: Job, conn) -> dict:
    """AI_Save: embed the confirmed lines of the draft and mark the version confirmed. Safe to run twice."""
    user_id, version = job.variables["user_id"], int(job.variables["draft_id"])
    status = (await conn.execute(text("SELECT status FROM candidate_profile WHERE profile_version = :v"),
                                 {"v": version})).first()
    if status is None:
        raise LookupError(f"draft {version} not found")
    rows = (await conn.execute(text(
        "SELECT item_id, data->>'text' AS line FROM profile_item WHERE profile_version = :v AND item_type <> 'meta' "
        "AND item_id NOT IN (SELECT item_id FROM profile_item_embedding)"), {"v": version})).all()
    if rows:
        vectors, model_id = await get_gateway().embed([r.line for r in rows], "document", user_id=user_id,
                                                      trace_id=job.key, priority=BATCH)
        for row, vector in zip(rows, vectors):
            await conn.execute(text(
                "INSERT INTO profile_item_embedding (item_id, user_id, embedding, embedding_model_id) "
                "VALUES (:i, CAST(:u AS uuid), CAST(:v AS vector), :m)"),
                {"i": row.item_id, "u": str(user_id), "v": "[" + ",".join(f"{x:.7f}" for x in vector) + "]",
                 "m": model_id})
    await conn.execute(text("UPDATE profile_item SET confirmed = true WHERE profile_version = :v"), {"v": version})
    await conn.execute(text("UPDATE candidate_profile SET status = 'confirmed' WHERE profile_version = :v"), {"v": version})
    return {"profile_version": version}
