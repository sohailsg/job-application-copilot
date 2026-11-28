"""Product routes for M3 to M5: resume cycles (INT-11 to INT-17), application forms (INT-18 to INT-22),
applications and follow-ups (INT-22 to INT-26), preferences and the learning centre.

Every write runs through `idempotent` with the client's Idempotency-Key and announces itself to the engine
through the outbox in the same transaction. Reads use the looser read bucket."""
from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from .. import config
from ..rules import forms as fr
from ..rules import track as rt
from ..userdata import DEFAULT_PREFS, preferences, save_preferences
from ..worker.handlers import add_inbox
from ..worker.outbox import enqueue_instance, enqueue_message
from .deps import idempotent, limited_user, reader_user

router = APIRouter(prefix="/v1")
TRACK_PROCESS = "Copilot_ToBe3b_TrackAndFollowUp"


def _iso(value) -> str | None:
    return value.isoformat() if value else None


async def _body(request: Request, model: type[BaseModel]) -> tuple[bytes, BaseModel]:
    raw = await request.body()
    try:
        return raw, model.model_validate_json(raw or b"{}")
    except ValueError as error:
        raise HTTPException(422, str(error)[:400]) from None


# -- profile and jobs -----------------------------------------------------------------------------------------
@router.get("/profile")
async def current_profile(user_id: UUID = Depends(reader_user)) -> dict:
    """The newest draft or confirmed profile, so a client can resume where the user left off."""
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        row = (await conn.execute(text(
            "SELECT profile_version, status FROM candidate_profile WHERE status <> 'discarded' "
            "ORDER BY profile_version DESC LIMIT 1"))).first()
        confirmed = (await conn.execute(text(
            "SELECT max(profile_version) AS v FROM candidate_profile WHERE status = 'confirmed'"))).first()
    return {"draft_id": row.profile_version if row else None, "status": row.status if row else None,
            "confirmed_version": confirmed.v if confirmed else None}


@router.get("/jobs")
async def list_jobs(user_id: UUID = Depends(reader_user)) -> dict:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        rows = (await conn.execute(text("""
            SELECT j.job_id, j.status, j.created_at, j.extraction->>'title' AS title, j.extraction->>'company' AS company,
                   f.band, f.skill_score, r.resume_id, r.status AS resume_status, r.ats_score,
                   a.application_id, a.status AS application_status
            FROM job_description j
            LEFT JOIN LATERAL (SELECT band, skill_score FROM fit_report WHERE job_id = j.job_id
                               ORDER BY profile_version DESC LIMIT 1) f ON true
            LEFT JOIN LATERAL (SELECT resume_id, status, ats_score FROM resume_version WHERE job_id = j.job_id
                               ORDER BY cycle_no DESC LIMIT 1) r ON true
            LEFT JOIN LATERAL (SELECT application_id, status FROM application_record WHERE job_id = j.job_id
                               ORDER BY created_at DESC LIMIT 1) a ON true
            ORDER BY j.created_at DESC LIMIT 100"""))).all()
    return {"jobs": [{"job_id": str(r.job_id), "title": r.title, "company": r.company, "status": r.status,
                      "created_at": _iso(r.created_at), "band": r.band, "skill_score": r.skill_score,
                      "resume_id": str(r.resume_id) if r.resume_id else None, "resume_status": r.resume_status,
                      "ats_score": r.ats_score,
                      "application_id": str(r.application_id) if r.application_id else None,
                      "application_status": r.application_status} for r in rows]}


class SkipIn(BaseModel):
    reason: str = Field(default="", max_length=300)
    stage: Literal["fit", "resume"] = "fit"


