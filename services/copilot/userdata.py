"""Reads shared by the resume, form and tracking workers: user preferences and the confirmed profile.
Every function takes a connection opened with user_tx, so row-level security limits it to one user."""
from __future__ import annotations

import json

from sqlalchemy import text

DEFAULT_PREFS = {"contact": {}, "ats_target": 80, "followup_wait_days": 21, "second_wait_days": 14,
                 "demo_wait_minutes": 0, "notice_period": ""}


async def preferences(conn) -> dict:
    row = (await conn.execute(text("SELECT preferences FROM user_preference LIMIT 1"))).first()
    prefs = {**DEFAULT_PREFS, **(row.preferences if row else {})}
    prefs["contact"] = {**(prefs.get("contact") or {})}
    return prefs


async def save_preferences(conn, user_id, prefs: dict) -> None:
    await conn.execute(text(
        "INSERT INTO user_preference (user_id, preferences, updated_at) VALUES (CAST(:u AS uuid), CAST(:p AS jsonb), now()) "
        "ON CONFLICT (user_id) DO UPDATE SET preferences = EXCLUDED.preferences, updated_at = now()"),
        {"u": str(user_id), "p": json.dumps(prefs)})


SECTIONS = ("experience", "project", "education", "skill_use", "achievement", "certification", "activity", "other")


def section_of(data: dict, kind: str) -> str:
    """Which part of the profile a point belongs to. Older rows (and the seed) carry no section: infer it."""
    if kind == "skill":
        return "skill"
    section = data.get("section")
    if section in SECTIONS:
        return section
    title = (data.get("title") or "").lower()
    if any(w in title for w in ("education", "university", "college", "b.tech", "degree", "school")):
        return "education"
    return "experience" if "," in title or " at " in title else "project"


async def confirmed_profile(conn) -> dict | None:
    """The newest confirmed profile: lines with their sections, skills, years and a few derived facts."""
    head = (await conn.execute(text(
        "SELECT max(profile_version) AS v FROM candidate_profile WHERE status = 'confirmed'"))).first()
    if head is None or head.v is None:
        return None
    rows = (await conn.execute(text(
        "SELECT item_id, item_type, source_doc_id, data FROM profile_item WHERE profile_version = :v AND confirmed "
        "ORDER BY created_at, item_id"), {"v": head.v})).all()
    lines, skills, years = [], [], 0.0
    for r in rows:
        if r.item_type == "meta":
            years = float(r.data.get("years_experience") or 0)
            continue
        if r.item_type == "skill":
            skills.append({"item_id": str(r.item_id), "text": r.data.get("text", "")})
            continue
        lines.append({"item_id": str(r.item_id), "title": r.data.get("title") or "", "text": r.data.get("text", ""),
                      "section": section_of(r.data, r.item_type),
                      "source_doc_id": str(r.source_doc_id) if r.source_doc_id else None})
    experience = [l for l in lines if l["section"] == "experience"]
    education = [l for l in lines if l["section"] == "education"]
    first_title = experience[0]["title"] if experience else ""
    role, _, company = first_title.partition(",") if "," in first_title else first_title.partition(" at ")
    return {"version": head.v, "years_experience": years, "lines": lines, "skills": skills,
            "current_title": role.strip() or None, "current_company": company.strip() or None,
            "education": (education[0]["text"] if education else None),
            "skills_text": ", ".join(s["text"] for s in skills)}


async def job_facts(conn, job_id: str) -> dict:
    row = (await conn.execute(text(
        "SELECT job_id, raw_text, status, extraction FROM job_description WHERE job_id = CAST(:j AS uuid)"),
        {"j": job_id})).first()
    if row is None:
        raise LookupError(f"job {job_id} not found")
    ex = row.extraction or {}
    return {"job_id": str(row.job_id), "title": ex.get("title"), "company": ex.get("company"),
            "requirements": ex.get("requirements") or [], "matches": ex.get("matches") or [],
            "min_experience_years": ex.get("min_experience_years"), "status": row.status, "raw_text": row.raw_text}
