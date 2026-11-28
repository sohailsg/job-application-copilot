"""Handlers for the fit-check path (FRD 6.3). Process variables carry IDs only; text is read from the database."""
from __future__ import annotations

import json

from sqlalchemy import text

from .. import rules
from ..llm import LlmQueued, fit_to_budget, get_gateway, get_prompts, wrap_data
from ..userdata import section_of
from ..worker.handlers import LEARN_HOOKS, NOTIFY_HOOKS, add_inbox
from ..worker.runner import Job, handler
from .schemas import JOB_EXTRACTION, RERANK

NO_PROFILE = "no confirmed profile: upload and confirm a resume first"


async def _jd(conn, job_id):
    row = (await conn.execute(text(
        "SELECT job_id, raw_text, text_sha256, extraction FROM job_description WHERE job_id = CAST(:j AS uuid)"),
        {"j": job_id})).first()
    if row is None:
        raise LookupError(f"job {job_id} not found")
    return row


def _vec(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


@handler("copilot.extract-jd", pool="gpu")
async def extract_jd(job: Job, conn) -> dict:
    """AI_ExtractJD. Extraction is cached by text hash and prompt version (FR-AGENT-006)."""
    jd = await _jd(conn, job.variables["job_id"])
    prompt = get_prompts().get("extract_jd")
    cached = jd.extraction or {}
    if cached.get("prompt_sha256") == prompt.sha256 and cached.get("requirements"):
        get_gateway().log({"trace_id": job.key, "user_hash": "cache", "task_id": "AI_ExtractJD", "route": "cache",
                           "model_id": None, "latency_ms": 0, "validation": "ok", "cache_hit": True,
                           "tokens_in": 0, "tokens_out": 0, "prompt": prompt.ref()})
        return {}
    budget = 2800  # tokens; the task's max_input_tokens minus the prompt, kept in sync with llm_routes.yaml
    (body,), dropped = fit_to_budget([jd.raw_text], budget - len(prompt.text) // 3)
    if dropped:  # a single oversize text: cut it, the head of a posting holds the requirements
        body = jd.raw_text[: (budget - len(prompt.text) // 3) * 3]
    result = await get_gateway().chat("AI_ExtractJD", prompt.text, wrap_data(body), JOB_EXTRACTION,
                                      user_id=job.variables["user_id"], trace_id=job.key, prompt=prompt)
    result["prompt_sha256"] = prompt.sha256
    if not result.get("company"):  # "Title, Company, City" on the first line is the common posting header
        head = jd.raw_text.strip().splitlines()[0].split(",")
        result["company"] = head[1].strip() if len(head) >= 3 and len(head[1].strip()) <= 60 else None
    await conn.execute(text("UPDATE job_description SET extraction = CAST(:e AS jsonb), status = 'extracted' "
                            "WHERE job_id = CAST(:j AS uuid)"), {"e": json.dumps(result), "j": job.variables["job_id"]})
    return {}


@handler("copilot.compare", pool="gpu")
async def compare(job: Job, conn) -> dict:
    """AI_Compare: embed requirements, take the top 3 profile lines each (same embedding model only, HNSW),
    then let the model re-rank the uncertain ones. Without a model answer the similarity order stands."""
    job_id, user_id = job.variables["job_id"], job.variables["user_id"]
    jd = await _jd(conn, job_id)
    reqs = (jd.extraction or {}).get("requirements") or []
    if not reqs:
        raise ValueError("job has no extracted requirements")
    profile = (await conn.execute(text(
        "SELECT max(profile_version) AS v FROM candidate_profile WHERE status = 'confirmed'"))).first()
    if profile is None or profile.v is None:
        raise LookupError(NO_PROFILE)

    vectors, model_id = await get_gateway().embed([r["text"] for r in reqs], "query", user_id=user_id, trace_id=job.key)
    await conn.execute(text("DELETE FROM jd_requirement_embedding WHERE job_id = CAST(:j AS uuid)"), {"j": job_id})
    matches = []
    for i, (req, vector) in enumerate(zip(reqs, vectors)):
        literal = _vec(vector)
        await conn.execute(text(
            "INSERT INTO jd_requirement_embedding (job_id, user_id, requirement_text, level, embedding, embedding_model_id) "
            "VALUES (CAST(:j AS uuid), CAST(:u AS uuid), :t, :l, CAST(:v AS vector), :m)"),
            {"j": job_id, "u": user_id, "t": req["text"], "l": req["level"], "v": literal, "m": model_id})
        rows = (await conn.execute(text(
            "SELECT p.item_id, p.data->>'text' AS line, 1 - (e.embedding <=> CAST(:v AS vector)) AS sim "
            "FROM profile_item_embedding e JOIN profile_item p USING (item_id) "
            "WHERE e.embedding_model_id = :m AND p.confirmed AND p.profile_version = :pv "
            "ORDER BY e.embedding <=> CAST(:v AS vector) LIMIT 3"),
            {"v": literal, "m": model_id, "pv": profile.v})).all()
        cands = [{"item_id": str(r.item_id), "line": r.line, "sim": round(float(r.sim), 3)} for r in rows]
        sim = cands[0]["sim"] if cands else 0.0
        matches.append({"index": i, "text": req["text"], "level": req["level"], "candidates": cands,
                        "sim": sim, "best": 0 if cands else -1, "result": rules.result_from_similarity(sim)})

    gray = [m for m in matches if m["candidates"] and rules.GRAY_LOW <= m["sim"] < rules.MATCH]
    if gray:
        prompt = get_prompts().get("rerank")
        listing = "\n".join(f"Requirement {m['index']}: {m['text']}\n" + "\n".join(
            f"  {k}: {c['line']}" for k, c in enumerate(m["candidates"])) for m in gray)
        try:
            ranked = await get_gateway().chat("AI_Compare", prompt.text, wrap_data(listing), RERANK,
                                              user_id=user_id, trace_id=job.key, prompt=prompt)
            by_index = {m["index"]: m for m in gray}
            for r in ranked["results"]:
                m = by_index.get(r["requirement"])
                if m is None:
                    continue
                result = rules.apply_verdict(m["result"], r["verdict"])
                if result != m["result"] and 0 <= r["best"] < len(m["candidates"]):
                    m["result"], m["best"] = result, r["best"]  # raised: show the line the model pointed to
        except LlmQueued:
            pass  # fall back to similarity order (TDD 3.3 stage 6)

    await conn.execute(text(
        "UPDATE job_description SET extraction = extraction || CAST(:m AS jsonb) WHERE job_id = CAST(:j AS uuid)"),
        {"m": json.dumps({"matches": matches, "profile_version": profile.v, "embedding_model_id": model_id}), "j": job_id})
    return {"profile_version": profile.v}


@handler("copilot.check-applied", pool="io")
async def check_applied(job: Job, conn) -> dict:
    """AI_Check. The posting-closed check needs the single page fetch (later): until then closed is false."""
    row = (await conn.execute(text(
        "SELECT 1 FROM application_record WHERE job_id = CAST(:j AS uuid) LIMIT 1"), {"j": job.variables["job_id"]})).first()
    applied = row is not None
    if applied:
        await conn.execute(text("UPDATE job_description SET status = 'already_applied' WHERE job_id = CAST(:j AS uuid)"),
                           {"j": job.variables["job_id"]})
    return {"already_applied": applied, "closed": False, **({"band": "poor"} if applied else {})}


@handler("copilot.score-fit", pool="io")
async def score_fit(job: Job, conn) -> dict:
    """AI_Score: deterministic, no model. Writes the fit report once per (job, profile version)."""
    job_id = job.variables["job_id"]
    jd = await _jd(conn, job_id)
    ex = jd.extraction or {}
    matches = ex.get("matches")
    if not matches:
        raise ValueError("compare has not run for this job")
    years_row = (await conn.execute(text(
        "SELECT (data->>'years_experience')::numeric AS y FROM profile_item WHERE item_type = 'meta' AND confirmed "
        "ORDER BY profile_version DESC, created_at DESC LIMIT 1"))).first()
    years = float(years_row.y) if years_row and years_row.y is not None else 0.0
    score, eligible, band = rules.score_fit(matches, years, ex.get("min_experience_years"))
    points = (await conn.execute(text(
        "SELECT p.item_id, p.item_type, p.data, d.filename, max(1 - (pe.embedding <=> r.embedding)) AS sim "
        "FROM profile_item p JOIN profile_item_embedding pe USING (item_id) "
        "JOIN jd_requirement_embedding r ON r.job_id = CAST(:j AS uuid) AND r.embedding_model_id = pe.embedding_model_id "
        "LEFT JOIN source_document d ON d.doc_id = p.source_doc_id "
        "WHERE p.profile_version = :v AND p.confirmed AND p.item_type <> 'meta' "
        "GROUP BY p.item_id, p.item_type, p.data, d.filename ORDER BY sim DESC"),
        {"j": job_id, "v": ex["profile_version"]})).all()
    origin = {str(p.item_id): {"section": section_of(p.data, p.item_type), "source": p.filename} for p in points}
    used = {m["candidates"][m["best"]]["item_id"] for m in matches if m["best"] >= 0 and m["result"] != "gap"}
    related = [{"line": p.data.get("text"), "similarity": round(float(p.sim), 3), **origin[str(p.item_id)]}
               for p in points if str(p.item_id) not in used and p.item_type == "bullet" and float(p.sim) >= rules.PARTIAL]
    report = {"job_id": job_id, "title": ex.get("title"), "company": ex.get("company"), "band": band, "skill_score": score, "eligible": eligible,
              "years_experience": years, "min_experience_years": ex.get("min_experience_years"),
              "requirements": [{"text": m["text"], "level": m["level"], "result": m["result"], "similarity": m["sim"],
                                "evidence": ({**m["candidates"][m["best"]], **origin.get(m["candidates"][m["best"]]["item_id"], {})}
                                           if m["best"] >= 0 else None)} for m in matches],
              "related_points": related[:6],
              "gaps": [m["text"] for m in matches if m["result"] == "gap"]}
    await conn.execute(text(
        "INSERT INTO fit_report (user_id, job_id, profile_version, band, skill_score, eligible, report) "
        "VALUES (CAST(:u AS uuid), CAST(:j AS uuid), :v, :b, :s, :e, CAST(:r AS jsonb)) "
        "ON CONFLICT (job_id, profile_version) DO NOTHING"),
        {"u": job.variables["user_id"], "j": job_id, "v": ex["profile_version"], "b": band, "s": score,
         "e": eligible, "r": json.dumps(report)})
    await conn.execute(text("UPDATE job_description SET status = 'reported' WHERE job_id = CAST(:j AS uuid)"), {"j": job_id})
    return {"band": band, "skill_score": score}


NOTIFY_KIND = {"AI_SendStrong": "fit_report", "AI_SendPartial": "fit_report", "AI_SendPoor": "fit_report",
               "AI_SendDraft": "draft_profile", "AI_SendResume": "resume_response", "AI_SendForm": "form_fill",
               "AI_SendCheck": "submission_check", "AI_SendRem": "follow_up_reminder", "AI_Notify": "outcome"}
REF_KEYS = {"band", "outcome_type", "ats_score"}


def _ref(variables: dict) -> dict:
    return {k: v for k, v in variables.items() if k.endswith("_id") or k in REF_KEYS}


@handler("copilot.notify", pool="io")
async def notify(job: Job, conn) -> dict:
    """Hold the event in the user's inbox; the client reads it in order (FR-ORCH-006). Some send tasks first
    prepare what they announce (the follow-up draft, the final resume version): see NOTIFY_HOOKS."""
    ref = _ref(job.variables)
    hook = NOTIFY_HOOKS.get(job.element_id)
    if hook is not None:
        extra = await hook(job, conn)
        if extra is None:  # the hook decided nothing is to be announced (for example a closed application)
            return {}
        ref.update(extra)
    await add_inbox(conn, job.variables["user_id"], NOTIFY_KIND.get(job.element_id, "notice"), ref)
    return {}


SIGNAL = {"AI_LearnJD": "fit_result", "AI_LearnSkip": "skip", "AI_LearnNR": "no_response", "AI_LearnOut": "outcome",
          "AI_Learn": "edit", "AI_LearnAns": "approved_answers"}


@handler("copilot.learn", pool="io")
async def learn(job: Job, conn) -> dict:
    """Learn tasks: record one signal per event; some also store what was learned (LEARN_HOOKS)."""
    ref = _ref(job.variables)
    hook = LEARN_HOOKS.get(job.element_id)
    if hook is not None:
        ref.update(await hook(job, conn) or {})
    if job.variables.get("reason"):
        ref["reason"] = str(job.variables["reason"])[:300]
    await conn.execute(text(
        "INSERT INTO learning_signal (user_id, type, ref) VALUES (CAST(:u AS uuid), :t, CAST(:r AS jsonb))"),
        {"u": job.variables["user_id"], "t": SIGNAL.get(job.element_id, job.element_id), "r": json.dumps(ref)})
    return {}
