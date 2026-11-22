"""Handlers for ToBe3a, fill and submit (FR-FORM-001 to 011).

The browser extension sends field labels and types only. classify-form proposes a value for each field it can
place at confidence 0.8 or more; draft-answers drafts free-text answers from the profile, offering a similar
approved answer first. Nothing here submits anything: only the user's own click on the portal does that."""
from __future__ import annotations

import json

from sqlalchemy import text

from ..llm import BudgetExceeded, LlmQueued, get_gateway, get_prompts, wrap_data
from ..match.schemas import ANSWER_DRAFT, FIELD_MAPPING
from ..rules import forms as fr
from ..rules.resume import numbers
from ..userdata import confirmed_profile, job_facts, preferences
from ..worker.handlers import on_notify
from ..worker.runner import Job, handler

REUSE_SIMILARITY = 0.85
MAX_DRAFTED = 3  # model-drafted answers per form on the 4 GB profile; the rest are flagged for the user


def _vec(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


async def _form(conn, form_id: str):
    row = (await conn.execute(text(
        "SELECT form_id, job_id, portal_domain, fields, proposals, status FROM application_form "
        "WHERE form_id = CAST(:f AS uuid)"), {"f": form_id})).first()
    if row is None:
        raise LookupError(f"form {form_id} not found")
    return row


async def _save(conn, form_id: str, proposals: list[dict], status: str) -> None:
    await conn.execute(text("UPDATE application_form SET proposals = CAST(:p AS jsonb), status = :s "
                            "WHERE form_id = CAST(:f AS uuid)"), {"p": json.dumps(proposals), "s": status, "f": form_id})


@handler("copilot.classify-form", pool="gpu")
async def classify_form(job: Job, conn) -> dict:
    form_id, user_id = job.variables["form_id"], job.variables["user_id"]
    form = await _form(conn, form_id)
    prefs = await preferences(conn)
    profile = await confirmed_profile(conn) or {}
    saved = {r.field_label.lower(): (r.profile_path, float(r.confidence or 1)) for r in (await conn.execute(text(
        "SELECT field_label, profile_path, confidence FROM form_field_mapping WHERE portal_domain = :d"),
        {"d": form.portal_domain})).all()}
    proposals, unknown = [], []
    for field in form.fields:
        p = {"field_id": field["field_id"], "label": field["label"], "type": field.get("type", "text"),
             "path": None, "confidence": 0.0, "value": None, "kind": "fill", "source": None}
        label = (field.get("label") or "").strip()
        if label.lower() in saved:  # a mapping the user corrected on this portal before (FR-FORM-011)
            p["path"], p["confidence"], p["source"] = *saved[label.lower()], "your earlier correction"
        elif fr.is_question(field):
            p["kind"] = "question"
        elif (hit := fr.classify_by_rule(label)) is not None:
            p["path"], p["confidence"], p["source"] = *hit, "label rule"
        else:
            unknown.append(p)
        proposals.append(p)
    if unknown:
        prompt = get_prompts().get("classify_form")
        paths = "\n".join(f"- {k}: {v}" for k, v in fr.PATHS.items())
        listing = "\n".join(f"{i}. {p['label']} ({p['type']})" for i, p in enumerate(unknown))
        try:
            result = await get_gateway().chat("AI_Classify", prompt.text,
                                              wrap_data(f"Profile paths:\n{paths}\nFields:\n{listing}"), FIELD_MAPPING,
                                              user_id=user_id, trace_id=job.key, prompt=prompt)
            for r in result["fields"]:
                if 0 <= r["id"] < len(unknown) and r["path"] in fr.PATHS:
                    unknown[r["id"]].update(path=r["path"], confidence=round(float(r["confidence"]), 2),
                                            source="model")
        except (LlmQueued, BudgetExceeded):
            pass  # unplaced fields stay empty and flagged (FR-FORM-003)
    for p in proposals:
        if p["path"] and p["kind"] == "fill":
            value = fr.value_for(p["path"], prefs["contact"], profile, prefs)
            if p["confidence"] >= fr.FILL_THRESHOLD and value:
                p["value"] = value
            else:
                p["flag"] = "no value in your profile or settings" if not value else "low confidence: check this field"
        elif p["kind"] == "fill":
            p["flag"] = "not recognised: fill this yourself"
    await _save(conn, form_id, proposals, "classified")
    return {}


@handler("copilot.draft-answers", pool="gpu")
async def draft_answers(job: Job, conn) -> dict:
    """FR-FORM-004: a similar approved answer (similarity 0.85 or more) is offered first; otherwise the model
    drafts from the closest profile lines. A draft with a number not in its cited lines is dropped."""
    form_id, user_id = job.variables["form_id"], job.variables["user_id"]
    form = await _form(conn, form_id)
    proposals = list(form.proposals or [])
    questions = [p for p in proposals if p["kind"] == "question" and (p.get("label") or "").strip()]
    if not questions:
        await _save(conn, form_id, proposals, "drafted")
        return {}
    profile = await confirmed_profile(conn) or {"lines": [], "version": None}
    job_info = await job_facts(conn, str(form.job_id)) if form.job_id else {"title": None, "company": None}
    gateway, prompt = get_gateway(), get_prompts().get("draft_answer")
    vectors, model_id = await gateway.embed([q["label"] for q in questions], "query", user_id=user_id, trace_id=job.key)
    drafted = 0
    for q, vector in zip(questions, vectors):
        reuse = (await conn.execute(text(
            "SELECT answer_id, question, answer, 1 - (question_embedding <=> CAST(:v AS vector)) AS sim "
            "FROM approved_answer WHERE embedding_model_id = :m ORDER BY question_embedding <=> CAST(:v AS vector) LIMIT 1"),
            {"v": _vec(vector), "m": model_id})).first()
        if reuse is not None and float(reuse.sim) >= REUSE_SIMILARITY:
            q.update(value=reuse.answer, source="your approved answer", reused_from=str(reuse.answer_id),
                     similarity=round(float(reuse.sim), 3))
            continue
        if drafted >= MAX_DRAFTED or profile["version"] is None:
            q["flag"] = "write this answer yourself"
            continue
        lines = (await conn.execute(text(
            "SELECT p.item_id, p.data->>'title' AS title, p.data->>'text' AS line FROM profile_item_embedding e "
            "JOIN profile_item p USING (item_id) WHERE e.embedding_model_id = :m AND p.confirmed "
            "AND p.profile_version = :pv ORDER BY e.embedding <=> CAST(:v AS vector) LIMIT 4"),
            {"v": _vec(vector), "m": model_id, "pv": profile["version"]})).all()
        numbered = {i + 1: l for i, l in enumerate(lines)}
        body = (f"Job: {job_info['title'] or 'the role'} at {job_info['company'] or 'the company'}\n"
                f"Question: {q['label']}\nProfile lines:\n"
                + "\n".join(f"{i}. [{l.title}] {l.line}" for i, l in numbered.items()))
        try:
            result = await gateway.chat("AI_DraftAns", prompt.text, wrap_data(body), ANSWER_DRAFT, user_id=user_id,
                                        trace_id=job.key, prompt=prompt)
        except (LlmQueued, BudgetExceeded):
            q["flag"] = "the model is busy: write this answer yourself"
            continue
        drafted += 1
        cited = [numbered[i] for i in result["sources"] if i in numbered] or list(numbered.values())
        source_numbers = numbers(" ".join(f"{l.title} {l.line}" for l in cited)
                                 + f" {profile.get('years_experience') or 0:g}")
        if numbers(result["answer"]) - source_numbers:
            q["flag"] = "the draft used a figure not in your profile, so it was dropped: write this yourself"
            continue
        q.update(value=result["answer"].strip(), source="drafted from your profile",
                 sources=[str(l.item_id) for l in cited], confidence=0.8)
    await _save(conn, form_id, proposals, "drafted")
    return {}


@handler("copilot.detect-submit", pool="io")
async def detect_submit(job: Job, conn) -> dict:
    """AI_Detect: the extension watches the portal's own submit click (an event only, no values). From here on
    the form waits for the user's answer to "Did you submit?" (FR-FORM-007)."""
    await conn.execute(text("UPDATE application_form SET status = 'awaiting_submit' WHERE form_id = CAST(:f AS uuid) "
                            "AND status <> 'submitted'"), {"f": job.variables["form_id"]})
    return {}


@on_notify("AI_SendForm")
async def form_ready(job: Job, conn) -> dict:
    form = await _form(conn, job.variables["form_id"])
    filled = sum(1 for p in form.proposals or [] if p.get("value"))
    return {"filled": filled, "fields": len(form.proposals or [])}
