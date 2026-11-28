"""copilot-api: accounts, inbox, documents and profile, jobs and fit reports (this file); resumes, forms,
applications, preferences and learning (routes.py); the web app's static files at / and /app."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .. import config
from ..profile.contact import KEYS
from ..userdata import SECTIONS, section_of
from ..profile.parse import Rejected, detect, extract_text
from ..userdata import preferences, save_preferences
from ..store import system_tx, user_tx
from ..worker.outbox import enqueue_message
from .scan import ScannerUnavailable, scan
from .deps import current_user, idempotent, limited_user, reader_user, signed_body
from .security import hash_password, new_token, verify_password

app = FastAPI(title="AI Job Application Copilot", version="1.0.0", docs_url="/v1/docs", openapi_url="/v1/openapi.json")
TOKEN_DAYS = 30
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


# -- accounts ------------------------------------------------------------------------------------------------
class Credentials(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=254)
    password: str = Field(min_length=10, max_length=200)


@app.post("/v1/auth/signup", status_code=201)
async def signup(body: Credentials) -> dict:
    try:
        async with system_tx() as conn:
            row = (await conn.execute(text(
                "INSERT INTO app_user (email, password_hash) VALUES (:e, :p) RETURNING user_id"),
                {"e": body.email.lower(), "p": hash_password(body.password)})).one()
    except IntegrityError:
        raise HTTPException(409, "an account with this email already exists") from None
    return {"user_id": str(row.user_id)}


@app.post("/v1/auth/signin")
async def signin(body: Credentials) -> dict:
    async with system_tx() as conn:
        row = (await conn.execute(text("SELECT user_id, password_hash FROM app_user WHERE email = :e"),
                                  {"e": body.email.lower()})).first()
        if row is None or not verify_password(body.password, row.password_hash):
            raise HTTPException(401, "wrong email or password")
        token, digest = new_token()
        expires = datetime.now(timezone.utc) + timedelta(days=TOKEN_DAYS)
        await conn.execute(text("INSERT INTO session_token (token_sha256, user_id, expires_at) VALUES (:h, :u, :x)"),
                           {"h": digest, "u": row.user_id, "x": expires})
    return {"token": token, "expires_at": expires.isoformat(), "user_id": str(row.user_id)}


@app.get("/v1/me")
async def me(user_id: UUID = Depends(reader_user)) -> dict:
    return {"user_id": str(user_id)}


# -- inbox (FR-ORCH-006) -------------------------------------------------------------------------------------
async def _inbox_after(user_id: UUID, after: int, limit: int) -> list[dict]:
    async with user_tx(user_id) as conn:
        rows = (await conn.execute(text(
            "SELECT seq, kind, ref, created_at FROM inbox WHERE seq > :a ORDER BY seq LIMIT :n"),
            {"a": after, "n": limit})).all()
        if rows:
            await conn.execute(text("UPDATE inbox SET delivered_at = now() WHERE seq = ANY(:s) AND delivered_at IS NULL"),
                               {"s": [r.seq for r in rows]})
    return [{"seq": r.seq, "kind": r.kind, "ref": r.ref, "created_at": r.created_at.isoformat()} for r in rows]


@app.get("/v1/inbox")
async def inbox(after: int = 0, limit: int = 50, user_id: UUID = Depends(reader_user)) -> dict:
    return {"items": await _inbox_after(user_id, after, max(1, min(limit, 200)))}


@app.get("/v1/inbox/stream")
async def inbox_stream(request: Request, after: int = 0, user_id: UUID = Depends(reader_user)) -> StreamingResponse:
    async def events():
        last, idle = after, 0
        while not await request.is_disconnected():
            items = await _inbox_after(user_id, last, 50)
            for item in items:
                last = item["seq"]
                yield f"id: {item['seq']}\nevent: {item['kind']}\ndata: {json.dumps(item)}\n\n"
            if items:
                idle = 0
                continue
            idle += 1
            if idle % 7 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(2)
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# -- documents and profile (INT-01, INT-02, INT-03) ----------------------------------------------------------
SECTION_NAMES = {"experience": "Experience", "project": "Project", "education": "Education",
                 "skill_use": "Skill in use", "achievement": "Achievements", "certification": "Certifications",
                 "activity": "Activities", "other": "Other"}
MAX_UPLOAD = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
MAX_FILES = int(os.environ.get("MAX_BATCH_FILES", "10"))


@app.post("/v1/documents", status_code=202)
async def post_documents(files: list[UploadFile], idempotency_key: str | None = Header(default=None),
                         user_id: UUID = Depends(limited_user)) -> JSONResponse:
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(422, f"send 1 to {MAX_FILES} files")
    blobs = []
    for f in files:
        data = await f.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"{f.filename}: larger than {MAX_UPLOAD // 1024 // 1024} MB")
        try:
            kind = detect(data, f.filename or "")
        except Rejected as error:
            raise HTTPException(415, f"{f.filename}: {error}") from None
        try:
            threat = await scan(data)
        except ScannerUnavailable:
            raise HTTPException(503, "virus scanner unavailable, try again", headers={"Retry-After": "30"}) from None
        if threat:
            raise HTTPException(422, f"{f.filename}: rejected by the virus scan")
        blobs.append((f.filename or "file", kind, data, hashlib.sha256(data).hexdigest()))

    async def effect(conn) -> tuple[int, dict]:
        batch_id, ids = str(uuid.uuid4()), []
        for name, kind, data, digest in blobs:
            rel = f"{user_id}/{digest}"
            path = Path(config.copilot_home()) / "files" / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                tmp = path.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.replace(path)  # atomic: a half-written file is never read
            row = (await conn.execute(text(
                "INSERT INTO source_document (user_id, sha256, filename, mime, size_bytes, storage_path, batch_id) "
                "VALUES (:u, :h, :n, :m, :s, :p, CAST(:b AS uuid)) ON CONFLICT (user_id, sha256) DO UPDATE "
                "SET batch_id = CAST(:b AS uuid), parse_status = 'received' RETURNING doc_id"),
                {"u": user_id, "h": digest, "n": name[:255], "m": kind, "s": len(data), "p": rel, "b": batch_id})).one()
            ids.append(str(row.doc_id))
        await enqueue_message(conn, user_id, "Documents received", batch_id,
                              {"user_id": str(user_id), "batch_id": batch_id})
        return 202, {"batch_id": batch_id, "document_ids": ids}
    return await idempotent(user_id, idempotency_key, "".join(b[3] for b in blobs).encode(), effect)


@app.post("/v1/job-text")
async def job_text(file: UploadFile, user_id: UUID = Depends(limited_user)) -> dict:
    """Read the text of a job posting file so the user can review it before the fit check. Nothing is stored."""
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, f"the file is larger than {MAX_UPLOAD // 1024 // 1024} MB")
    try:
        kind = detect(data, file.filename or "")
        threat = await scan(data)
        if threat:
            raise HTTPException(422, "rejected by the virus scan")
        content = await asyncio.to_thread(extract_text, data, kind)
    except ScannerUnavailable:
        raise HTTPException(503, "virus scanner unavailable, try again", headers={"Retry-After": "30"}) from None
    except Rejected as error:
        reason = {"no_text_found": "no text found; a scanned image cannot be read",
                  "corrupt_file": "the file could not be opened"}.get(str(error), "use a PDF, Word or text file")
        raise HTTPException(415, reason) from None
    return {"text": content[:20000], "truncated": len(content) > 20000}


@app.get("/v1/documents")
async def list_documents(user_id: UUID = Depends(reader_user)) -> dict:
    """The resumes this user has uploaded, newest first."""
    async with user_tx(user_id) as conn:
        rows = (await conn.execute(text(
            "SELECT doc_id, filename, parse_status, created_at FROM source_document ORDER BY created_at DESC "
            "LIMIT 50"))).all()
    return {"documents": [{"doc_id": str(r.doc_id), "filename": r.filename, "status": r.parse_status,
                           "uploaded_at": r.created_at.isoformat()} for r in rows]}


@app.get("/v1/documents/{batch_id}")
async def get_batch(batch_id: UUID, user_id: UUID = Depends(reader_user)) -> dict:
    async with user_tx(user_id) as conn:
        rows = (await conn.execute(text(
            "SELECT doc_id, filename, parse_status FROM source_document WHERE batch_id = :b ORDER BY created_at"),
            {"b": batch_id})).all()
    return {"documents": [{"doc_id": str(r.doc_id), "filename": r.filename, "status": r.parse_status} for r in rows]}


@app.get("/v1/profile/draft")
async def get_draft(draft_id: int, user_id: UUID = Depends(reader_user)) -> dict:
    async with user_tx(user_id) as conn:
        head = (await conn.execute(text("SELECT status FROM candidate_profile WHERE profile_version = :v"),
                                   {"v": draft_id})).first()
        if head is None:
            raise HTTPException(404, "draft not found")
        rows = (await conn.execute(text(
            "SELECT p.item_id, p.item_type, p.data, d.filename FROM profile_item p "
            "LEFT JOIN source_document d ON d.doc_id = p.source_doc_id WHERE p.profile_version = :v "
            "ORDER BY p.created_at, p.item_id"), {"v": draft_id})).all()
    meta = next((r.data for r in rows if r.item_type == "meta"), {})
    return {"draft_id": draft_id, "status": head.status, "years_experience": meta.get("years_experience", 0),
            "contact": meta.get("contact", {}), "merge": meta.get("merge"),
            "items": [{"item_id": str(r.item_id), "kind": r.item_type, "text": r.data.get("text"),
                       "title": r.data.get("title"), "section": section_of(r.data, r.item_type),
                       "source": r.filename} for r in rows if r.item_type != "meta"]}


class ItemEdit(BaseModel):
    item_id: UUID
    text: str | None = Field(default=None, min_length=1, max_length=400)
    delete: bool = False


class NewItem(BaseModel):
    section: str = Field(pattern="^(skill|" + "|".join(SECTIONS) + ")$")
    title: str = Field(default="", max_length=200)
    text: str = Field(min_length=1, max_length=400)


class Confirm(BaseModel):
    draft_id: int
    years_experience: float | None = Field(default=None, ge=0, le=60)
    edited_items: list[ItemEdit] = Field(default_factory=list, max_length=500)
    added_items: list[NewItem] = Field(default_factory=list, max_length=100)  # points typed by the user
    contact: dict[str, str] | None = Field(default=None, max_length=8)  # reviewed contact details (keys: contact.KEYS)


@app.post("/v1/profile/confirm", status_code=202)
async def confirm_profile(request: Request, idempotency_key: str | None = Header(default=None),
                          user_id: UUID = Depends(limited_user)) -> JSONResponse:
    body = await request.body()
    item = Confirm.model_validate_json(body)

    async def effect(conn) -> tuple[int, dict]:
        head = (await conn.execute(text("SELECT status FROM candidate_profile WHERE profile_version = :v"),
                                   {"v": item.draft_id})).first()
        if head is None:
            raise HTTPException(404, "draft not found")
        if head.status != "draft":
            return 200, {"profile_version": item.draft_id, "already_confirmed": True}
        for e in item.edited_items:
            if e.delete:
                await conn.execute(text("DELETE FROM profile_item WHERE item_id = :i AND profile_version = :v "
                                        "AND item_type <> 'meta'"), {"i": e.item_id, "v": item.draft_id})
            elif e.text:
                await conn.execute(text(
                    "UPDATE profile_item SET data = jsonb_set(data, '{text}', to_jsonb(CAST(:t AS text))) "
                    "WHERE item_id = :i AND profile_version = :v AND item_type <> 'meta'"),
                    {"t": e.text, "i": e.item_id, "v": item.draft_id})
        for new in item.added_items:
            line, title = " ".join(new.text.split()), " ".join(new.title.split())
            if not line:
                continue
            if new.section == "skill":
                kind, data = "skill", {"text": line[:80], "title": "Skills"}
            else:
                if new.section == "skill_use" and title and title.lower() not in line.lower():
                    line = f"{title}: {line}"  # the skill name is part of what gets matched
                kind, data = "bullet", {"text": line[:400], "section": new.section,
                                        "title": title or SECTION_NAMES[new.section]}
            await conn.execute(text(
                "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, data) "
                "VALUES (:u, :v, :t, false, CAST(:d AS jsonb))"),
                {"u": user_id, "v": item.draft_id, "t": kind, "d": json.dumps(data)})
        if item.years_experience is not None:
            await conn.execute(text(
                "UPDATE profile_item SET data = jsonb_set(data, '{years_experience}', to_jsonb(CAST(:y AS float))) "
                "WHERE profile_version = :v AND item_type = 'meta'"), {"y": item.years_experience, "v": item.draft_id})
        if item.contact is not None:
            clean = {k: " ".join(v.split())[:300] for k, v in item.contact.items() if k in KEYS}
            await conn.execute(text(
                "UPDATE profile_item SET data = jsonb_set(data, '{contact}', CAST(:c AS jsonb)) "
                "WHERE profile_version = :v AND item_type = 'meta'"), {"c": json.dumps(clean), "v": item.draft_id})
            prefs = await preferences(conn)
            prefs["contact"] = {**prefs["contact"], **{k: v for k, v in clean.items() if v and k != "notice_period"}}
            if clean.get("notice_period"):
                prefs["notice_period"] = clean["notice_period"]
            await save_preferences(conn, user_id, prefs)
        await enqueue_message(conn, user_id, "Profile confirmed", str(item.draft_id),
                              {"user_id": str(user_id), "draft_id": str(item.draft_id)})
        return 202, {"profile_version": item.draft_id}
    return await idempotent(user_id, idempotency_key, body, effect)


@app.post("/v1/profile/edit", status_code=201)
async def edit_profile(request: Request, idempotency_key: str | None = Header(default=None),
                       user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """Change a confirmed profile: copy its lines into a new draft. The confirmed version stays in use for matching
    until the new draft is confirmed. An open draft is returned instead of starting a second one."""
    async def effect(conn) -> tuple[int, dict]:
        newest = (await conn.execute(text("SELECT profile_version, status FROM candidate_profile "
                                          "WHERE status <> 'discarded' ORDER BY profile_version DESC LIMIT 1"))).first()
        if newest is None:
            raise HTTPException(404, "no profile yet: upload a resume first")
        if newest.status == "draft":
            return 200, {"draft_id": newest.profile_version, "existing": True}
        version = (await conn.execute(text("SELECT max(profile_version) + 1 AS v FROM candidate_profile"))).one().v
        await conn.execute(text("INSERT INTO candidate_profile (user_id, profile_version, status) "
                                "VALUES (:u, :v, 'draft')"), {"u": user_id, "v": version})
        await conn.execute(text(
            "INSERT INTO profile_item (user_id, profile_version, item_type, confirmed, source_doc_id, data) "
            "SELECT user_id, :v, item_type, false, source_doc_id, data FROM profile_item WHERE profile_version = :o "
            "ORDER BY created_at"), {"v": version, "o": newest.profile_version})
        return 201, {"draft_id": version}
    return await idempotent(user_id, idempotency_key, await request.body(), effect)


@app.post("/v1/profile/discard")
async def discard_draft(draft_id: int, user_id: UUID = Depends(limited_user)) -> dict:
    """Throw away a draft that was never confirmed. The confirmed profile is untouched."""
    async with user_tx(user_id) as conn:
        head = (await conn.execute(text("SELECT status FROM candidate_profile WHERE profile_version = :v"),
                                   {"v": draft_id})).first()
        if head is None or head.status not in ("draft", "discarded"):
            raise HTTPException(409, "only an unconfirmed draft can be discarded")
        await conn.execute(text("DELETE FROM profile_item WHERE profile_version = :v"), {"v": draft_id})
        await conn.execute(text("UPDATE candidate_profile SET status = 'discarded' WHERE profile_version = :v"),
                           {"v": draft_id})
    return {"discarded": draft_id}


# -- jobs (INT-05, INT-08) -----------------------------------------------------------------------------------
class JobIn(BaseModel):
    input_type: str = Field(default="text", pattern="^text$")
    text: str = Field(min_length=20, max_length=20000)  # VAL-03
    source: str | None = Field(default=None, max_length=100)


@app.post("/v1/jobs", status_code=202)
async def post_job(request: Request, idempotency_key: str | None = Header(default=None),
                   user_id: UUID = Depends(limited_user)) -> JSONResponse:
    body = await request.body()
    item = JobIn.model_validate_json(body)

    async def effect(conn) -> tuple[int, dict]:
        digest = hashlib.sha256(item.text.strip().encode()).hexdigest()
        row = (await conn.execute(text(
            "INSERT INTO job_description (user_id, text_sha256, source, raw_text) VALUES (:u, :h, :s, :t) "
            "ON CONFLICT (user_id, text_sha256) DO NOTHING RETURNING job_id"),
            {"u": user_id, "h": digest, "s": item.source, "t": item.text.strip()})).first()
        if row is None:  # same text again: return the stored job, start nothing (FRD WF-02)
            row = (await conn.execute(text("SELECT job_id FROM job_description WHERE text_sha256 = :h"),
                                      {"h": digest})).one()
            return 200, {"job_id": str(row.job_id), "duplicate": True}
        await enqueue_message(conn, user_id, "Job description received", str(row.job_id),
                              {"user_id": str(user_id), "job_id": str(row.job_id)})
        return 202, {"job_id": str(row.job_id)}
    return await idempotent(user_id, idempotency_key, body, effect)


@app.get("/v1/jobs/{job_id}/fit")
async def get_fit(job_id: UUID, user_id: UUID = Depends(reader_user)) -> dict:
    """The stored job (text, title, requirements) and its newest fit report. `stale` is true when the profile was
    confirmed again after that report, so the client can offer a re-check."""
    async with user_tx(user_id) as conn:
        job = (await conn.execute(text("SELECT status, raw_text, extraction, created_at FROM job_description "
                                       "WHERE job_id = :j"), {"j": job_id})).first()
        if job is None:
            raise HTTPException(404, "job not found")
        fit = (await conn.execute(text(
            "SELECT report, profile_version FROM fit_report WHERE job_id = :j ORDER BY profile_version DESC LIMIT 1"),
            {"j": job_id})).first()
        current = (await conn.execute(text(
            "SELECT max(profile_version) AS v FROM candidate_profile WHERE status = 'confirmed'"))).first()
    ex = job.extraction or {}
    saved = {"title": ex.get("title"), "company": ex.get("company"), "text": job.raw_text,
             "requirements": ex.get("requirements") or [], "saved_at": job.created_at.isoformat()}
    body = {"job_id": str(job_id), "status": job.status, "job": saved, "current_profile_version": current.v if current else None}
    if fit is not None:
        body.update(fit_report=fit.report, profile_version=fit.profile_version,
                    stale=bool(current and current.v and current.v > fit.profile_version))
    return body


@app.post("/v1/jobs/{job_id}/recheck", status_code=202)
async def recheck_job(job_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                      user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """Run the fit check again for a saved job against the current confirmed profile. The earlier report is kept."""
    async def effect(conn) -> tuple[int, dict]:
        job = (await conn.execute(text("SELECT status FROM job_description WHERE job_id = :j"), {"j": job_id})).first()
        if job is None:
            raise HTTPException(404, "job not found")
        current = (await conn.execute(text(
            "SELECT max(profile_version) AS v FROM candidate_profile WHERE status = 'confirmed'"))).first()
        if current is None or current.v is None:
            raise HTTPException(409, "confirm a profile first")
        last = (await conn.execute(text("SELECT max(profile_version) AS v FROM fit_report WHERE job_id = :j"),
                                   {"j": job_id})).first()
        if last and last.v is not None and last.v >= current.v:
            return 200, {"job_id": str(job_id), "up_to_date": True}
        await conn.execute(text("UPDATE job_description SET status = 'received' WHERE job_id = :j"), {"j": job_id})
        await enqueue_message(conn, user_id, "Job description received", str(job_id),
                              {"user_id": str(user_id), "job_id": str(job_id)})
        return 202, {"job_id": str(job_id), "profile_version": current.v}
    return await idempotent(user_id, idempotency_key, await request.body(), effect)


# -- diagnostic round trip -----------------------------------------------------------------------------------
@app.post("/v1/diag/ping", status_code=202)
async def diag_ping(request: Request, idempotency_key: str | None = Header(default=None),
                    user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """API -> outbox -> engine message -> worker job -> inbox. Proves the M1 path end to end."""
    async def effect(conn) -> tuple[int, dict]:
        ping_id = str(uuid.uuid4())
        await enqueue_message(conn, user_id, "copilot_ping", ping_id, {"user_id": str(user_id), "ping_id": ping_id})
        return 202, {"ping_id": ping_id}
    return await idempotent(user_id, idempotency_key, await request.body(), effect)


# -- web app (S-01 to S-04): static files, mounted last so API routes win ---------------------------------------
WEB_DIR = Path(os.environ.get("WEB_DIR", "/app/web"))


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path == "/" or request.url.path.startswith("/app/"):
        response.headers.setdefault("Content-Security-Policy",
                                    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.get("/", include_in_schema=False)
async def web_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


from .routes import router  # noqa: E402 - routes first, static files last

app.include_router(router)

if WEB_DIR.is_dir():
    app.mount("/app", StaticFiles(directory=WEB_DIR), name="web")


# -- internal: called by n8n with an HMAC signature, no user ------------------------------------------------
class DeadLetter(BaseModel):
    source: str = Field(max_length=100)
    task_ref: str = Field(max_length=300)
    error_code: str | None = Field(default=None, max_length=100)
    error_message: str | None = Field(default=None, max_length=500)


@app.post("/v1/internal/dead-letters", status_code=201)
async def dead_letters(body: bytes = Depends(signed_body)) -> dict:
    """WF-12 error handler. Accepts references only, never payload bodies (FRD 6.4)."""
    item = DeadLetter.model_validate_json(body)
    async with system_tx() as conn:
        row = (await conn.execute(text(
            "INSERT INTO dead_letter (source, task_ref, error_code, error_message) VALUES (:s, :t, :c, :m) "
            "RETURNING dead_letter_id"),
            {"s": item.source, "t": item.task_ref, "c": item.error_code, "m": item.error_message})).one()
    return {"dead_letter_id": str(row.dead_letter_id)}
