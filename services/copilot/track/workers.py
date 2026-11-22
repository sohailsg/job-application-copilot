"""Handlers for ToBe3b, track and follow up (FR-TRACK-001 to 012).

The engine holds the waits (event-based gateways with timers and message catches); the application_record
holds the one status the user sees, changed only through rules.track.can_move. Nothing here contacts an
employer: the follow-up email is a draft the user sends from their own mailbox (FR-TRACK-004)."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import text

from ..llm import BudgetExceeded, LlmQueued, get_gateway, get_prompts, wrap_data
from ..match.schemas import FOLLOWUP_DRAFT, INTERVIEW_PREP
from ..rules import track as rt
from ..userdata import job_facts, preferences
from ..worker.handlers import on_learn, on_notify
from ..worker.runner import Job, handler

log = logging.getLogger("copilot.track")


async def _app(conn, application_id: str):
    row = (await conn.execute(text(
        "SELECT application_id, job_id, resume_id, status, company, role, applied_at, meta, source "
        "FROM application_record WHERE application_id = CAST(:a AS uuid)"), {"a": application_id})).first()
    if row is None:
        raise LookupError(f"application {application_id} not found")
    return row


async def move(conn, user_id: str, application_id: str, target: str, reason: str) -> bool:
    """Change the status if the status machine allows it; otherwise log and keep it (FR-TRACK-010)."""
    app = await _app(conn, application_id)
    if not rt.can_move(app.status if app.status != "draft" else None, target):
        log.warning("ignored transition %s -> %s for application %s (%s)", app.status, target, application_id, reason)
        return False
    await conn.execute(text("UPDATE application_record SET status = :s WHERE application_id = CAST(:a AS uuid)"),
                       {"s": target, "a": application_id})
    await conn.execute(text(
        "INSERT INTO status_history (user_id, application_id, from_status, to_status, reason) "
        "VALUES (CAST(:u AS uuid), CAST(:a AS uuid), :f, :t, :r)"),
        {"u": user_id, "a": application_id, "f": None if app.status == "draft" else app.status, "t": target,
         "r": reason})
    if target in rt.TERMINAL:  # the engine cancels its own timers; drop the reminders the user would see
        await conn.execute(text("DELETE FROM timer WHERE application_id = CAST(:a AS uuid) AND fired_at IS NULL"),
                           {"a": application_id})
    return True


@handler("copilot.log-application", pool="io")
async def log_application(job: Job, conn) -> dict:
    """FR-TRACK-001: the record's applied state and the first timer commit together."""
    user_id, application_id = job.variables["user_id"], job.variables["application_id"]
    app = await _app(conn, application_id)
    if app.status != "draft":
        return {}
    await conn.execute(text("UPDATE application_record SET applied_at = coalesce(applied_at, now()) "
                            "WHERE application_id = CAST(:a AS uuid)"), {"a": application_id})
    await move(conn, user_id, application_id, "applied", f"submission confirmed ({app.source or 'manual'})")
    due = datetime.now(timezone.utc) + rt.duration(job.variables["followup_wait"])
    await conn.execute(text("INSERT INTO timer (user_id, application_id, timer_type, due_at) "
                            "VALUES (CAST(:u AS uuid), CAST(:a AS uuid), 'follow_up', :d)"),
                       {"u": user_id, "a": application_id, "d": due})
    if app.job_id:
        await conn.execute(text("UPDATE job_description SET status = 'applied' WHERE job_id = :j"), {"j": app.job_id})
    return {}