@router.post("/jobs/{job_id}/skip", status_code=202)
async def skip_job(job_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                   user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """Skip this job (ToBe1 AI_Skip). At the resume stage the job becomes skipped_after_tailoring (FR-RESUME-012)."""
    raw, item = await _body(request, SkipIn)

    async def effect(conn) -> tuple[int, dict]:
        status = "skipped_after_tailoring" if item.stage == "resume" else "skipped"
        row = (await conn.execute(text("UPDATE job_description SET status = :s WHERE job_id = :j RETURNING job_id"),
                                  {"s": status, "j": job_id})).first()
        if row is None:
            raise HTTPException(404, "job not found")
        await conn.execute(text("UPDATE fit_report SET user_decision = 'skip' WHERE job_id = :j"), {"j": job_id})
        await conn.execute(text("UPDATE resume_version SET status = 'skipped' WHERE job_id = :j "
                                "AND status IN ('requested', 'drafting', 'ready')"), {"j": job_id})
        await enqueue_message(conn, user_id, "Skip decision received", f"{job_id}:{uuid.uuid4()}",
                              {"user_id": str(user_id), "job_id": str(job_id), "reason": item.reason or status})
        return 202, {"job_id": str(job_id), "status": status}
    return await idempotent(user_id, idempotency_key, raw, effect)


# -- resumes (ToBe2) ------------------------------------------------------------------------------------------
class ResumeRequestIn(BaseModel):
    feedback: str = Field(default="", max_length=500)
    ats_target: int | None = Field(default=None, ge=50, le=95)


async def _start_cycle(conn, user_id: UUID, job_id: UUID, item: ResumeRequestIn) -> tuple[int, dict]:
    fit = (await conn.execute(text("SELECT fit_report_id, profile_version FROM fit_report WHERE job_id = :j "
                                   "ORDER BY profile_version DESC LIMIT 1"), {"j": job_id})).first()
    if fit is None:
        raise HTTPException(409, "check your fit for this job before tailoring a resume")
    prev = (await conn.execute(text("SELECT resume_id, cycle_no, status, meta FROM resume_version WHERE job_id = :j "
                                    "ORDER BY cycle_no DESC LIMIT 1"), {"j": job_id})).first()
    if prev is not None and prev.status in ("requested", "drafting") and not item.feedback:
        return 200, {"resume_id": str(prev.resume_id), "cycle_no": prev.cycle_no, "in_progress": True}
    feedback = list((prev.meta or {}).get("feedback", [])) if prev else []  # FR-RESUME-001: keep earlier feedback
    if item.feedback.strip():
        feedback.append(item.feedback.strip())
    prefs = await preferences(conn)
    target = item.ats_target or int(prefs.get("ats_target") or 80)
    meta = {"feedback": feedback, "ats_target": max(50, min(95, target)), "fit_report_id": str(fit.fit_report_id),
            "previous_resume_id": str(prev.resume_id) if prev else None}
    row = (await conn.execute(text(
        "INSERT INTO resume_version (user_id, job_id, cycle_no, status, blocks, meta, profile_version) "
        "VALUES (:u, :j, :c, 'requested', '{}'::jsonb, CAST(:m AS jsonb), :v) RETURNING resume_id, cycle_no"),
        {"u": user_id, "j": job_id, "c": (prev.cycle_no + 1) if prev else 1, "m": json.dumps(meta),
         "v": fit.profile_version})).one()
    if prev is not None and prev.status in ("requested", "drafting", "ready"):
        await conn.execute(text("UPDATE resume_version SET status = 'superseded' WHERE resume_id = :r"),
                           {"r": prev.resume_id})
    if item.feedback.strip():  # FR-RESUME-010: Revise feedback is a signal even if the user never approves
        await conn.execute(text("INSERT INTO learning_signal (user_id, type, ref) VALUES (:u, 'revise_feedback', "
                                "CAST(:r AS jsonb))"),
                           {"u": user_id, "r": json.dumps({"job_id": str(job_id), "feedback": item.feedback.strip()})})
    await conn.execute(text("UPDATE job_description SET status = 'tailoring' WHERE job_id = :j"), {"j": job_id})
    await enqueue_message(conn, user_id, "Resume request received", str(row.resume_id),
                          {"user_id": str(user_id), "job_id": str(job_id), "resume_id": str(row.resume_id)})
    return 202, {"resume_id": str(row.resume_id), "cycle_no": row.cycle_no}


@router.post("/jobs/{job_id}/resume-requests", status_code=202)
async def resume_request(job_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                         user_id: UUID = Depends(limited_user)) -> JSONResponse:
    raw, item = await _body(request, ResumeRequestIn)
    return await idempotent(user_id, idempotency_key, raw, lambda conn: _start_cycle(conn, user_id, job_id, item))


@router.get("/resumes/{resume_id}")
async def get_resume(resume_id: UUID, user_id: UUID = Depends(reader_user)) -> dict:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        row = (await conn.execute(text(
            "SELECT r.resume_id, r.job_id, r.cycle_no, r.ats_score, r.status, r.blocks, r.meta, r.file_refs, "
            "r.created_at, j.extraction->>'title' AS title, j.extraction->>'company' AS company "
            "FROM resume_version r JOIN job_description j USING (job_id) WHERE r.resume_id = :r"),
            {"r": resume_id})).first()
        if row is None:
            raise HTTPException(404, "resume not found")
        previous = None
        if (row.meta or {}).get("previous_resume_id"):
            prev = (await conn.execute(text("SELECT blocks FROM resume_version WHERE resume_id = CAST(:r AS uuid)"),
                                       {"r": row.meta["previous_resume_id"]})).first()
            previous = prev.blocks if prev else None
    meta = row.meta or {}
    ready = row.status in ("ready", "approving", "approved", "skipped", "superseded")
    return {"resume_id": str(row.resume_id), "job_id": str(row.job_id), "cycle_no": row.cycle_no, "status": row.status,
            "title": row.title, "company": row.company, "created_at": _iso(row.created_at),
            "ats_score": row.ats_score if ready else None, "ats_target": meta.get("ats_target"),
            "score": meta.get("score") if ready else None, "below_target": meta.get("below_target"),
            "iterations": meta.get("iterations"), "rounds": meta.get("rounds", []),
            "blocks": row.blocks if ready else None, "previous_blocks": previous if ready else None,
            "layout_changes": meta.get("layout_changes", []), "removed": meta.get("removed", []),
            "improvements": meta.get("improvements", []), "feedback": meta.get("feedback", []),
            "model_used": meta.get("model_used"), "files": sorted(k for k in (row.file_refs or {}) if k != "stem"),
            "file_stem": (row.file_refs or {}).get("stem")}


class ReviseIn(BaseModel):
    feedback: str = Field(min_length=1, max_length=500)


@router.post("/resumes/{resume_id}/revise", status_code=202)
async def revise_resume(resume_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                        user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """FR-RESUME-009 Revise: a new cycle with the feedback; the reviewed cycle stays stored."""
    raw, item = await _body(request, ReviseIn)

    async def effect(conn) -> tuple[int, dict]:
        row = (await conn.execute(text("SELECT job_id, status FROM resume_version WHERE resume_id = :r"),
                                  {"r": resume_id})).first()
        if row is None:
            raise HTTPException(404, "resume not found")
        if row.status != "ready":
            raise HTTPException(409, f"this resume is {row.status}, not ready for review")
        return await _start_cycle(conn, user_id, row.job_id, ResumeRequestIn(feedback=item.feedback))
    return await idempotent(user_id, idempotency_key, raw, effect)


class ApproveIn(BaseModel):
    summary: str | None = Field(default=None, max_length=800)
    bullets: dict[str, str] = Field(default_factory=dict, max_length=60)  # item id -> edited text ("" removes it)
    skills: list[str] | None = Field(default=None, max_length=40)


def apply_edits(blocks: dict, item: ApproveIn) -> dict:
    """Only text changes are accepted from the client; the structure and sources stay the server's."""
    final = copy.deepcopy(blocks)
    if item.summary is not None:
        final["summary"] = " ".join(item.summary.split())
    for section in final.get("sections", []):
        for entry in section.get("entries", []):
            kept = []
            for b in entry.get("bullets", []):
                new = item.bullets.get((b.get("sources") or [""])[0])
                if new is None:
                    kept.append(b)
                elif new.strip():
                    kept.append({**b, "text": " ".join(new.split())[:400], "status": "edited"
                                 if " ".join(new.split()) != b["text"] else b.get("status")})
            entry["bullets"] = kept
    if item.skills is not None:
        final["skills"] = [s.strip()[:80] for s in item.skills if s.strip()]
    return final


@router.post("/resumes/{resume_id}/approve", status_code=202)
async def approve_resume(resume_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                         user_id: UUID = Depends(limited_user)) -> JSONResponse:
    raw, item = await _body(request, ApproveIn)

    async def effect(conn) -> tuple[int, dict]:
        row = (await conn.execute(text("SELECT job_id, status, blocks, meta FROM resume_version WHERE resume_id = :r"),
                                  {"r": resume_id})).first()
        if row is None:
            raise HTTPException(404, "resume not found")
        if row.status != "ready":
            raise HTTPException(409, f"this resume is {row.status}, not ready for review")
        meta = {**(row.meta or {}), "final": apply_edits(row.blocks, item)}
        await conn.execute(text("UPDATE resume_version SET status = 'approving', meta = CAST(:m AS jsonb) "
                                "WHERE resume_id = :r"), {"m": json.dumps(meta), "r": resume_id})
        await enqueue_message(conn, user_id, "Resume approved", str(resume_id),
                              {"user_id": str(user_id), "resume_id": str(resume_id), "job_id": str(row.job_id)})
        return 202, {"resume_id": str(resume_id), "status": "approving"}
    return await idempotent(user_id, idempotency_key, raw, effect)


MEDIA = {"md": "text/markdown; charset=utf-8", "pdf": "application/pdf",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@router.get("/resumes/{resume_id}/files/{fmt}")
async def resume_file(resume_id: UUID, fmt: Literal["md", "pdf", "docx"],
                      user_id: UUID = Depends(reader_user)) -> FileResponse:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        row = (await conn.execute(text("SELECT file_refs FROM resume_version WHERE resume_id = :r AND status = 'approved'"),
                                  {"r": resume_id})).first()
    if row is None or not (row.file_refs or {}).get(fmt):
        raise HTTPException(404, "no saved file: approve the resume first")
    path = Path(config.copilot_home()) / "files" / row.file_refs[fmt]
    if not path.is_file():
        raise HTTPException(404, "file missing")
    return FileResponse(path, media_type=MEDIA[fmt], filename=f"{row.file_refs['stem']}.{fmt}")


# -- application forms (ToBe3a) -------------------------------------------------------------------------------
class FieldIn(BaseModel):
    field_id: str = Field(min_length=1, max_length=200)
    label: str = Field(default="", max_length=300)
    type: str = Field(default="text", max_length=30)
    options: list[str] = Field(default_factory=list, max_length=60)
    required: bool = False


class FormIn(BaseModel):
    page_url: str = Field(min_length=8, max_length=2000, pattern=r"^https?://")
    page_title: str = Field(default="", max_length=300)
    job_id: UUID | None = None
    fields: list[FieldIn] = Field(min_length=1, max_length=150)


@router.post("/applications/forms", status_code=202)
async def post_form(request: Request, idempotency_key: str | None = Header(default=None),
                    user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """FR-FORM-002: labels and types only. Password, OTP, CAPTCHA, hidden and file fields are dropped here even if
    a client sent them, and the URL loses its query string."""
    raw, item = await _body(request, FormIn)
    fields = [f.model_dump() for f in item.fields if fr.allowed_field(f.model_dump())]
    for f in fields:
        f["options"] = [o[:200] for o in f["options"]]
    if not fields:
        raise HTTPException(422, "no fillable fields on this page")
    url, domain = fr.clean_url(item.page_url)

    async def effect(conn) -> tuple[int, dict]:
        resume = None
        if item.job_id is not None:
            job = (await conn.execute(text("SELECT job_id FROM job_description WHERE job_id = :j"),
                                      {"j": item.job_id})).first()
            if job is None:
                raise HTTPException(404, "job not found")
            resume = (await conn.execute(text("SELECT resume_id FROM resume_version WHERE job_id = :j AND "
                                              "status = 'approved' ORDER BY cycle_no DESC LIMIT 1"),
                                         {"j": item.job_id})).first()
        row = (await conn.execute(text(
            "INSERT INTO application_form (user_id, job_id, resume_id, portal_domain, page_url, page_title, fields) "
            "VALUES (:u, :j, :r, :d, :p, :t, CAST(:f AS jsonb)) RETURNING form_id"),
            {"u": user_id, "j": item.job_id, "r": resume.resume_id if resume else None, "d": domain, "p": url,
             "t": item.page_title, "f": json.dumps(fields)})).one()
        await enqueue_message(conn, user_id, "Application form detected", str(row.form_id),
                              {"user_id": str(user_id), "form_id": str(row.form_id),
                               "job_id": str(item.job_id) if item.job_id else None})
        return 202, {"form_id": str(row.form_id), "accepted_fields": len(fields),
                     "dropped_fields": len(item.fields) - len(fields)}
    return await idempotent(user_id, idempotency_key, raw, effect)


@router.get("/applications/forms/{form_id}")
async def get_form(form_id: UUID, user_id: UUID = Depends(reader_user)) -> dict:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        row = (await conn.execute(text(
            "SELECT form_id, job_id, portal_domain, page_url, page_title, proposals, status, application_id "
            "FROM application_form WHERE form_id = :f"), {"f": form_id})).first()
        prefs = await preferences(conn)
    if row is None:
        raise HTTPException(404, "form not found")
    ready = row.status in ("drafted", "awaiting_submit", "submitted", "not_submitted")
    return {"form_id": str(row.form_id), "job_id": str(row.job_id) if row.job_id else None,
            "portal_domain": row.portal_domain, "page_url": row.page_url, "page_title": row.page_title,
            "status": row.status, "application_id": str(row.application_id) if row.application_id else None,
            "proposals": row.proposals if ready else None,
            # FR-FORM-010 copy panel: the values the user can paste by hand on a page that cannot be read
            "copy_panel": {k: v for k, v in prefs["contact"].items() if v}}


class AnswerIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=3000)


class CorrectionIn(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    profile_path: str = Field(max_length=60)


class SubmittedIn(BaseModel):
    answer: Literal["yes", "no", "later"]
    approved_answers: list[AnswerIn] = Field(default_factory=list, max_length=20)
    corrections: list[CorrectionIn] = Field(default_factory=list, max_length=50)


async def create_application(conn, user_id: UUID, draft_id: str, job_id, resume_id, source: str | None,
                             portal_url: str | None, company: str | None = None, role: str | None = None,
                             approved_answers: list[dict] | None = None) -> tuple[str, bool]:
    """FR-FORM-008, FR-TRACK-001: exactly one record per application_draft_id; the first call starts ToBe3b."""
    if job_id is not None:
        job = (await conn.execute(text("SELECT extraction FROM job_description WHERE job_id = :j"), {"j": job_id})).first()
        if job is None:
            raise HTTPException(404, "job not found")
        company = company or (job.extraction or {}).get("company")
        role = role or (job.extraction or {}).get("title")
        if resume_id is None:
            r = (await conn.execute(text("SELECT resume_id FROM resume_version WHERE job_id = :j AND status = 'approved' "
                                         "ORDER BY cycle_no DESC LIMIT 1"), {"j": job_id})).first()
            resume_id = r.resume_id if r else None
    row = (await conn.execute(text(
        "INSERT INTO application_record (user_id, job_id, resume_id, application_draft_id, source, portal_url, status, "
        "company, role, meta) VALUES (:u, :j, :r, CAST(:d AS uuid), :s, :p, 'draft', :c, :ro, CAST(:m AS jsonb)) "
        "ON CONFLICT (user_id, application_draft_id) DO NOTHING RETURNING application_id"),
        {"u": user_id, "j": job_id, "r": resume_id, "d": draft_id, "s": source, "p": portal_url, "c": company,
         "ro": role, "m": json.dumps({"approved_answers": approved_answers or []})})).first()
    if row is None:
        existing = (await conn.execute(text("SELECT application_id FROM application_record "
                                            "WHERE application_draft_id = CAST(:d AS uuid)"), {"d": draft_id})).one()
        return str(existing.application_id), False
    first, second = rt.waits(await preferences(conn))
    await enqueue_instance(conn, user_id, TRACK_PROCESS, {"user_id": str(user_id), "application_id": str(row.application_id),
                                                          "followup_wait": first, "second_wait": second})
    return str(row.application_id), True


@router.post("/applications/forms/{form_id}/submitted", status_code=202)
async def form_submitted(form_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                         user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """The user's answer to "Did you submit?" (FR-FORM-007, FR-FORM-008). Corrections become per-portal field
    mappings for the next form (FR-FORM-011)."""
    raw, item = await _body(request, SubmittedIn)

    async def effect(conn) -> tuple[int, dict]:
        form = (await conn.execute(text(
            "SELECT form_id, job_id, resume_id, portal_domain, page_url, status FROM application_form WHERE form_id = :f"),
            {"f": form_id})).first()
        if form is None:
            raise HTTPException(404, "form not found")
        for c in item.corrections:
            if c.profile_path in fr.PATHS:
                await conn.execute(text(
                    "INSERT INTO form_field_mapping (user_id, portal_domain, field_label, profile_path, confidence) "
                    "VALUES (:u, :d, :l, :p, 1.0) ON CONFLICT (user_id, portal_domain, field_label) "
                    "DO UPDATE SET profile_path = EXCLUDED.profile_path, confidence = 1.0, updated_at = now()"),
                    {"u": user_id, "d": form.portal_domain, "l": c.label.strip().lower(), "p": c.profile_path})
        if item.answer != "yes":
            status = "not_submitted" if item.answer == "no" else "awaiting_submit"
            await conn.execute(text("UPDATE application_form SET status = :s WHERE form_id = :f"),
                               {"s": status, "f": form_id})
            return 200, {"form_id": str(form_id), "status": status}
        application_id, created = await create_application(
            conn, user_id, str(form_id), form.job_id, form.resume_id, form.portal_domain, form.page_url,
            approved_answers=[a.model_dump() for a in item.approved_answers])
        await conn.execute(text("UPDATE application_form SET status = 'submitted', application_id = CAST(:a AS uuid) "
                                "WHERE form_id = :f"), {"a": application_id, "f": form_id})
        if created:
            await enqueue_message(conn, user_id, "Submission confirmed", str(form_id),
                                  {"user_id": str(user_id), "form_id": str(form_id), "application_id": application_id})
        return 202, {"form_id": str(form_id), "application_id": application_id, "status": "submitted"}
    return await idempotent(user_id, idempotency_key, raw, effect)


# -- applications (ToBe3b) ------------------------------------------------------------------------------------
class ManualApplicationIn(BaseModel):
    job_id: UUID | None = None
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=200)
    source: str = Field(default="manual", max_length=100)
    portal_url: str | None = Field(default=None, max_length=2000)


@router.post("/applications", status_code=202)
async def post_application(request: Request, idempotency_key: str | None = Header(default=None),
                           user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """Log an application made without the extension (the user applied by email or on a phone)."""
    raw, item = await _body(request, ManualApplicationIn)
    if item.job_id is None and not (item.company and item.role):
        raise HTTPException(422, "give a job, or a company and a role")

    async def effect(conn) -> tuple[int, dict]:
        url = fr.clean_url(item.portal_url)[0] if item.portal_url else None
        application_id, _ = await create_application(conn, user_id, str(uuid.uuid4()), item.job_id, None,
                                                     item.source, url, item.company, item.role)
        return 202, {"application_id": application_id}
    return await idempotent(user_id, idempotency_key, raw, effect)


@router.get("/applications")
async def list_applications(status: str | None = None, source: str | None = None, since: str | None = None,
                            user_id: UUID = Depends(reader_user)) -> dict:
    """FR-TRACK-011: one list with filters for status, source and date."""
    from ..store import user_tx
    where, params = ["true"], {}
    if status:
        where.append("a.status = :status"); params["status"] = status
    if source:
        where.append("a.source = :source"); params["source"] = source
    if since:
        try:
            params["since"] = datetime.fromisoformat(since)
        except ValueError:
            raise HTTPException(422, "since must be a date, for example 2026-11-01") from None
        where.append("coalesce(a.applied_at, a.created_at) >= :since")
    async with user_tx(user_id) as conn:
        rows = (await conn.execute(text(f"""
            SELECT a.application_id, a.status, a.company, a.role, a.source, a.portal_url, a.applied_at, a.created_at,
                   a.job_id, f.band, (SELECT min(due_at) FROM timer t WHERE t.application_id = a.application_id
                                       AND t.fired_at IS NULL) AS next_due,
                   (SELECT count(*) FROM follow_up u WHERE u.application_id = a.application_id
                                    AND u.sent_at IS NULL) AS open_followups
            FROM application_record a
            LEFT JOIN LATERAL (SELECT band FROM fit_report WHERE job_id = a.job_id ORDER BY profile_version DESC
                               LIMIT 1) f ON true
            WHERE {' AND '.join(where)} ORDER BY coalesce(a.applied_at, a.created_at) DESC LIMIT 300"""), params)).all()
    return {"applications": [{"application_id": str(r.application_id), "status": r.status, "company": r.company,
                              "role": r.role, "source": r.source, "portal_url": r.portal_url,
                              "applied_at": _iso(r.applied_at), "created_at": _iso(r.created_at),
                              "job_id": str(r.job_id) if r.job_id else None, "band": r.band,
                              "next_due": _iso(r.next_due), "open_followups": r.open_followups} for r in rows]}


@router.get("/applications/export.md")
async def export_notes(user_id: UUID = Depends(reader_user)) -> PlainTextResponse:
    """WF-11 note export: a Markdown file built here, with no network call."""
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        apps = (await conn.execute(text("SELECT application_id, company, role, source, status, applied_at, portal_url "
                                        "FROM application_record ORDER BY coalesce(applied_at, created_at)"))).all()
        history = (await conn.execute(text("SELECT application_id, from_status, to_status, reason, created_at "
                                           "FROM status_history ORDER BY id"))).all()
    out = [f"# Job applications ({datetime.now(timezone.utc):%Y-%m-%d})", ""]
    for a in apps:
        out += [f"## {a.role or 'Role'} at {a.company or 'Company'}", "",
                f"- Status: {a.status}", f"- Applied: {a.applied_at:%Y-%m-%d}" if a.applied_at else "- Applied: not yet",
                f"- Source: {a.source or 'manual'}"] + ([f"- Portal: {a.portal_url}"] if a.portal_url else []) + [""]
        steps = [h for h in history if h.application_id == a.application_id]
        out += [f"  - {h.created_at:%Y-%m-%d}: {h.from_status or 'new'} -> {h.to_status} ({h.reason})" for h in steps]
        out.append("")
    return PlainTextResponse("\n".join(out), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="applications.md"'})


@router.get("/applications/{application_id}")
async def get_application(application_id: UUID, user_id: UUID = Depends(reader_user)) -> dict:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        a = (await conn.execute(text(
            "SELECT a.*, r.file_refs->>'stem' AS resume_name FROM application_record a "
            "LEFT JOIN resume_version r USING (resume_id) WHERE a.application_id = :a"), {"a": application_id})).first()
        if a is None:
            raise HTTPException(404, "application not found")
        history = (await conn.execute(text("SELECT from_status, to_status, reason, created_at FROM status_history "
                                           "WHERE application_id = :a ORDER BY id"), {"a": application_id})).all()
        followups = (await conn.execute(text("SELECT follow_up_id, draft, due_at, sent_at FROM follow_up "
                                             "WHERE application_id = :a ORDER BY created_at"), {"a": application_id})).all()
        outcomes = (await conn.execute(text("SELECT outcome_type, detail, created_at FROM outcome_event "
                                            "WHERE application_id = :a ORDER BY created_at"), {"a": application_id})).all()
        timers = (await conn.execute(text("SELECT timer_type, due_at FROM timer WHERE application_id = :a "
                                          "AND fired_at IS NULL ORDER BY due_at"), {"a": application_id})).all()
        band = None
        if a.job_id:
            f = (await conn.execute(text("SELECT band FROM fit_report WHERE job_id = :j ORDER BY profile_version DESC "
                                         "LIMIT 1"), {"j": a.job_id})).first()
            band = f.band if f else None
    return {"application_id": str(a.application_id), "status": a.status, "company": a.company, "role": a.role,
            "source": a.source, "portal_url": a.portal_url, "applied_at": _iso(a.applied_at),
            "job_id": str(a.job_id) if a.job_id else None, "band": band,
            "resume_id": str(a.resume_id) if a.resume_id else None, "resume_name": a.resume_name,
            "terminal": a.status in rt.TERMINAL, "prep": (a.meta or {}).get("prep"),
            "history": [{"from": h.from_status, "to": h.to_status, "reason": h.reason, "at": _iso(h.created_at)}
                        for h in history],
            "follow_ups": [{"follow_up_id": str(f.follow_up_id), "draft": f.draft, "due_at": _iso(f.due_at),
                            "sent_at": _iso(f.sent_at)} for f in followups],
            "outcomes": [{"outcome_type": o.outcome_type, "note": (o.detail or {}).get("note"), "at": _iso(o.created_at)}
                         for o in outcomes],
            "timers": [{"type": t.timer_type, "due_at": _iso(t.due_at)} for t in timers]}


async def _open_app(conn, application_id: UUID):
    row = (await conn.execute(text("SELECT status FROM application_record WHERE application_id = :a"),
                              {"a": application_id})).first()
    if row is None:
        raise HTTPException(404, "application not found")
    if row.status in rt.TERMINAL:
        raise HTTPException(409, f"this application is already {row.status.replace('_', ' ')}")
    return row


@router.post("/applications/{application_id}/withdraw", status_code=202)
async def withdraw(application_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                   user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """FR-TRACK-006: one action; the engine correlates it to whichever wait is active (AI_CatchWd or AI_CatchWd2)."""
    raw = await request.body()

    async def effect(conn) -> tuple[int, dict]:
        row = await _open_app(conn, application_id)
        if row.status not in ("draft", "applied", "following_up"):  # the tracking cycle has ended: change it here
            from ..track.workers import move
            await move(conn, str(user_id), str(application_id), "withdrawn", "withdrawn by you")
            return 200, {"application_id": str(application_id), "status": "withdrawn"}
        await enqueue_message(conn, user_id, "Candidate marks application withdrawn", str(application_id), {})
        return 202, {"application_id": str(application_id), "status": "withdrawing"}
    return await idempotent(user_id, idempotency_key, raw, effect)


class OutcomeIn(BaseModel):
    outcome_type: Literal["rejected", "interview", "test", "offer", "other"]
    note: str = Field(default="", max_length=500)


@router.post("/applications/{application_id}/outcome", status_code=202)
async def record_outcome(application_id: UUID, request: Request, idempotency_key: str | None = Header(default=None),
                         user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """FR-TRACK-007 manual update. While the process waits, the reply goes to the engine (AI_CatchReply or
    AI_CatchReply2). After an earlier reply ended the cycle (for example interview, then offer), it is recorded
    here directly through the same status machine."""
    raw, item = await _body(request, OutcomeIn)

    async def effect(conn) -> tuple[int, dict]:
        row = await _open_app(conn, application_id)
        if row.status in ("draft", "applied", "following_up"):
            await enqueue_message(conn, user_id, "Reply detected (email or manual update)", str(application_id),
                                  {"outcome_type": item.outcome_type, "outcome_note": item.note})
            return 202, {"application_id": str(application_id), "status": "recording"}
        from ..track.workers import move
        target = rt.OUTCOMES[item.outcome_type]
        await conn.execute(text("INSERT INTO outcome_event (user_id, application_id, outcome_type, source, detail) "
                                "VALUES (:u, :a, :o, 'manual', CAST(:d AS jsonb))"),
                           {"u": user_id, "a": application_id, "o": item.outcome_type,
                            "d": json.dumps({"note": item.note})})
        if not await move(conn, str(user_id), str(application_id), target, f"reply recorded: {item.outcome_type}"):
            raise HTTPException(409, f"cannot move from {row.status} to {target}")
        await conn.execute(text("INSERT INTO learning_signal (user_id, type, ref) VALUES (:u, 'outcome', "
                                "CAST(:r AS jsonb))"),
                           {"u": user_id, "r": json.dumps({"application_id": str(application_id),
                                                           "outcome": target})})
        await add_inbox(conn, user_id, "outcome", {"application_id": str(application_id),
                                                   "outcome_type": item.outcome_type})
        return 200, {"application_id": str(application_id), "status": target}
    return await idempotent(user_id, idempotency_key, raw, effect)


@router.post("/applications/{application_id}/followups/{follow_up_id}/sent", status_code=200)
async def followup_sent(application_id: UUID, follow_up_id: UUID, request: Request,
                        idempotency_key: str | None = Header(default=None),
                        user_id: UUID = Depends(limited_user)) -> JSONResponse:
    """The user sent the follow-up from their own mailbox; the platform only records that they did."""
    raw = await request.body()

    async def effect(conn) -> tuple[int, dict]:
        row = (await conn.execute(text("UPDATE follow_up SET sent_at = coalesce(sent_at, now()) WHERE follow_up_id = :f "
                                       "AND application_id = :a RETURNING sent_at"),
                                  {"f": follow_up_id, "a": application_id})).first()
        if row is None:
            raise HTTPException(404, "follow-up not found")
        return 200, {"follow_up_id": str(follow_up_id), "sent_at": _iso(row.sent_at)}
    return await idempotent(user_id, idempotency_key, raw, effect)


# -- preferences and learning ---------------------------------------------------------------------------------
class ContactIn(BaseModel):
    full_name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    location: str = Field(default="", max_length=200)
    linkedin: str = Field(default="", max_length=300)
    github: str = Field(default="", max_length=300)
    portfolio: str = Field(default="", max_length=300)


class PrefsIn(BaseModel):
    contact: ContactIn = Field(default_factory=ContactIn)
    ats_target: int = Field(default=80, ge=50, le=95)
    followup_wait_days: int = Field(default=21, ge=7, le=60)
    second_wait_days: int = Field(default=14, ge=7, le=60)
    demo_wait_minutes: int = Field(default=0, ge=0, le=120)
    notice_period: str = Field(default="", max_length=100)


@router.get("/preferences")
async def get_preferences(user_id: UUID = Depends(reader_user)) -> dict:
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        prefs = await preferences(conn)
    return {k: prefs.get(k, v) for k, v in DEFAULT_PREFS.items()}


@router.put("/preferences")
async def put_preferences(request: Request, user_id: UUID = Depends(limited_user)) -> dict:
    """S-10 settings. A PUT replaces the whole document, so a repeat changes nothing (no Idempotency-Key)."""
    from ..store import user_tx
    _, item = await _body(request, PrefsIn)
    prefs = item.model_dump()
    prefs["contact"] = {k: v.strip() for k, v in prefs["contact"].items()}
    async with user_tx(user_id) as conn:
        await save_preferences(conn, user_id, prefs)
    return prefs


@router.get("/learning")
async def learning(user_id: UUID = Depends(reader_user)) -> dict:
    """S-09 learning centre: what the copilot has recorded about this user, and how outcomes relate to fit."""
    from ..store import user_tx
    async with user_tx(user_id) as conn:
        counts = (await conn.execute(text("SELECT type, count(*) AS n FROM learning_signal GROUP BY type "
                                          "ORDER BY n DESC"))).all()
        recent = (await conn.execute(text("SELECT type, ref, created_at FROM learning_signal "
                                          "ORDER BY created_at DESC LIMIT 25"))).all()
        edits = (await conn.execute(text("SELECT section, before->>'text' AS before, after->>'text' AS after, created_at "
                                         "FROM edit_record ORDER BY created_at DESC LIMIT 25"))).all()
        answers = (await conn.execute(text("SELECT answer_id, question, answer, created_at FROM approved_answer "
                                           "ORDER BY created_at DESC LIMIT 25"))).all()
        mappings = (await conn.execute(text("SELECT portal_domain, field_label, profile_path FROM form_field_mapping "
                                            "ORDER BY updated_at DESC LIMIT 25"))).all()
        by_band = (await conn.execute(text(
            "SELECT coalesce(f.band, 'unknown') AS band, a.status, count(*) AS n FROM application_record a "
            "LEFT JOIN LATERAL (SELECT band FROM fit_report WHERE job_id = a.job_id ORDER BY profile_version DESC "
            "LIMIT 1) f ON true GROUP BY 1, 2 ORDER BY 1, 2"))).all()
    return {"signal_counts": {r.type: r.n for r in counts},
            "recent": [{"type": r.type, "ref": r.ref, "at": _iso(r.created_at)} for r in recent],
            "edits": [{"section": e.section, "before": e.before, "after": e.after, "at": _iso(e.created_at)} for e in edits],
            "approved_answers": [{"answer_id": str(a.answer_id), "question": a.question, "answer": a.answer,
                                  "at": _iso(a.created_at)} for a in answers],
            "field_mappings": [{"portal": m.portal_domain, "label": m.field_label, "path": m.profile_path}
                               for m in mappings],
            "outcomes_by_band": [{"band": r.band, "status": r.status, "count": r.n} for r in by_band]}
