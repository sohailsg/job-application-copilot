"""Handlers for ToBe2, the resume engine (FRD 6.3, FR-RESUME-001 to 011).

One resume_version row is one tailoring cycle. Process variables carry IDs and the loop counters only; the
working draft lives in resume_version.meta, the best-scoring draft in resume_version.blocks.

  AI_Analyze   layout-analyze  inspect the uploaded resume file, list what an ATS would trip on
  AI_Map       map-profile     rank confirmed profile lines against the job's requirement embeddings
  AI_Draft     draft-resume    the model rewrites the selected lines; the grounding check keeps only supported ones
  AI_Layout    layout-analyze  plain text, standard headings, length limit
  AI_Rule      ats-score       keyword, skill and format score; keeps the best draft
  AI_Improve   draft-resume    adds profile lines that cover missing keywords (no model call)
  AI_SendResume notify hook    marks the cycle ready for review
  AI_Learn     learn hook      one edit_record per changed line
  AI_SaveFinal save-resume     Markdown, PDF and DOCX, written atomically
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from sqlalchemy import text

from .. import config
from ..llm import BudgetExceeded, LlmQueued, get_gateway, get_prompts, wrap_data
from ..match.schemas import RESUME_DRAFT
from ..rules import resume as rr
from ..userdata import confirmed_profile, job_facts, preferences
from ..worker.handlers import add_inbox, on_learn, on_notify
from ..worker.runner import Job, handler

MAX_LINES, SHORT_LINES = 10, 7
MIN_RELEVANCE = 0.45
SECTION_HEADING = {"experience": "Experience", "project": "Projects", "education": "Education",
                   "skill_use": "Skill Highlights", "achievement": "Achievements",
                   "certification": "Certifications", "activity": "Activities", "other": "Additional"}
AS_WRITTEN = ("education", "achievement", "certification", "activity", "other")  # never sent for rewording
SIDE_LINES = 2  # per section for achievements, certifications, activities and other: they have their own space


async def _row(conn, resume_id: str):
    row = (await conn.execute(text(
        "SELECT resume_id, job_id, cycle_no, ats_score, status, blocks, meta, profile_version FROM resume_version "
        "WHERE resume_id = CAST(:r AS uuid)"), {"r": resume_id})).first()
    if row is None:
        raise LookupError(f"resume {resume_id} not found")
    return row


async def _save_meta(conn, resume_id: str, meta: dict, **columns) -> None:
    sets = ", ".join(f"{k} = :{k}" if k != "blocks" else "blocks = CAST(:blocks AS jsonb)" for k in columns)
    params = {"r": resume_id, "m": json.dumps(meta), **{k: json.dumps(v) if k == "blocks" else v
                                                         for k, v in columns.items()}}
    await conn.execute(text(f"UPDATE resume_version SET meta = CAST(:m AS jsonb){', ' + sets if sets else ''} "
                            "WHERE resume_id = CAST(:r AS uuid)"), params)


def _feedback(meta: dict) -> str:
    return " ".join(meta.get("feedback") or []).lower()


# -- AI_Analyze and AI_Layout ---------------------------------------------------------------------------------
NONSTANDARD = {"work experience": "Experience", "professional experience": "Experience", "employment history":
               "Experience", "technical skills": "Skills", "key skills": "Skills", "academic projects": "Projects",
               "personal projects": "Projects", "qualifications": "Education", "academic background": "Education",
               "career objective": "Summary", "objective": "Summary", "profile": "Summary"}


def inspect_file(data: bytes, kind: str) -> list[str]:
    """FR-RESUME-002: what in the uploaded file hurts ATS parsing. The export fixes each of these."""
    found: list[str] = []
    text_lines: list[str] = []
    if kind == "pdf":
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        fonts, right_blocks, images = set(), 0, 0
        for page in doc:
            text_lines += page.get_text().splitlines()
            images += len(page.get_images())
            fonts |= {f[3] for f in page.get_fonts()}
            width = page.rect.width
            right_blocks += sum(1 for b in page.get_text("blocks") if b[0] > width * 0.45 and len(b[4].strip()) > 25)
        if doc.page_count > 2:
            found.append(f"Shortened from {doc.page_count} pages")
        if right_blocks >= 3:
            found.append("Converted a two-column layout to a single column")
        if images:
            found.append(f"Removed {images} image(s); text inside images cannot be read by an ATS")
        if len(fonts) > 3:
            found.append(f"Reduced {len(fonts)} fonts to one standard font")
    elif kind == "docx":
        import io
        import docx
        document = docx.Document(io.BytesIO(data))
        text_lines = [p.text for p in document.paragraphs]
        if document.tables:
            found.append(f"Converted {len(document.tables)} table(s) to plain text")
        if document.inline_shapes:
            found.append(f"Removed {len(document.inline_shapes)} image(s)")
    else:
        text_lines = data.decode("utf-8", errors="replace").splitlines()
    for line in text_lines:
        key = line.strip().strip(":").lower()
        if key in NONSTANDARD:
            found.append(f"Renamed heading '{line.strip().strip(':')}' to '{NONSTANDARD[key]}'")
    return sorted(set(found), key=found.index)


@handler("copilot.layout-analyze", pool="io")
async def layout(job: Job, conn) -> dict:
    row = await _row(conn, job.variables["resume_id"])
    meta = dict(row.meta)
    if job.element_id == "AI_Analyze":
        changes = ["Single column, one standard font, plain text, standard headings "
                   "(Summary, Experience, Projects, Skills, Education)"]
        doc = (await conn.execute(text(
            "SELECT storage_path, mime FROM source_document WHERE parse_status LIKE 'parsed:%' "
            "ORDER BY created_at DESC LIMIT 1"))).first()
        if doc is None:
            changes.append("No uploaded resume file: the layout is built from your confirmed profile")
        else:
            try:
                data = (Path(config.copilot_home()) / "files" / doc.storage_path).read_bytes()
                changes += inspect_file(data, doc.mime)
            except Exception as error:  # noqa: BLE001 - a file we cannot inspect does not stop tailoring
                changes.append(f"Could not inspect the uploaded file ({type(error).__name__})")
        meta["layout_changes"] = changes
        meta["rounds"] = []
        await _save_meta(conn, job.variables["resume_id"], meta, status="drafting")
        return {"iterations": 0}
    # AI_Layout: re-check every draft before it is scored (FR-RESUME-005)
    profile = await confirmed_profile(conn)
    ranking = (meta.get("mapping") or {}).get("ranking", {})
    fixed, changes = rr.check_layout(meta["working"], profile["years_experience"] if profile else 0, ranking)
    meta["working"] = fixed
    meta["layout_changes"] = list(dict.fromkeys((meta.get("layout_changes") or []) + changes))
    await _save_meta(conn, job.variables["resume_id"], meta)
    return {}


# -- AI_Map ---------------------------------------------------------------------------------------------------
@handler("copilot.map-profile", pool="io")
async def map_profile(job: Job, conn) -> dict:
    """FR-RESUME-003. relevance = similarity to the closest job requirement x acceptance factor from earlier
    edits. Recency is not scored: profile lines carry no reliable dates yet. Ties are broken by item id."""
    row = await _row(conn, job.variables["resume_id"])
    meta = dict(row.meta)
    profile = await confirmed_profile(conn)
    if profile is None:
        raise LookupError("no confirmed profile")
    sims = {str(r.item_id): float(r.sim) for r in (await conn.execute(text(
        "SELECT p.item_id, max(1 - (pe.embedding <=> r.embedding)) AS sim FROM profile_item p "
        "JOIN profile_item_embedding pe USING (item_id) "
        "JOIN jd_requirement_embedding r ON r.job_id = CAST(:j AS uuid) AND r.embedding_model_id = pe.embedding_model_id "
        "WHERE p.profile_version = :v AND p.confirmed AND p.item_type <> 'meta' GROUP BY p.item_id"),
        {"j": job.variables["job_id"], "v": profile["version"]})).all()}
    if not sims:
        raise ValueError("the job has no requirement embeddings: run the fit check first")
    # acceptance factor: lines the user deleted from earlier tailored resumes count less (FR-RESUME-003)
    removed = {r.item for r in (await conn.execute(text(
        "SELECT before->>'item_id' AS item FROM edit_record WHERE after->>'text' = ''"))).all()}
    ranking = {i: round(s * (0.7 if i in removed else 1.0), 4) for i, s in sims.items()}
    newest_doc = (await conn.execute(text(
        "SELECT doc_id FROM source_document WHERE parse_status LIKE 'parsed:%' ORDER BY created_at DESC LIMIT 1"))).first()
    fit = await job_facts(conn, job.variables["job_id"])
    evidence = {(m["candidates"][m["best"]]["item_id"]) for m in fit["matches"]
                if m.get("best", -1) >= 0 and m.get("candidates")}

    def key(line):
        return (-(1 if line["item_id"] in evidence else 0), -ranking.get(line["item_id"], 0), line["item_id"])

    limit = SHORT_LINES if "short" in _feedback(meta) else MAX_LINES
    body = [l for l in profile["lines"] if l["section"] not in AS_WRITTEN]
    chosen = [l for l in sorted(body, key=key) if ranking.get(l["item_id"], 0) >= MIN_RELEVANCE
              or l["item_id"] in evidence][:limit]
    for section in ("achievement", "certification", "activity", "other"):
        side = sorted((l for l in profile["lines"] if l["section"] == section), key=key)
        chosen += [l for l in side if ranking.get(l["item_id"], 0) >= MIN_RELEVANCE or l["item_id"] in evidence
                   or section in ("achievement", "certification")][:SIDE_LINES]
    chosen += [l for l in profile["lines"] if l["section"] == "education"]
    for l in chosen:
        l["relevance"] = ranking.get(l["item_id"], 0)
        l["extra"] = bool(newest_doc and l["source_doc_id"] and l["source_doc_id"] != str(newest_doc.doc_id))
    skills = sorted(profile["skills"], key=lambda s: (-ranking.get(s["item_id"], 0), s["item_id"]))[:15]
    meta["mapping"] = {"lines": chosen, "skills": [s["text"] for s in skills], "ranking": ranking}
    meta["drafted"], meta["removed"] = {}, []
    await _save_meta(conn, job.variables["resume_id"], meta, profile_version=profile["version"])
    return {}


# -- AI_Draft and AI_Improve ----------------------------------------------------------------------------------
def build_blocks(mapping: dict, drafted: dict, summary: str, contact: dict, feedback: str) -> dict:
    groups: dict[tuple[str, str], list] = {}
    for line in mapping["lines"]:
        d = drafted.get(line["item_id"], {})
        shown, original, title = d.get("text", line["text"]), line["text"], line["title"]
        if line["section"] == "skill_use":  # the entry is already headed by the skill name
            shown, original = shown.removeprefix(f"{title}: "), original.removeprefix(f"{title}: ")
        if title == SECTION_HEADING[line["section"]]:
            title = ""  # no sub-heading that only repeats the section heading
        bullet = {"text": shown, "original": original, "sources": [line["item_id"]],
                  "status": d.get("status", "original"), "extra": line.get("extra", False)}
        groups.setdefault((line["section"], title), []).append(bullet)
    head = ["project", "experience"] if "project" in feedback and "first" in feedback else ["experience", "project"]
    order = head + ["skill_use", "education", "certification", "achievement", "activity", "other"]
    sections = []
    for section in order:
        entries = [{"title": title, "bullets": bullets} for (s, title), bullets in groups.items() if s == section]
        if entries:
            sections.append({"heading": SECTION_HEADING[section], "entries": entries})
    return {"contact": {k: v for k, v in contact.items() if v}, "summary": summary, "sections": sections,
            "skills": mapping["skills"]}


def fallback_summary(profile: dict, skills: list[str]) -> str:
    who = profile.get("current_title") or "Professional"
    years = profile.get("years_experience") or 0
    head = f"{who} with {years:g} years of experience." if years else f"{who}."
    return head + (f" Skilled in {', '.join(skills[:5])}." if skills else "")


def ground_draft(result: dict, numbered: dict[int, dict], profile: dict) -> tuple[dict, dict | None, list[dict]]:
    """Apply the grounding check to a model draft. Returns {item_id: drafted line}, the summary (or None when it
    failed the check) and the removed statements with their reasons."""
    drafted, removed = {}, []
    for entry in result.get("lines", []):
        line = numbered.get(entry["id"])
        if line is None:
            continue
        new = " ".join(entry["text"].split())
        new = new.removeprefix(f"[{line['title']}]").strip() or line["text"]  # the model may echo the list label
        bad = rr.unsupported(new, f"{line['title']} {line['text']}")
        if not bad and rr.numbers(line["text"]) - rr.numbers(new):
            new = line["text"]  # a rewrite that loses a figure is worse than the user's own line
        if bad:
            removed.append({"text": new, "item_id": line["item_id"],
                            "reason": "not in your profile line: " + ", ".join(bad[:4])})
            drafted[line["item_id"]] = {"text": line["text"], "status": "original"}
        else:
            drafted[line["item_id"]] = {"text": new, "status": "rewritten" if new != line["text"] else "original"}
    summary = result.get("summary") or {}
    cited = [numbered[i] for i in summary.get("sources", []) if i in numbered]
    source = " ".join(f"{l['title']} {l['text']}" for l in cited) + " " + profile["skills_text"] + \
        f" {profile.get('current_title') or ''} {profile['years_experience']:g} years"
    text_ = " ".join((summary.get("text") or "").split())
    bad = rr.unsupported(text_, source) if text_ else ["empty"]
    if not cited or bad:
        if text_:
            removed.append({"text": text_, "item_id": None,
                            "reason": "summary not supported by the cited lines: " + ", ".join((bad or ["no sources"])[:4])})
        return drafted, None, removed
    return drafted, {"text": text_, "sources": [l["item_id"] for l in cited]}, removed


@handler("copilot.draft-resume", pool="gpu")
async def draft_resume(job: Job, conn) -> dict:
    resume_id = job.variables["resume_id"]
    row = await _row(conn, resume_id)
    meta = dict(row.meta)
    profile = await confirmed_profile(conn)
    mapping = meta["mapping"]
    if job.element_id == "AI_Improve":
        return await _improve(conn, resume_id, meta, profile, int(job.variables.get("iterations") or 0))

    fit = await job_facts(conn, job.variables["job_id"])
    drafted = meta.get("drafted") or {}
    todo = [l for l in mapping["lines"] if l["section"] not in AS_WRITTEN and l["item_id"] not in drafted]
    need_summary = not meta.get("summary")
    removed = meta.get("removed") or []
    if todo or need_summary:
        lines_for_model = todo or [l for l in mapping["lines"] if l["section"] not in AS_WRITTEN]
        numbered = {i + 1: l for i, l in enumerate(lines_for_model)}
        listing = "\n".join(f"{i}. [{l['title']}] {l['text']}" for i, l in numbered.items())
        keywords = "; ".join(r["text"] for r in fit["requirements"])
        focus = "; ".join(meta.get("focus") or [])
        body = (f"Job: {fit['title'] or 'role'} at {fit['company'] or 'the company'}\nJob keywords: {keywords}\n"
                + (f"Keywords still missing: {focus}\n" if focus else "")
                + (f"User feedback: {' / '.join(meta.get('feedback') or [])}\n" if meta.get("feedback") else "")
                + f"Skills: {profile['skills_text']}\nLines:\n{listing}")
        prompt = get_prompts().get("draft_resume")
        try:
            result = await get_gateway().chat("AI_Draft", prompt.text, wrap_data(body), RESUME_DRAFT,
                                              user_id=job.variables["user_id"], trace_id=job.key, prompt=prompt)
            new, summary, gone = ground_draft(result, numbered, profile)
            meta["model_used"] = True
        except (LlmQueued, BudgetExceeded):
            # Deterministic fallback (TDD 3.3): keep the confirmed lines as written.
            new, summary, gone = {l["item_id"]: {"text": l["text"], "status": "original"} for l in todo}, None, []
            meta["model_used"] = False
        if todo:
            drafted.update({k: v for k, v in new.items() if k in {l["item_id"] for l in todo}})
        removed += gone
        if need_summary:
            meta["summary"] = summary or {"text": fallback_summary(profile, mapping["skills"]), "sources": []}
    prefs = await preferences(conn)
    meta["drafted"], meta["removed"] = drafted, removed
    meta["working"] = build_blocks(mapping, drafted, meta["summary"]["text"], prefs["contact"], _feedback(meta))
    await _save_meta(conn, resume_id, meta)
    return {}


async def _improve(conn, resume_id: str, meta: dict, profile: dict, iterations: int) -> dict:
    """FR-RESUME-007 Improve: add confirmed profile lines and skills that cover the missing keywords. Only facts
    from the profile can raise the score, so a real gap stays a gap."""
    mapping = meta["mapping"]
    have = {l["item_id"] for l in mapping["lines"]}
    missing = meta.get("missing_keywords") or []
    added = []
    for req in missing:
        req_words = {w for w in rr.words(req) if len(w) > 2}
        for line in profile["lines"]:
            if line["item_id"] in have or line["section"] == "education":
                continue
            if req_words and len(req_words & set(rr.words(line["text"]))) / len(req_words) >= 0.5:
                line = {**line, "relevance": mapping["ranking"].get(line["item_id"], 0), "extra": True}
                mapping["lines"].insert(len([l for l in mapping["lines"] if l["section"] != "education"]), line)
                have.add(line["item_id"])
                added.append(line["text"])
        for skill in profile["skills"]:
            if skill["text"] not in mapping["skills"] and rr.covered(req, set(rr.words(skill["text"]))):
                mapping["skills"].append(skill["text"])
                added.append(skill["text"])
    meta["focus"] = missing
    meta.setdefault("improvements", []).append({"round": iterations + 1, "added": added, "missing": missing})
    await _save_meta(conn, resume_id, meta)
    return {"iterations": iterations + 1}


# -- AI_Rule --------------------------------------------------------------------------------------------------
@handler("copilot.ats-score", pool="io")
async def ats_score(job: Job, conn) -> dict:
    resume_id = job.variables["resume_id"]
    row = await _row(conn, resume_id)
    meta = dict(row.meta)
    fit = await job_facts(conn, job.variables["job_id"])
    profile = await confirmed_profile(conn)
    result = rr.ats_score(meta["working"], fit["requirements"], profile["years_experience"] if profile else 0)
    meta["missing_keywords"] = result["missing_keywords"]
    meta.setdefault("rounds", []).append({"iteration": int(job.variables.get("iterations") or 0),
                                          "ats_score": result["ats_score"]})
    target = int(meta.get("ats_target") or 80)
    if row.ats_score is None or result["ats_score"] > row.ats_score:
        meta["score"] = result
        await _save_meta(conn, resume_id, meta, blocks=meta["working"], ats_score=result["ats_score"])
        best = result["ats_score"]
    else:
        await _save_meta(conn, resume_id, meta)
        best = row.ats_score
    return {"ats_score": best, "ats_target": target}


@on_notify("AI_SendResume")
async def resume_ready(job: Job, conn) -> dict:
    row = await _row(conn, job.variables["resume_id"])
    meta = dict(row.meta)
    meta["below_target"] = (row.ats_score or 0) < int(meta.get("ats_target") or 80)
    meta["iterations"] = int(job.variables.get("iterations") or 0)
    await _save_meta(conn, job.variables["resume_id"], meta, status="ready")
    return {"ats_score": row.ats_score}


# -- AI_Learn and AI_SaveFinal (after "Resume approved") -------------------------------------------------------
def _bullets(blocks: dict) -> dict[str, tuple[str, str]]:
    return {b["sources"][0]: (s["heading"], b["text"]) for s in blocks.get("sections", [])
            for e in s.get("entries", []) for b in e.get("bullets", []) if b.get("sources")}


@on_learn("AI_Learn")
async def learn_edits(job: Job, conn) -> dict:
    """FR-RESUME-010: one edit_record per changed line, with its section."""
    row = await _row(conn, job.variables["resume_id"])
    final = (row.meta or {}).get("final")
    if not final:
        return {"edits": 0}
    before, after = _bullets(row.blocks), _bullets(final)
    changes = [(item, before[item][0], before[item][1], after.get(item, (None, ""))[1])
               for item in before if before[item][1] != after.get(item, (None, ""))[1]]
    if (row.blocks.get("summary") or "") != (final.get("summary") or ""):
        changes.append((None, "Summary", row.blocks.get("summary") or "", final.get("summary") or ""))
    for item, section, old, new in changes:
        await conn.execute(text(
            "INSERT INTO edit_record (user_id, resume_id, before, after, section) VALUES (CAST(:u AS uuid), "
            "CAST(:r AS uuid), CAST(:b AS jsonb), CAST(:a AS jsonb), :s)"),
            {"u": job.variables["user_id"], "r": job.variables["resume_id"], "s": section,
             "b": json.dumps({"item_id": item, "text": old}), "a": json.dumps({"item_id": item, "text": new})})
    return {"edits": len(changes)}


def _write_atomic(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    return part


@handler("copilot.save-resume", pool="io")
async def save_resume(job: Job, conn) -> dict:
    """FR-RESUME-011: Company_Role_Name_YYYYMMDD in Markdown, PDF and DOCX. The files are written as .part
    first and renamed only after every one was written; the row is marked approved in the same transaction,
    so a failed write leaves no approved version."""
    from . import render

    resume_id, user_id = job.variables["resume_id"], job.variables["user_id"]
    row = await _row(conn, resume_id)
    if row.status == "approved":
        return {}
    final = (row.meta or {}).get("final") or row.blocks
    fit = await job_facts(conn, str(row.job_id))
    prefs = await preferences(conn)
    final["contact"] = {k: v for k, v in prefs["contact"].items() if v} or final.get("contact", {})
    stem = rr.file_stem(fit["company"], fit["title"], prefs["contact"].get("full_name"), date.today())
    if row.cycle_no > 1:
        stem = f"{stem}_v{row.cycle_no}"
    folder = Path(config.copilot_home()) / "files" / str(user_id) / "resumes"
    outputs = {"md": render.markdown(final).encode("utf-8"), "pdf": render.pdf_bytes(final),
               "docx": render.docx_bytes(final)}
    parts = {ext: _write_atomic(folder / f"{stem}.{ext}", data) for ext, data in outputs.items()}
    refs = {"stem": stem, **{ext: f"{user_id}/resumes/{stem}.{ext}" for ext in outputs}}
    await conn.execute(text(
        "UPDATE resume_version SET status = 'approved', file_refs = CAST(:f AS jsonb) WHERE resume_id = CAST(:r AS uuid)"),
        {"f": json.dumps(refs), "r": resume_id})
    await conn.execute(text("UPDATE job_description SET status = 'resume_approved' WHERE job_id = :j"), {"j": row.job_id})
    for ext, part in parts.items():
        os.replace(part, folder / f"{stem}.{ext}")
    await add_inbox(conn, user_id, "resume_saved", {"resume_id": resume_id, "job_id": str(row.job_id)})
    return {}