def _vec(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


@on_learn("AI_LearnAns")
async def learn_answers(job: Job, conn) -> dict:
    """FR-TRACK-002: approved answers are stored with a question embedding for reuse at 0.85 similarity."""
    app = await _app(conn, job.variables["application_id"])
    answers = [a for a in (app.meta or {}).get("approved_answers", []) if a.get("question") and a.get("answer")]
    if not answers:
        return {"answers": 0}
    vectors, model_id = await get_gateway().embed([a["question"] for a in answers], "query",
                                                  user_id=job.variables["user_id"], trace_id=job.key)
    for a, vector in zip(answers, vectors):
        await conn.execute(text(
            "INSERT INTO approved_answer (user_id, question, answer, question_embedding, embedding_model_id, job_id) "
            "VALUES (CAST(:u AS uuid), :q, :a, CAST(:v AS vector), :m, :j)"),
            {"u": job.variables["user_id"], "q": a["question"][:500], "a": a["answer"][:3000], "v": _vec(vector),
             "m": model_id, "j": app.job_id})
    return {"answers": len(answers)}


@on_notify("AI_SendRem")
async def reminder(job: Job, conn) -> dict | None:
    """FR-TRACK-004: after the first wait, move to following up, arm the second wait and draft the email."""
    user_id, application_id = job.variables["user_id"], job.variables["application_id"]
    app = await _app(conn, application_id)
    if not await move(conn, user_id, application_id, "following_up", "no reply within the first wait"):
        return None
    now = datetime.now(timezone.utc)
    await conn.execute(text("UPDATE timer SET fired_at = now() WHERE application_id = CAST(:a AS uuid) "
                            "AND timer_type = 'follow_up' AND fired_at IS NULL"), {"a": application_id})
    await conn.execute(text("INSERT INTO timer (user_id, application_id, timer_type, due_at) "
                            "VALUES (CAST(:u AS uuid), CAST(:a AS uuid), 'no_response', :d)"),
                       {"u": user_id, "a": application_id, "d": now + rt.duration(job.variables["second_wait"])})
    prefs = await preferences(conn)
    applied = (app.applied_at or now).strftime("%d %B %Y")
    draft, source = rt.followup_fallback(app.role, app.company, applied, prefs["contact"].get("full_name")), "template"
    prompt = get_prompts().get("followup")
    try:
        result = await get_gateway().chat(
            "AI_SendRem", prompt.text,
            wrap_data(f"Role: {app.role or 'the role'}\nCompany: {app.company or 'the company'}\nApplied on: {applied}\n"
                      f"Candidate name: {prefs['contact'].get('full_name') or ''}"),
            FOLLOWUP_DRAFT, user_id=user_id, trace_id=job.key, prompt=prompt)
        if result["subject"].strip() and result["body"].strip():
            draft, source = {"subject": result["subject"].strip(), "body": result["body"].strip()}, "model"
    except (LlmQueued, BudgetExceeded):
        pass  # deterministic fallback above
    row = (await conn.execute(text(
        "INSERT INTO follow_up (user_id, application_id, draft, due_at) VALUES (CAST(:u AS uuid), CAST(:a AS uuid), "
        "CAST(:d AS jsonb), now()) RETURNING follow_up_id"),
        {"u": user_id, "a": application_id, "d": json.dumps({**draft, "source": source})})).one()
    return {"follow_up_id": str(row.follow_up_id)}


TARGET = {"AI_UpdateWd": "withdrawn", "AI_UpdateWd2": "withdrawn", "AI_UpdateNR": "no_response"}


@handler("copilot.update-status", pool="io")
async def update_status(job: Job, conn) -> dict:
    """AI_UpdateWd, AI_UpdateWd2, AI_UpdateNR and AI_UpdateReply: one status machine for all of them."""
    user_id, application_id = job.variables["user_id"], job.variables["application_id"]
    if job.element_id == "AI_UpdateReply":
        outcome = job.variables.get("outcome_type") or "other"
        target = rt.OUTCOMES.get(outcome, "replied")
        await conn.execute(text(
            "INSERT INTO outcome_event (user_id, application_id, outcome_type, source, detail) "
            "VALUES (CAST(:u AS uuid), CAST(:a AS uuid), :o, 'manual', CAST(:d AS jsonb))"),
            {"u": user_id, "a": application_id, "o": outcome,
             "d": json.dumps({"note": (job.variables.get("outcome_note") or "")[:500]})})
        reason = f"reply recorded: {outcome}"
    else:
        target = TARGET[job.element_id]
        reason = "withdrawn by you" if target == "withdrawn" else "no reply after the follow-up"
    changed = await move(conn, user_id, application_id, target, reason)
    if job.element_id == "AI_UpdateNR":
        await conn.execute(text("UPDATE timer SET fired_at = now() WHERE application_id = CAST(:a AS uuid) "
                                "AND timer_type = 'no_response' AND fired_at IS NULL"), {"a": application_id})
    return {"status_changed": changed}


@on_learn("AI_LearnNR", "AI_LearnOut")
async def learn_outcome(job: Job, conn) -> dict:
    """FR-TRACK-005, FR-TRACK-008: the signal carries the fit band and resume version with the outcome."""
    app = await _app(conn, job.variables["application_id"])
    band = None
    if app.job_id:
        row = (await conn.execute(text("SELECT band FROM fit_report WHERE job_id = :j ORDER BY profile_version DESC "
                                       "LIMIT 1"), {"j": app.job_id})).first()
        band = row.band if row else None
    return {"band": band, "resume_id": str(app.resume_id) if app.resume_id else None, "outcome": app.status}


def prep_fallback(fit: dict) -> list[dict]:
    steps = []
    for m in fit["matches"]:
        if len(steps) >= 5:
            break
        if m.get("result") in ("matched", "partial") and m.get("candidates") and m.get("best", -1) >= 0:
            steps.append({"topic": m["text"], "prepare": "Prepare a two-minute story from: "
                          + m["candidates"][m["best"]]["line"]})
        elif m.get("level") == "must":
            steps.append({"topic": m["text"], "prepare": f"This is a gap in your profile: revise the basics of {m['text']} "
                          "and be ready to say how you would learn it."})
    return steps or [{"topic": "The role", "prepare": "Re-read the job description and prepare one example per "
                      "required skill."}]


@handler("copilot.suggest-prep", pool="gpu")
async def suggest_prep(job: Job, conn) -> dict:
    """AI_Suggest, only on an interview or test invite (AI_Invite)."""
    app = await _app(conn, job.variables["application_id"])
    steps, source = [], "template"
    if app.job_id:
        fit = await job_facts(conn, str(app.job_id))
        steps = prep_fallback(fit)
        listing = "\n".join(
            f"- {m['text']} ({m['level']}): " + (m["candidates"][m["best"]]["line"] if m.get("best", -1) >= 0
                                                 and m.get("candidates") and m.get("result") != "gap" else "gap")
            for m in fit["matches"][:12])
        prompt = get_prompts().get("interview_prep")
        try:
            result = await get_gateway().chat(
                "AI_Suggest", prompt.text,
                wrap_data(f"Job: {fit['title']} at {fit['company']}\nInvite: {job.variables.get('outcome_type')}\n"
                          f"Requirements and the candidate's matching line:\n{listing}"),
                INTERVIEW_PREP, user_id=job.variables["user_id"], trace_id=job.key, prompt=prompt)
            if result["steps"]:
                steps, source = result["steps"], "model"
        except (LlmQueued, BudgetExceeded):
            pass
    meta = {**(app.meta or {}), "prep": {"steps": steps, "source": source,
                                         "for": job.variables.get("outcome_type")}}
    await conn.execute(text("UPDATE application_record SET meta = CAST(:m AS jsonb) WHERE application_id = CAST(:a AS uuid)"),
                       {"m": json.dumps(meta), "a": job.variables["application_id"]})
    return {}
