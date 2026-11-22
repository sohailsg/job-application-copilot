#!/usr/bin/env python3
"""End-to-end acceptance run (PLAN section 7) over the real API, engine, workers and model.

Run from the repository root with the stack up:  python scripts/e2e-check.py
Standard library only. Takes about 6 to 8 minutes on the 4 GB GPU (waits are set to 1 minute in demo mode).
Journey: seeded profile -> fit report -> tailored resume (grounding, ATS score, files) -> form fill (no password
field accepted) -> submit -> logged application -> follow-up reminder -> no response; plus withdraw and reply paths.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

API = "http://localhost:8000"
STAMP = str(int(time.time()))
EMAIL, PW = f"e2e-{STAMP}@e2e.test", "e2e-check-password"
FAILS = []
TOKEN = None


def call(method, path, body=None, key=None, raw=False):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    if method == "POST":
        headers["Idempotency-Key"] = key or uuid.uuid4().hex
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            content = r.read()
            return r.status, (content if raw else json.loads(content or b"{}"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        FAILS.append(name)
    return ok


def wait(fn, seconds, every=3):
    end = time.time() + seconds
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return None


JD = ("Data Analyst, Acme Retail, Pune (hybrid). We need 1+ years of experience. Required: SQL, Python, data "
      "visualisation with a BI tool, building reports for business users. Nice to have: experience with streaming "
      "data pipelines, basic machine learning.")

# -- account, settings, profile ---------------------------------------------------------------------------
call("POST", "/v1/auth/signup", {"email": EMAIL, "password": PW})
status, session = call("POST", "/v1/auth/signin", {"email": EMAIL, "password": PW})
TOKEN = session["token"]
subprocess.run(["docker", "compose", "exec", "-T", "copilot-worker", "python", "-m", "copilot.profile.seed", EMAIL],
               check=True, capture_output=True)
status, _ = call("PUT", "/v1/preferences", {
    "contact": {"full_name": "Asha Verma", "email": "asha@example.test", "phone": "9876543210", "location": "Pune",
                "linkedin": "", "github": "", "portfolio": ""}, "ats_target": 70, "followup_wait_days": 21,
    "second_wait_days": 14, "demo_wait_minutes": 1, "notice_period": "30 days"})
check("preferences saved", status == 200)
status, prof = call("GET", "/v1/profile")
check("confirmed profile visible", prof.get("confirmed_version") is not None)

# -- fit report -------------------------------------------------------------------------------------------
status, job = call("POST", "/v1/jobs", {"text": JD})
job_id = job["job_id"]
fit = wait(lambda: call("GET", f"/v1/jobs/{job_id}/fit")[1].get("fit_report"), 240)
check("fit report arrives", bool(fit))
check("fit report names the company", bool(fit) and fit.get("company") == "Acme Retail", str(fit and fit.get("company")))
check("fit band is strong", bool(fit) and fit["band"] == "strong", str(fit and fit["band"]))

# -- resume cycle 1 ---------------------------------------------------------------------------------------
status, req = call("POST", f"/v1/jobs/{job_id}/resume-requests", {})
resume_id = req.get("resume_id")
check("resume request accepted", status == 202 and bool(resume_id))
r1 = wait(lambda: (lambda r: r if r["status"] == "ready" else None)(call("GET", f"/v1/resumes/{resume_id}")[1]), 480, 5)
check("resume reaches review", bool(r1))
if r1:
    sc = r1["score"]
    check("ATS breakdown sums to the score", sum(sc["score_breakdown"].values()) == r1["ats_score"])
    check("score is labelled an estimate", sc["likelihood_label"] == "Estimate, not a guarantee")
    check("improve loop never exceeds 3 rounds", (r1["iterations"] or 0) <= 3, str(r1["iterations"]))
    check("layout changes are listed", len(r1["layout_changes"]) >= 1)
    texts = [b["text"] for s in r1["blocks"]["sections"] for e in s["entries"] for b in e["bullets"]]
    check("resume has experience lines", len(texts) >= 3, str(len(texts)))
    check("no figure outside the profile (no 40%)", not any("40%" in t and "40,000" not in t for t in texts))

    # revise keeps cycle 1 and carries feedback (FR-RESUME-001)
    status, rev = call("POST", f"/v1/resumes/{resume_id}/revise", {"feedback": "shorter summary"})
    check("revise starts cycle 2", status == 202 and rev.get("cycle_no") == 2, str(rev))
    resume2 = rev.get("resume_id")
    r2 = wait(lambda: (lambda r: r if r["status"] == "ready" else None)(call("GET", f"/v1/resumes/{resume2}")[1]), 480, 5)
    check("cycle 2 reaches review", bool(r2))
    check("cycle 1 stays stored as superseded", call("GET", f"/v1/resumes/{resume_id}")[1]["status"] == "superseded")
    check("feedback carried", bool(r2) and r2["feedback"] == ["shorter summary"])

    # approve with one edit (FR-RESUME-010, 011)
    target = r2 or r1
    first = target["blocks"]["sections"][0]["entries"][0]["bullets"][0]
    status, _ = call("POST", f"/v1/resumes/{target['resume_id']}/approve",
                     {"bullets": {first["sources"][0]: first["text"] + " (reviewed)"}})
    check("approve accepted", status == 202)
    done = wait(lambda: (lambda r: r if r["status"] == "approved" else None)(call("GET", f"/v1/resumes/{target['resume_id']}")[1]), 120)
    check("resume approved and saved", bool(done))
    if done:
        check("three files exist", sorted(done["files"]) == ["docx", "md", "pdf"], str(done["files"]))
        check("file name has company, role and date", done["file_stem"].startswith("Acme-Retail_Data-Analyst"), done["file_stem"])
        for fmt, magic in (("pdf", b"%PDF-"), ("docx", b"PK"), ("md", b"#")):
            s, data = call("GET", f"/v1/resumes/{target['resume_id']}/files/{fmt}", raw=True)
            check(f"download {fmt}", s == 200 and data.startswith(magic))
        s, learning = call("GET", "/v1/learning")
        check("edit record stored", any("(reviewed)" in (e["after"] or "") for e in learning["edits"]))
        check("revise feedback signal stored", learning["signal_counts"].get("revise_feedback", 0) >= 1)

# -- form fill --------------------------------------------------------------------------------------------
fields = [{"field_id": "n", "label": "Full name *", "type": "text"}, {"field_id": "e", "label": "Email address", "type": "email"},
          {"field_id": "p", "label": "Mobile number", "type": "tel"}, {"field_id": "pw", "label": "Password", "type": "password"},
          {"field_id": "otp", "label": "Enter the OTP", "type": "text"}, {"field_id": "np", "label": "Notice period", "type": "text"},
          {"field_id": "q", "label": "Describe a project where you used data pipelines", "type": "textarea"}]
status, form = call("POST", "/v1/applications/forms", {"page_url": "https://jobs.acme.test/apply/7?utm_source=x", "job_id": job_id, "fields": fields})
form_id = form.get("form_id")
check("form accepted, secrets dropped", status == 202 and form.get("dropped_fields") == 2 and form.get("accepted_fields") == 5, str(form))
f = wait(lambda: (lambda x: x if x.get("proposals") else None)(call("GET", f"/v1/applications/forms/{form_id}")[1]), 240)
check("form proposals ready", bool(f))
if f:
    by = {p["label"]: p for p in f["proposals"]}
    check("name filled from settings", by["Full name *"]["value"] == "Asha Verma")
    check("email filled", by["Email address"]["value"] == "asha@example.test")
    check("notice period filled", by["Notice period"]["value"] == "30 days")
    check("URL stored without query string", "utm_source" not in f["page_url"])
    check("no password or OTP field stored", not any("assword" in p["label"] or "OTP" in p["label"] for p in f["proposals"]))
    q = by["Describe a project where you used data pipelines"]
    check("question answered or flagged, never silently empty", bool(q.get("value") or q.get("flag")))

# -- submit and track -------------------------------------------------------------------------------------
key = uuid.uuid4().hex
answers = [{"question": "Describe a project where you used data pipelines",
            "answer": "I built a Kafka to PostgreSQL pipeline in Python that loads website click events."}]
s1, sub1 = call("POST", f"/v1/applications/forms/{form_id}/submitted", {"answer": "yes", "approved_answers": answers,
                "corrections": [{"label": "Mobile number", "profile_path": "contact.phone"}]}, key=key)
s2, sub2 = call("POST", f"/v1/applications/forms/{form_id}/submitted", {"answer": "yes", "approved_answers": answers,
                "corrections": [{"label": "Mobile number", "profile_path": "contact.phone"}]}, key=key)
app_id = sub1.get("application_id")
check("one application for two confirms", bool(app_id) and sub2.get("application_id") == app_id, f"{sub1} {sub2}")
a = wait(lambda: (lambda x: x if x["status"] == "applied" else None)(call("GET", f"/v1/applications/{app_id}")[1]), 90)
check("application logged as applied with a timer", bool(a) and len(a["timers"]) == 1 and a["company"] == "Acme Retail")
check("resume version linked", bool(a) and bool(a.get("resume_name")))
s, learning = call("GET", "/v1/learning")
check("approved answer kept for reuse", any("Kafka" in x["answer"] for x in learning["approved_answers"]))
check("field correction kept per portal", any(m["portal"] == "jobs.acme.test" for m in learning["field_mappings"]))

# follow-up after the first (1 minute) wait
a = wait(lambda: (lambda x: x if x["status"] == "following_up" else None)(call("GET", f"/v1/applications/{app_id}")[1]), 150)
check("status moves to following up", bool(a))
if a:
    check("follow-up draft names role and company", bool(a["follow_ups"]) and "Acme Retail" in a["follow_ups"][0]["draft"]["body"]
          and "Data Analyst" in a["follow_ups"][0]["draft"]["subject"], str(a["follow_ups"][:1]))
    s, _ = call("POST", f"/v1/applications/{app_id}/followups/{a['follow_ups'][0]['follow_up_id']}/sent", {})
    check("follow-up marked sent by the user", s == 200)
a = wait(lambda: (lambda x: x if x["status"] == "no_response" else None)(call("GET", f"/v1/applications/{app_id}")[1]), 150)
check("no reply moves to no response", bool(a))
check("no-response signal recorded", call("GET", "/v1/learning")[1]["signal_counts"].get("no_response", 0) >= 1)
s, _ = call("POST", f"/v1/applications/{app_id}/withdraw", {})
check("a closed application refuses withdraw", s == 409)

# withdraw path and reply path on two manual applications
status, w = call("POST", "/v1/applications", {"company": "Wd Corp", "role": "Analyst", "source": "email"})
wid = w["application_id"]
wait(lambda: call("GET", f"/v1/applications/{wid}")[1]["status"] == "applied", 90)
call("POST", f"/v1/applications/{wid}/withdraw", {})
check("withdraw ends as withdrawn", bool(wait(lambda: call("GET", f"/v1/applications/{wid}")[1]["status"] == "withdrawn", 90)))

status, i = call("POST", "/v1/applications", {"job_id": job_id, "source": "email"})
iid = i["application_id"]
wait(lambda: call("GET", f"/v1/applications/{iid}")[1]["status"] == "applied", 90)
call("POST", f"/v1/applications/{iid}/outcome", {"outcome_type": "interview", "note": "Tuesday 11:00"})
ia = wait(lambda: (lambda x: x if x["status"] == "interview" and x.get("prep") else None)(call("GET", f"/v1/applications/{iid}")[1]), 240)
check("reply records interview and preparation steps", bool(ia) and len(ia["prep"]["steps"]) >= 1)
s, _ = call("POST", f"/v1/applications/{iid}/outcome", {"outcome_type": "offer"})
check("offer after interview recorded", s == 200 and call("GET", f"/v1/applications/{iid}")[1]["status"] == "offer")
s, listing = call("GET", "/v1/applications?status=withdrawn")
check("filter by status", [x["status"] for x in listing["applications"]] == ["withdrawn"])
s, notes = call("GET", "/v1/applications/export.md", raw=True)
check("notes export is Markdown", s == 200 and b"Acme Retail" in notes)

print()
if FAILS:
    print(f"e2e-check: {len(FAILS)} check(s) failed: " + "; ".join(FAILS))
    sys.exit(1)
print("e2e-check: all checks passed")
