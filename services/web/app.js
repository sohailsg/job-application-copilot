// Job Application Copilot web app: hash-routed, no dependencies. Server text is only ever set with textContent.
"use strict";
const $ = (id) => document.getElementById(id);
const state = { token: null, after: 0, inbox: [], seen: 0, poll: null };
try { state.token = sessionStorage.getItem("token"); } catch (e) { /* storage may be blocked */ }

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v; else if (k === "style") el.style.cssText = v; else if (k.startsWith("on")) el.addEventListener(k.slice(2), v); else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
const say = (m, err) => { const b = $("banner"); b.textContent = m || ""; b.hidden = !m; b.className = err ? "error" : ""; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fmt = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");
const label = (s) => String(s || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const badge = (s) => h("span", { class: "badge " + s }, label(s));

async function api(path, o = {}) {
  const headers = Object.assign({}, o.headers);
  if (state.token) headers.Authorization = "Bearer " + state.token;
  if (o.method === "POST") headers["Idempotency-Key"] = o.key || uuid();
  let res;
  try { res = await fetch(path, Object.assign({}, o, { headers })); } catch (e) { throw new Error("The app is not reachable. It may be restarting: wait a few seconds and try again."); }
  if (res.status === 401 && state.token) { signOut(); throw new Error("Your session ended. Sign in again."); }
  if (res.status === 429) throw new Error("Too many requests. Wait a few seconds and try again.");
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The request failed (" + res.status + ").");
  return body;
}
const send = (method, path, json) => api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(json || {}) });
const post = (path, json) => send("POST", path, json);
async function until(fn, seconds, every = 1000) { // poll fn() until it returns a value
  const end = Date.now() + seconds * 1000;
  while (Date.now() < end) { const v = await fn(); if (v) return v; await sleep(every); }
  throw new Error("This is taking longer than usual. Open this page again in a minute.");
}

// ---------------------------------------------------------------- session and updates
function signOut() { state.token = null; try { sessionStorage.removeItem("token"); } catch (e) {} clearInterval(state.poll); location.hash = "#/auth"; route(); }
$("signout").addEventListener("click", signOut);
$("updates").addEventListener("click", () => { const p = $("updates-panel"); p.hidden = !p.hidden; if (!p.hidden) { state.seen = state.inbox.length; renderUpdates(); } });
const UPDATE_TEXT = {
  draft_profile: ["Your draft profile is ready to review", "#/profile"], fit_report: ["A fit report is ready", null],
  resume_response: ["A tailored resume is ready to review", null], resume_saved: ["Your resume was saved", null],
  form_fill: ["Suggested form answers are ready", null], follow_up_reminder: ["Time to follow up on an application", null],
  outcome: ["An application has a new outcome", null], submission_check: ["Did you submit the application?", null],
};
function renderUpdates() {
  const ul = h("ul", { class: "plain" });
  const items = state.inbox.filter((i) => UPDATE_TEXT[i.kind]).slice(-30).reverse();
  for (const i of items) {
    const [text, link] = UPDATE_TEXT[i.kind];
    const target = link || (i.ref.application_id && i.kind !== "form_fill" ? "#/application/" + i.ref.application_id
      : i.ref.resume_id && i.kind.startsWith("resume") ? "#/resume/" + i.ref.resume_id : i.ref.job_id ? "#/job/" + i.ref.job_id : null);
    ul.append(h("li", {}, target ? h("a", { href: target, onclick: () => ($("updates-panel").hidden = true) }, text) : text, " ", h("span", { class: "muted small" }, fmt(i.created_at))));
  }
  $("updates-panel").replaceChildren(h("strong", {}, "Updates"), items.length ? ul : h("p", { class: "hint" }, "Nothing yet."));
  const unseen = items.length && !$("updates-panel").hidden ? 0 : Math.max(0, state.inbox.filter((i) => UPDATE_TEXT[i.kind]).length - state.seen);
  $("updates-count").textContent = unseen; $("updates-count").hidden = !unseen;
}
async function pollInbox() {
  try {
    const r = await api("/v1/inbox?after=" + state.after + "&limit=200");
    for (const i of r.items) { state.after = Math.max(state.after, i.seq); state.inbox.push(i); }
    if (r.items.length) renderUpdates();
  } catch (e) { /* the next poll tries again */ }
}
async function startSession() {
  state.inbox = []; state.after = 0; state.seen = 0;
  await pollInbox(); state.seen = state.inbox.length; renderUpdates();
  clearInterval(state.poll); state.poll = setInterval(pollInbox, 5000);
}

// ---------------------------------------------------------------- router
const routes = [
  [/^#\/auth$/, viewAuth], [/^#\/jobs$/, viewJobs], [/^#\/check$/, viewCheck], [/^#\/job\/([\w-]+)$/, viewFit],
  [/^#\/resume\/([\w-]+)$/, viewResume], [/^#\/applications$/, viewApplications], [/^#\/application\/([\w-]+)$/, viewApplication],
  [/^#\/form\/([\w-]+)$/, viewForm], [/^#\/profile$/, viewProfile], [/^#\/learning$/, viewLearning], [/^#\/settings$/, viewSettings],
];
let token = 0;
async function route() {
  const hash = location.hash || "#/jobs"; const mine = ++token;
  document.querySelectorAll(".savebar").forEach((b) => b.remove());
  $("nav").hidden = !state.token; $("updates-panel").hidden = true; say("");
  if (!state.token && hash !== "#/auth") { location.hash = "#/auth"; return; }
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", hash.startsWith("#/" + a.dataset.nav)));
  for (const [re, fn] of routes) {
    const m = hash.match(re);
    if (m) { try { const out = await fn(...m.slice(1)); if (mine === token && out) $("view").replaceChildren(out); } catch (e) { if (mine === token) say(e.message, true); } return; }
  }
  location.hash = "#/jobs";
}
let unsaved = false; // profile edits not yet saved
window.addEventListener("hashchange", (e) => {
  if (unsaved && !confirm("Leave without saving your profile changes?")) { history.replaceState(null, "", e.oldURL); return; }
  unsaved = false; route();
});
window.addEventListener("beforeunload", (e) => { if (unsaved) { e.preventDefault(); e.returnValue = ""; } });

// ---------------------------------------------------------------- sign in
function viewAuth() {
  if (state.token) { location.hash = "#/jobs"; return null; }
  const form = h("form", {}, h("label", {}, "Email ", h("input", { name: "email", type: "email", required: true, autocomplete: "username" })),
    h("label", {}, "Password (10 or more characters) ", h("input", { name: "password", type: "password", required: true, minlength: 10, autocomplete: "current-password" })),
    h("div", { class: "row" }, h("button", { type: "submit", class: "shiny", "data-mode": "signin" }, h("span", {}, "Sign in")), h("button", { type: "submit", class: "secondary", "data-mode": "signup" }, "Create account")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const creds = { email: form.email.value, password: form.password.value };
    try {
      if (e.submitter.dataset.mode === "signup") await post("/v1/auth/signup", creds);
      const s = await post("/v1/auth/signin", creds);
      state.token = s.token; try { sessionStorage.setItem("token", s.token); } catch (x) {}
      await startSession();
      const prof = await api("/v1/profile");
      location.hash = prof.confirmed_version ? "#/jobs" : "#/profile";
    } catch (err) { say(err.message, true); }
  });
  return h("section", {}, h("div", { class: "hero" }, h("div", { class: "eyebrow" }, "Private · Local · Grounded"), h("h1", {}, "Apply with proof, not ", h("span", { class: "shimmer" }, "guesswork")),
    h("p", {}, "Fit checks, tailored resumes and follow-ups built only from facts you confirmed. Everything runs on this computer.")), h("div", { class: "card" }, form));
}

// ---------------------------------------------------------------- jobs list
async function viewJobs() {
  const { jobs } = await api("/v1/jobs");
  const root = h("section", {}, h("h1", {}, "Jobs"), h("div", { class: "row" }, h("a", { class: "button", href: "#/check" }, "Check a new job")));
  if (!jobs.length) { root.append(h("p", { class: "hint" }, "No jobs yet. Paste a job description to see how well you fit.")); return root; }
  const rows = jobs.map((j) => {
    const next = j.application_id ? h("a", { href: "#/application/" + j.application_id }, "Application: " + label(j.application_status))
      : j.resume_id && ["ready", "approved"].includes(j.resume_status) ? h("a", { href: "#/resume/" + j.resume_id }, "Resume " + j.resume_status)
      : h("a", { href: "#/job/" + j.job_id }, j.band ? "Fit report" : label(j.status));
    return h("tr", {}, h("td", {}, h("strong", {}, j.title || "Job"), h("br"), h("span", { class: "muted small" }, j.company || "")),
      h("td", {}, j.band ? [badge(j.band), " ", j.skill_score] : label(j.status)), h("td", {}, next), h("td", { class: "muted small" }, fmt(j.created_at)));
  });
  root.append(h("table", { class: "stack" }, h("thead", {}, h("tr", {}, ...["Job", "Fit", "Next step", "Added"].map((t) => h("th", {}, t)))), h("tbody", {}, rows)));
  return root;
}

// ---------------------------------------------------------------- check a job -> fit report
async function viewCheck() {
  const prof = await api("/v1/profile");
  if (!prof.confirmed_version) return h("section", {}, h("h1", {}, "Check a job"), h("p", {}, "Confirm your profile first. ", h("a", { href: "#/profile" }, "Go to your profile")));
  const ta = h("textarea", { rows: 12, minlength: 20, maxlength: 20000, required: true });
  const file = h("input", { type: "file", accept: ".pdf,.docx,.txt,.md" });
  const note = h("p", { class: "hint" }, "Choose a PDF or Word file, or drop or paste it into the box below. Review the text before you check.");
  const form = h("form", {}, h("label", {}, "Job posting file (optional)", file), note, h("label", {}, "Job description (20 to 20,000 characters)", ta), h("button", { type: "submit" }, "Check my fit"));
  const fill = async (f) => {
    if (!f) return;
    const body = new FormData(); body.append("file", f);
    const button = form.querySelector("button"); button.disabled = true; say(""); note.textContent = "Reading " + f.name + "...";
    try {
      const r = await api("/v1/job-text", { method: "POST", body });
      ta.value = r.text; note.textContent = "Filled from " + f.name + (r.truncated ? " (cut at 20,000 characters)" : "") + ". Review it, then press Check my fit.";
    } catch (err) { note.textContent = "Could not read " + f.name + "."; say(err.message, true); }
    button.disabled = false; file.value = "";
  };
  file.addEventListener("change", () => fill(file.files[0]));
  ta.addEventListener("paste", (e) => { const f = e.clipboardData && e.clipboardData.files[0]; if (f) { e.preventDefault(); fill(f); } });
  ta.addEventListener("dragover", (e) => e.preventDefault());
  ta.addEventListener("drop", (e) => { const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) { e.preventDefault(); fill(f); } });
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); e.submitter.disabled = true;
    try { const r = await post("/v1/jobs", { text: ta.value }); location.hash = "#/job/" + r.job_id; } catch (err) { say(err.message, true); e.submitter.disabled = false; }
  });
  return h("section", {}, h("h1", {}, "Check a job"), form);
}

const SECTIONS = { experience: "Experience", project: "Projects", skill: "Skills", skill_use: "What I did with my skills", education: "Education", certification: "Certifications", achievement: "Achievements", activity: "Extracurricular activities", other: "Other" };
const origin = (p) => [SECTIONS[p.section], p.source].filter(Boolean).join(" · ");

let wantAfter = 0;
async function viewFit(jobId) {
  const box = h("section", {}, h("h1", {}, "Fit report"), h("p", { class: "hint", id: "wait" }, "Working on it. This takes about 20 seconds."));
  $("view").replaceChildren(box);
  const mine = token;
  const r = await until(async () => { if (mine !== token) return { stop: true }; const x = await api("/v1/jobs/" + jobId + "/fit"); return x.fit_report && (!wantAfter || x.profile_version > wantAfter) ? x : null; }, 240);
  if (r.stop || mine !== token) return null;
  const f = r.fit_report;
  const gaps = f.gaps || [];
  wantAfter = 0;
  const out = h("section", {}, h("h1", {}, "Fit report"),
    r.stale ? h("div", { class: "card" }, h("p", {}, "You updated your profile after this report. "), h("button", { type: "button", onclick: async (e) => { e.target.disabled = true; try { wantAfter = r.profile_version; await post("/v1/jobs/" + jobId + "/recheck", {}); route(); } catch (err) { wantAfter = 0; say(err.message, true); e.target.disabled = false; } } }, "Re-check with my current profile")) : "",
    h("p", {}, badge(f.band), " ", h("strong", {}, (f.title || "Job") + (f.company ? " at " + f.company : "") + ", score " + f.skill_score + " of 100")),
    h("p", {}, !f.eligible ? "The posting asks for " + f.min_experience_years + " years of experience and your profile shows " + f.years_experience + ", so this is rated poor whatever the skills." : "",
      gaps.length ? " Gaps: " + gaps.join(", ") + "." : " No gaps found in the listed requirements."));
  const rows = f.requirements.map((q) => h("tr", {}, h("td", {}, q.text), h("td", {}, q.level === "must" ? "Required" : "Nice to have"),
    h("td", { class: q.result }, { matched: "Matched", partial: "Partly", gap: "Gap" }[q.result]), h("td", {}, q.evidence ? [q.evidence.line, h("div", { class: "muted small" }, origin(q.evidence))] : "No matching line")));
  out.append(h("table", { class: "stack" }, h("thead", {}, h("tr", {}, ...["Requirement", "Need", "Result", "Evidence from your profile"].map((t) => h("th", {}, t)))), h("tbody", {}, rows)));
  if ((f.related_points || []).length) out.append(h("h2", {}, "Also relevant from your profile"), h("ul", { class: "plain" }, f.related_points.map((p) => h("li", {}, p.line, h("div", { class: "muted small" }, origin(p))))));
  out.append(h("details", {}, h("summary", {}, "Saved job description (" + fmt(r.job.saved_at) + ")"), h("pre", { class: "mail" }, r.job.text)));
  const jobs = await api("/v1/jobs"); const mineJob = jobs.jobs.find((j) => j.job_id === jobId) || {};
  const row = h("div", { class: "row" });
  if (mineJob.application_id) row.append(h("a", { class: "button", href: "#/application/" + mineJob.application_id }, "Open application"));
  else if (["skipped", "skipped_after_tailoring"].includes(mineJob.status)) row.append(h("span", { class: "muted" }, "You skipped this job."));
  else {
    const tailor = h("button", { type: "button" }, f.band === "poor" ? "Tailor a resume anyway" : "Tailor a resume");
    tailor.addEventListener("click", async () => {
      tailor.disabled = true;
      try { const x = await post("/v1/jobs/" + jobId + "/resume-requests", {}); location.hash = "#/resume/" + x.resume_id; } catch (err) { say(err.message, true); tailor.disabled = false; }
    });
    const skip = h("button", { type: "button", class: "secondary" }, "Skip this job");
    skip.addEventListener("click", async () => { try { await post("/v1/jobs/" + jobId + "/skip", { reason: "skipped after fit report" }); location.hash = "#/jobs"; } catch (err) { say(err.message, true); } });
    row.append(tailor, skip);
    if (mineJob.resume_id) row.append(h("a", { href: "#/resume/" + mineJob.resume_id }, "Open the existing resume"));
  }
  out.append(row);
  return out;
}

// ---------------------------------------------------------------- resume review (S-05)
const done = (s) => ["ready", "approved", "skipped", "superseded"].includes(s);
async function viewResume(id) {
  $("view").replaceChildren(h("section", {}, h("h1", {}, "Tailored resume"), h("p", { class: "hint" }, "Drafting from your confirmed profile. A 3B model on this GPU takes a minute or two.")));
  const mine = token;
  let r = await until(async () => { if (mine !== token) return { stop: true }; const x = await api("/v1/resumes/" + id); return done(x.status) || x.status === "approving" ? x : null; }, 420);
  if (r.stop || mine !== token) return null;
  if (r.status === "approving") { r = await until(async () => { const x = await api("/v1/resumes/" + id); return x.status === "approved" ? x : null; }, 120); }
  const sc = r.score || {}; const bd = sc.score_breakdown || {};
  const out = h("section", {}, h("h1", {}, (r.title || "Resume") + (r.company ? " at " + r.company : "")), h("p", { class: "muted" }, "Cycle " + r.cycle_no + " · " + label(r.status)));
  if (r.status === "superseded") out.append(h("p", {}, "A newer cycle replaced this one. ", h("a", { href: "#/job/" + r.job_id }, "Back to the job")));
  out.append(h("div", { class: "card" }, h("span", { class: "score" }, r.ats_score ?? "?"), " / 100 ATS score ", sc.likelihood ? [badge(sc.likelihood), " shortlisting likelihood"] : "",
    h("p", { class: "small muted" }, (sc.likelihood_label || "Estimate, not a guarantee") + ". Target " + r.ats_target + (r.below_target ? ": below target after " + r.iterations + " improvement round(s)." : ": met.")),
    h("div", { class: "bar", title: "Keywords, skills, format" }, h("span", { class: "k", style: "width:" + (bd.keywords || 0) + "%" }), h("span", { class: "s", style: "width:" + (bd.skills || 0) + "%" }), h("span", { class: "f", style: "width:" + (bd.format || 0) + "%" })),
    h("p", { class: "small" }, "Keywords " + (bd.keywords ?? 0) + "/60 · Skills " + (bd.skills ?? 0) + "/25 · Format " + (bd.format ?? 0) + "/15"),
    (sc.missing_keywords || []).length ? h("p", { class: "small" }, "Not covered by your profile: " + sc.missing_keywords.join(", ")) : ""));
  if (r.layout_changes.length) out.append(h("details", {}, h("summary", {}, "Layout changes for ATS (" + r.layout_changes.length + ")"), h("ul", {}, r.layout_changes.map((c) => h("li", {}, c)))));
  if (r.removed.length) out.append(h("details", { open: true }, h("summary", {}, "Removed because your profile does not support them (" + r.removed.length + ")"), h("ul", {}, r.removed.map((x) => h("li", {}, x.text, h("br"), h("span", { class: "muted small" }, x.reason))))));
  if (r.model_used === false) out.append(h("p", { class: "hint" }, "The model was busy, so your confirmed lines are used as written."));
  if (!r.blocks) return out;
  const editable = r.status === "ready";
  const prev = {}; for (const s of (r.previous_blocks || {}).sections || []) for (const e of s.entries) for (const b of e.bullets) prev[b.sources[0]] = b.text;
  const summary = h("textarea", { rows: 3, disabled: !editable }, r.blocks.summary || "");
  out.append(h("h2", {}, "Summary"), summary);
  const bullets = [];
  for (const s of r.blocks.sections) {
    out.append(h("h2", {}, s.heading));
    for (const e of s.entries) {
      if (e.title) out.append(h("h3", {}, e.title));
      for (const b of e.bullets) {
        const ta = h("textarea", { rows: 2, disabled: !editable }, b.text); bullets.push([b.sources[0], b.text, ta]);
        const changed = b.original !== b.text, isNew = r.previous_blocks && prev[b.sources[0]] === undefined, edited = r.previous_blocks && prev[b.sources[0]] !== undefined && prev[b.sources[0]] !== b.text;
        out.append(h("div", { class: "bullet" + (isNew ? " new" : "") }, ta,
          changed ? h("div", { class: "was" }, "Your line: " + b.original) : "",
          h("span", { class: "tag" }, b.extra ? "added from your profile" : b.status === "rewritten" ? "reworded" : "as written"), isNew ? h("span", { class: "tag" }, "new in this cycle") : edited ? h("span", { class: "tag" }, "changed since last cycle") : ""));
      }
    }
  }
  const skills = h("input", { value: r.blocks.skills.join(", "), disabled: !editable, "aria-label": "Skills" });
  out.append(h("h2", {}, "Skills"), skills);
  if (editable) {
    const fb = h("input", { placeholder: "Feedback for another round, for example: keep projects first", maxlength: 500, "aria-label": "Feedback" });
    const approve = h("button", { type: "button" }, "Approve and save"), revise = h("button", { type: "button", class: "secondary" }, "Revise with this feedback"), skip = h("button", { type: "button", class: "danger" }, "Skip this job");
    approve.addEventListener("click", async () => {
      approve.disabled = true;
      const edits = {}; for (const [item, orig, ta] of bullets) if (ta.value.trim() !== orig) edits[item] = ta.value;
      try { await post("/v1/resumes/" + id + "/approve", { summary: summary.value, bullets: edits, skills: skills.value.split(",").map((x) => x.trim()).filter(Boolean) }); await viewResumeSwap(id); } catch (err) { say(err.message, true); approve.disabled = false; }
    });
    revise.addEventListener("click", async () => {
      if (!fb.value.trim()) { say("Write what to change first.", true); return; }
      revise.disabled = true; try { const x = await post("/v1/resumes/" + id + "/revise", { feedback: fb.value }); location.hash = "#/resume/" + x.resume_id; } catch (err) { say(err.message, true); revise.disabled = false; }
    });
    skip.addEventListener("click", async () => { try { await post("/v1/jobs/" + r.job_id + "/skip", { reason: "skipped after tailoring", stage: "resume" }); location.hash = "#/jobs"; } catch (err) { say(err.message, true); } });
    out.append(h("h2", {}, "Your decision"), h("label", {}, "Feedback", fb), h("div", { class: "row" }, approve, revise, skip));
  } else if (r.status === "approved") {
    out.append(h("h2", {}, "Saved files"), h("p", { class: "muted small" }, r.file_stem), h("div", { class: "row" }, r.files.map((f) => h("button", { type: "button", class: "secondary", onclick: () => download("/v1/resumes/" + id + "/files/" + f, r.file_stem + "." + f) }, "Download " + f.toUpperCase()))),
      h("div", { class: "row" }, h("a", { class: "button", href: "#/form/new?job=" + r.job_id }, "Fill an application form"), h("a", { class: "button secondary", href: "#/application/new?job=" + r.job_id }, "Log an application")));
  }
  return out;
}
async function viewResumeSwap(id) { const v = await viewResume(id); if (v) $("view").replaceChildren(v); }
async function download(path, name) {
  try {
    const res = await fetch(path, { headers: { Authorization: "Bearer " + state.token } });
    if (!res.ok) throw new Error("The file could not be downloaded.");
    const a = h("a", { href: URL.createObjectURL(await res.blob()), download: name }); document.body.append(a); a.click(); a.remove();
  } catch (e) { say(e.message, true); }
}

// ---------------------------------------------------------------- forms (extension hand-off, copy panel)
async function viewForm(id) {
  if (id === "new") return formHelp();
  const f = await until(async () => { const x = await api("/v1/applications/forms/" + id); return x.proposals ? x : null; }, 240);
  const corrections = [];
  const out = h("section", {}, h("h1", {}, "Application form"), h("p", { class: "muted" }, f.portal_domain + " · " + label(f.status)));
  const rows = f.proposals.map((p) => {
    const path = h("select", { "aria-label": "Field meaning for " + p.label }, h("option", { value: "" }, "(not a profile field)"), ...Object.entries(PATHS).map(([k, v]) => h("option", { value: k, selected: k === p.path }, v)));
    path.addEventListener("change", () => { const i = corrections.findIndex((c) => c.label === p.label); const c = { label: p.label, profile_path: path.value }; if (!path.value) { if (i >= 0) corrections.splice(i, 1); } else if (i >= 0) corrections[i] = c; else corrections.push(c); });
    return h("tr", {}, h("td", {}, p.label), h("td", {}, p.value ? h("span", {}, p.value) : h("span", { class: "muted" }, p.flag || "left empty"), p.source ? h("div", { class: "muted small" }, p.source + (p.reused_from ? " (" + p.similarity + " similar)" : "")) : ""), h("td", {}, p.kind === "fill" ? path : "Question"));
  });
  out.append(h("p", { class: "hint" }, "The extension fills these fields on the portal when you press Fill there. It never presses submit: you do."),
    h("table", { class: "stack" }, h("thead", {}, h("tr", {}, ...["Field", "Suggested value", "Meaning"].map((t) => h("th", {}, t)))), h("tbody", {}, rows)));
  const entries = Object.entries(f.copy_panel);
  if (entries.length) out.append(h("h2", {}, "Copy panel"), h("p", { class: "hint" }, "For a page the extension cannot read."), h("ul", { class: "plain" }, entries.map(([k, v]) => h("li", {}, h("strong", {}, label(k) + ": "), v))));
  out.append(h("h2", {}, "Did you submit?"));
  const answer = async (a) => {
    const approved = a === "yes" ? f.proposals.filter((p) => p.kind === "question" && p.value).map((p) => ({ question: p.label, answer: p.value })) : [];
    try { const r = await post("/v1/applications/forms/" + id + "/submitted", { answer: a, approved_answers: approved, corrections }); if (r.application_id) location.hash = "#/application/" + r.application_id; else say(a === "no" ? "Noted: not submitted." : "OK, ask again later."); } catch (e) { say(e.message, true); }
  };
  out.append(h("div", { class: "row" }, h("button", { type: "button", onclick: () => answer("yes") }, "Yes, I submitted"), h("button", { type: "button", class: "secondary", onclick: () => answer("no") }, "No"), h("button", { type: "button", class: "secondary", onclick: () => answer("later") }, "Later")));
  return out;
}
const PATHS = { "contact.full_name": "Full name", "contact.first_name": "First name", "contact.last_name": "Last name", "contact.email": "Email", "contact.phone": "Phone", "contact.location": "Location", "contact.linkedin": "LinkedIn", "contact.github": "GitHub", "contact.portfolio": "Portfolio", "profile.years_experience": "Years of experience", "profile.current_title": "Current title", "profile.current_company": "Current employer", "profile.education": "Education", "profile.skills": "Skills", "prefs.notice_period": "Notice period" };
function formHelp() {
  return h("section", {}, h("h1", {}, "Fill an application form"), h("ol", { class: "steps" },
    h("li", {}, "Install the browser extension from the extension folder (Chrome: Extensions, Developer mode, Load unpacked)."),
    h("li", {}, "Open the extension's side panel, paste your API address and token, and pick this job."), h("li", {}, "Open the portal's application page, press Read form, then Fill."),
    h("li", {}, "Submit on the portal yourself, then come back here and answer \"Did you submit?\".")),
    h("p", { class: "hint" }, "Applied by email or on a phone? Log it by hand: "), h("a", { class: "button secondary", href: "#/application/new" }, "Log an application"));
}

// ---------------------------------------------------------------- applications (S-06, S-07, S-08)
async function viewApplications() {
  const status = sessionStorage.getItem("f-status") || "", source = sessionStorage.getItem("f-source") || "", since = sessionStorage.getItem("f-since") || "";
  const q = new URLSearchParams(); if (status) q.set("status", status); if (source) q.set("source", source); if (since) q.set("since", since);
  const { applications } = await api("/v1/applications?" + q);
  const sel = h("select", { "aria-label": "Status" }, h("option", { value: "" }, "All statuses"), ...["applied", "following_up", "no_response", "replied", "interview", "test", "rejected", "withdrawn", "offer"].map((s) => h("option", { value: s, selected: s === status }, label(s))));
  const src = h("input", { placeholder: "Source", value: source, "aria-label": "Source" }), dt = h("input", { type: "date", value: since, "aria-label": "Applied since" });
  const apply = h("button", { type: "button", class: "secondary" }, "Filter");
  apply.addEventListener("click", () => { for (const [k, v] of [["f-status", sel.value], ["f-source", src.value.trim()], ["f-since", dt.value]]) { try { sessionStorage.setItem(k, v); } catch (e) {} } route(); });
  const out = h("section", {}, h("h1", {}, "Applications"), h("div", { class: "grid" }, sel, src, dt), h("div", { class: "row" }, apply, h("a", { class: "button secondary", href: "#/application/new" }, "Log an application"), h("button", { type: "button", class: "secondary", onclick: () => download("/v1/applications/export.md", "applications.md") }, "Export notes (Markdown)")));
  if (!applications.length) { out.append(h("p", { class: "hint" }, "No applications match.")); return out; }
  out.append(h("table", { class: "stack" }, h("thead", {}, h("tr", {}, ...["Role", "Status", "Source", "Applied", "Next"].map((t) => h("th", {}, t)))), h("tbody", {}, applications.map((a) => h("tr", {}, h("td", {}, h("a", { href: "#/application/" + a.application_id }, (a.role || "Role") + " at " + (a.company || "Company"))), h("td", {}, badge(a.status), a.open_followups ? h("span", { class: "tag" }, "follow-up draft") : ""), h("td", {}, a.source || ""), h("td", { class: "small" }, fmt(a.applied_at)), h("td", { class: "small muted" }, a.next_due ? "due " + fmt(a.next_due) : ""))))));
  return out;
}

async function viewApplication(id) {
  if (id === "new") return newApplication();
  const a = await api("/v1/applications/" + id);
  const reload = () => route();
  const out = h("section", {}, h("h1", {}, (a.role || "Role") + " at " + (a.company || "Company")), h("p", {}, badge(a.status), " ", a.band ? ["fit ", badge(a.band)] : "", " ", h("span", { class: "muted small" }, a.source || "")));
  out.append(h("ul", { class: "plain" }, h("li", {}, "Applied: " + (fmt(a.applied_at) || "waiting for the first update")), a.resume_name ? h("li", {}, "Resume: " + a.resume_name) : "", a.portal_url ? h("li", {}, "Portal: " + a.portal_url) : "", a.timers.map((t) => h("li", {}, (t.type === "follow_up" ? "Follow-up reminder due " : "Marked no response on ") + fmt(t.due_at)))));
  if (!a.terminal) {
    const note = h("input", { placeholder: "Note (optional)", maxlength: 500, "aria-label": "Note" });
    const out_ = async (t) => { try { await post("/v1/applications/" + id + "/outcome", { outcome_type: t, note: note.value }); say("Recorded. The status updates in a few seconds."); await sleep(4000); reload(); } catch (e) { say(e.message, true); } };
    out.append(h("h2", {}, "Record a reply"), h("label", {}, "Note", note), h("div", { class: "row" }, ...[["interview", "Interview invite"], ["test", "Test invite"], ["offer", "Offer"], ["rejected", "Rejected"], ["other", "Other reply"]].map(([t, l]) => h("button", { type: "button", class: "secondary", onclick: () => out_(t) }, l)), h("button", { type: "button", class: "danger", onclick: async () => { try { await post("/v1/applications/" + id + "/withdraw", {}); say("Withdrawing."); await sleep(4000); reload(); } catch (e) { say(e.message, true); } } }, "Withdraw")));
  }
  for (const f of a.follow_ups) {
    const d = f.draft || {};
    out.append(h("h2", {}, "Follow-up draft"), h("p", { class: "hint" }, "Nothing is sent from here. Copy it into your own mailbox." + (d.source === "template" ? " (template: the model was not used)" : "")), h("p", {}, h("strong", {}, d.subject || "")), h("pre", { class: "mail" }, d.body || ""),
      h("div", { class: "row" }, h("button", { type: "button", class: "secondary", onclick: () => navigator.clipboard && navigator.clipboard.writeText((d.subject || "") + "\n\n" + (d.body || "")).then(() => say("Copied.")) }, "Copy"), f.sent_at ? h("span", { class: "muted" }, "Marked sent " + fmt(f.sent_at)) : h("button", { type: "button", onclick: async () => { try { await post("/v1/applications/" + id + "/followups/" + f.follow_up_id + "/sent", {}); reload(); } catch (e) { say(e.message, true); } } }, "I sent this")));
  }
  if (a.prep) out.append(h("h2", {}, "Prepare for the " + (a.prep.for || "interview")), h("ol", { class: "steps" }, a.prep.steps.map((s) => h("li", {}, h("strong", {}, s.topic), ": " + s.prepare))), a.prep.source === "template" ? h("p", { class: "hint" }, "Built from your fit report without the model.") : "");
  if (a.outcomes.length) out.append(h("h2", {}, "Outcomes"), h("ul", { class: "plain" }, a.outcomes.map((o) => h("li", {}, label(o.outcome_type) + (o.note ? ": " + o.note : ""), " ", h("span", { class: "muted small" }, fmt(o.at))))));
  out.append(h("h2", {}, "History"), h("ul", { class: "plain" }, a.history.map((x) => h("li", {}, (x.from ? label(x.from) + " to " : "") + label(x.to), " ", h("span", { class: "muted small" }, x.reason + " · " + fmt(x.at))))));
  return out;
}
async function newApplication() {
  const params = new URLSearchParams((location.hash.split("?")[1] || ""));
  const company = h("input", { maxlength: 200 }), role = h("input", { maxlength: 200 }), source = h("input", { value: "manual", maxlength: 100 }), url = h("input", { type: "url", maxlength: 2000 });
  const form = h("form", {}, params.get("job") ? h("p", { class: "hint" }, "Company and role come from the job you checked.") : [h("label", {}, "Company", company), h("label", {}, "Role", role)], h("label", {}, "Source (where you found it)", source), h("label", {}, "Portal address (optional)", url), h("button", { type: "submit" }, "Log application"));
  form.addEventListener("submit", async (e) => { e.preventDefault(); try { const r = await post("/v1/applications", { job_id: params.get("job") || undefined, company: company.value || undefined, role: role.value || undefined, source: source.value, portal_url: url.value || undefined }); location.hash = "#/application/" + r.application_id; } catch (err) { say(err.message, true); } });
  return h("section", {}, h("h1", {}, "Log an application"), form);
}

// ---------------------------------------------------------------- profile (S-01, S-02)
async function viewProfile() {
  const prof = await api("/v1/profile");
  const out = h("section", {}, h("h1", {}, "Your profile"));
  const { documents } = await api("/v1/documents");
  const input = h("input", { type: "file", multiple: true, accept: ".pdf,.docx,.txt,.md", required: true }), list = h("ul", { class: "plain" });
  const up = h("form", {}, h("p", { class: "hint" }, (prof.draft_id ? "Add other versions of your resume: new points join your profile and repeated ones are skipped. " : "You can pick several versions of your resume at once. ") + "PDF, Word (.docx) or plain text, up to 10 MB each and 10 files. Files are scanned for viruses before they are read."), input, h("button", { type: "submit" }, prof.draft_id ? "Add resumes to my profile" : "Upload and build my profile"), list);
  up.addEventListener("submit", async (e) => {
    e.preventDefault(); const body = new FormData(); for (const f of input.files) body.append("files", f);
    if (unsaved) { say("Save your profile changes first, then add the resume.", true); return; }
    e.submitter.disabled = true; list.replaceChildren(h("li", {}, "Uploading..."));
    try {
      const sent = await api("/v1/documents", { method: "POST", body }); list.replaceChildren(h("li", {}, "Reading " + sent.document_ids.length + " file(s). This takes a few seconds."));
      const startAfter = prof.draft_id || 0;
      await until(async () => { const p = await api("/v1/profile"); return p.draft_id && p.draft_id > startAfter ? p : null; }, 300);
      route();
    } catch (err) { say(err.message, true); e.submitter.disabled = false; }
  });
  out.append(up);
  if (documents.length) out.append(h("details", {}, h("summary", {}, "Uploaded resumes (" + documents.length + ")"), h("ul", { class: "plain" }, documents.map((x) => h("li", {}, x.filename, " ", h("span", { class: "muted small" }, (x.status.startsWith("failed") ? "could not be read" : x.status.startsWith("parsed") ? "read" : "reading") + " · " + fmt(x.uploaded_at)))))));
  if (!prof.draft_id) { out.append(h("p", { class: "hint" }, "No profile yet. Upload a resume to start.")); return out; }
  const d = await api("/v1/profile/draft?draft_id=" + prof.draft_id), locked = d.status === "confirmed";
  out.append(h("h2", {}, locked ? "Confirmed profile (version " + d.draft_id + ")" : "Review your draft"), h("p", { class: "hint" }, locked ? "This profile is used for matching and drafting. Change anything below, then press Save changes." : "Check each line against your resume. Edit or remove a line. Only confirmed lines are used."));
  const years = h("input", { type: "number", min: 0, max: 60, step: 0.5, value: d.years_experience });
  const ul = h("div", {}), lists = {}, groups = {}, added = [];
  for (const [key, title] of Object.entries(SECTIONS)) {
    lists[key] = h("ul", { class: "plain items" });
    groups[key] = h("div", {}, h("h3", {}, title), lists[key]); groups[key].hidden = true; ul.append(groups[key]);
  }
  const bullets = d.items.filter((i) => i.kind !== "skill");
  const usedIn = (skill) => { const re = new RegExp("(^|[^A-Za-z0-9+#])" + skill.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "($|[^A-Za-z0-9+#])", "i"); return bullets.filter((b) => re.test(b.text || "")); };
  const row = (section, tag, text, note) => {
    const li = h("li", {}), box = h("input", { value: text, maxlength: section === "skill" ? 80 : 400, "aria-label": SECTIONS[section] + " point" });
    const del = h("button", { type: "button", class: "secondary" }, "Remove"); del.addEventListener("click", () => { li.classList.toggle("removed"); del.textContent = li.classList.contains("removed") ? "Undo" : "Remove"; });
    li.append(h("span", { class: "kind" }, tag), box, del); if (note) li.append(note);
    li._box = box; lists[section].append(li); groups[section].hidden = false;
    return li;
  };
  const newSection = h("select", { "aria-label": "Section of the new point" }, Object.entries(SECTIONS).map(([k, v]) => h("option", { value: k }, v)));
  const newTitle = h("input", { placeholder: "Heading: job, project or skill name", maxlength: 200, "aria-label": "Heading of the new point" });
  const newText = h("input", { placeholder: "The point, for example: Wrote Python scripts that cleaned 5,000 records", maxlength: 400, "aria-label": "New point" });
  for (const it of d.items) {
    const skill = it.kind === "skill", section = skill ? "skill" : it.section;
    let note = null;
    if (skill) {
      const uses = usedIn(it.text || "");
      const more = h("button", { type: "button", class: "secondary" }, "Add what you did");
      more.addEventListener("click", () => { newSection.value = "skill_use"; newTitle.value = it.text; newText.scrollIntoView({ block: "center" }); newText.focus(); });
      note = h("div", { class: "muted small" }, uses.length ? "Used in: " + uses.slice(0, 2).map((u) => u.text).join(" / ") + (uses.length > 2 ? " (+" + (uses.length - 2) + " more)" : "") : "No point shows how you used this yet.", " ", more);
    } else if (it.source) note = h("div", { class: "muted small" }, "From " + it.source);
    const li = row(section, skill ? "Skill" : it.title || SECTIONS[section], it.text || "", note);
    li.dataset.id = it.item_id; li._orig = it.text || "";
  }
  const addButton = h("button", { type: "button", class: "secondary" }, "Add point");
  addButton.addEventListener("click", () => {
    const section = newSection.value, text = newText.value.trim(), title = newTitle.value.trim();
    if (!text) { say("Write the point first.", true); return; }
    const li = row(section, section === "skill" ? "Skill" : title || SECTIONS[section], text, h("div", { class: "muted small" }, "New: press the save button to keep it"));
    li._new = { section, title }; added.push(li); newText.value = ""; say("Point added below. Save to keep it.");
  });
  const adder = h("div", { class: "card" }, h("h3", {}, "Add a point"), h("p", { class: "hint" }, "What you did with a skill, achievements, extracurriculars, certifications or anything your resumes left out. Add only what is true: it is used in fit checks and resumes."), h("div", { class: "grid" }, newSection, newTitle), newText, h("div", { class: "row" }, addButton));
  const CONTACT = [["full_name", "Full name"], ["email", "Email"], ["phone", "Phone"], ["location", "Location"], ["linkedin", "LinkedIn"], ["github", "GitHub"], ["portfolio", "Portfolio"], ["notice_period", "Notice period"]];
  const cbox = {}; for (const [k, t] of CONTACT) cbox[k] = h("input", { value: (d.contact || {})[k] || "", "aria-label": t });
  const found = CONTACT.filter(([k]) => (d.contact || {})[k]).length;
  out.append(h("h2", {}, "Contact details"), h("p", { class: "hint" }, locked ? "Used to fill forms and resumes." : "Found " + found + " of " + CONTACT.length + " in your resume, including its clickable links. Fix or complete them: they fill application forms and your resume header."),
    h("div", { class: "grid" }, CONTACT.map(([k, t]) => h("label", {}, t, cbox[k]))), h("h2", {}, "Your points"), h("label", { class: "inline" }, "Years of work experience", years), ul, adder);
  const m = d.merge;
  if (m && !locked && d.draft_id > 1) out.append(h("div", { class: "card" }, h("p", {}, "From your latest upload: " + m.added + " new point(s) added, " + m.repeats + " repeat(s) skipped. Press Confirm profile to use them."), m.skipped.length ? h("details", {}, h("summary", {}, "Reworded points that were skipped"), h("ul", {}, m.skipped.map((x) => h("li", {}, x.text, h("div", { class: "muted small" }, "Already covered by: " + x.same_as))))) : ""));
  const action = locked ? "Save changes" : "Confirm profile";
  const ok = h("button", { type: "button" }, action), okTop = h("button", { type: "button" }, action);
  out.insertBefore(h("div", { class: "row" }, okTop, h("span", { class: "hint" }, locked ? "Edit any field, then save." : "Review below, then confirm. You can edit it again later.")), out.children[1]);
  okTop.addEventListener("click", () => ok.click());
  // a bar that stays on screen: unsaved changes, progress and errors are visible however far the page is scrolled
  const mine = token, barText = h("span", {}), barSave = h("button", { type: "button" }, action), bar = h("div", { class: "savebar", role: "status" }, barText, barSave);
  bar.hidden = true; barSave.addEventListener("click", () => ok.click());
  const status = (message) => { barText.textContent = message; bar.hidden = false; if (!bar.isConnected && mine === token) document.body.append(bar); };
  const touched = () => { unsaved = true; status("You have unsaved changes."); };
  out.addEventListener("input", (e) => { if (e.target.type !== "file" && e.target !== newSection && e.target !== newTitle) touched(); });
  out.addEventListener("click", (e) => { if (["Remove", "Undo"].includes(e.target.textContent) || e.target === addButton) setTimeout(() => { if (e.target !== addButton || added.length) touched(); }); });
  ok.addEventListener("click", async () => {
    if (newText.value.trim()) addButton.click(); // a point typed but not yet added is saved too
    const add = added.filter((li) => !li.classList.contains("removed") && li._box.value.trim()).map((li) => Object.assign({ text: li._box.value.trim() }, li._new));
    let edited = []; ul.querySelectorAll("li[data-id]").forEach((li) => { const t = li._box.value.trim(); if (li.classList.contains("removed") || !t) edited.push({ item_id: li.dataset.id, delete: true }); else if (t !== li._orig) edited.push({ item_id: li.dataset.id, text: t }); });
    ok.disabled = okTop.disabled = barSave.disabled = true; say("Saving and preparing your profile for matching..."); setTimeout(() => status("Saving..."));
    try {
      let draftId = d.draft_id;
      if (locked) { // a confirmed version is never changed in place: copy it to a new draft and apply the edits there
        draftId = (await post("/v1/profile/edit", {})).draft_id;
        const pool = (await api("/v1/profile/draft?draft_id=" + draftId)).items;
        edited = edited.map((e) => {
          const old = d.items.find((i) => i.item_id === e.item_id);
          const at = pool.findIndex((i) => i.kind === old.kind && i.title === old.title && i.text === old.text);
          return Object.assign({}, e, { item_id: pool.splice(at, 1)[0].item_id });
        });
      }
      await post("/v1/profile/confirm", { draft_id: draftId, years_experience: Number(years.value), edited_items: edited, added_items: add, contact: Object.fromEntries(CONTACT.map(([k]) => [k, cbox[k].value.trim()])) });
      await until(async () => (await api("/v1/profile/draft?draft_id=" + draftId)).status === "confirmed", 240);
      unsaved = false;
      if (locked) { await route(); say("Saved."); toast("Saved."); } else location.hash = "#/settings";
    } catch (err) { say(err.message, true); status("Not saved: " + err.message); ok.disabled = okTop.disabled = barSave.disabled = false; }
  });
  const discard = h("button", { type: "button", class: "danger" }, "Discard this draft");
  discard.addEventListener("click", async () => {
    if (!confirm("Discard this draft and everything in it? Your last confirmed profile stays.")) return;
    discard.disabled = true;
    try { await api("/v1/profile/discard?draft_id=" + d.draft_id, { method: "POST" }); unsaved = false; await route(); say("Draft discarded."); } catch (err) { say(err.message, true); discard.disabled = false; }
  });
  out.append(ok, locked ? "" : h("div", { class: "row" }, discard));
  return out;
}
function toast(message) { // short confirmation where the eye is, at the bottom of the screen
  const t = h("div", { class: "savebar", role: "status" }, message); document.body.append(t); setTimeout(() => t.remove(), 4000);
}

// ---------------------------------------------------------------- learning (S-09)
async function viewLearning() {
  const l = await api("/v1/learning");
  const out = h("section", {}, h("h1", {}, "What the copilot has learned"), h("p", { class: "hint" }, "Everything here is stored on this computer and used only to rank your own lines and answers. Editing your profile does not appear here: the actions below do."));
  // heading, how it fills, and the content or an empty note
  const part = (title, how, content) => out.append(h("h2", {}, title), h("p", { class: "hint" }, "How this fills: " + how), content || h("p", { class: "muted" }, "None yet."));
  // "approved_answers" is recorded for every logged application, even with no answers: the list below shows the real ones
  const names = { fit_result: "Fit checks", edit: "Resumes approved", outcome: "Replies recorded", no_response: "No response", skip: "Jobs skipped" };
  const counts = Object.entries(l.signal_counts).filter(([k]) => k !== "approved_answers");
  part("Activity", "each fit check, approved resume, skipped job, recorded reply or unanswered application adds one.",
    counts.length && h("ul", { class: "plain" }, counts.map(([k, v]) => h("li", {}, (names[k] || label(k)) + ": " + v))));
  part("Outcomes by fit band", "log an application from a job you have checked, then record replies on it. An application you typed in by hand shows as \"Not linked to a checked job\".",
    l.outcomes_by_band.length && h("table", {}, h("thead", {}, h("tr", {}, ...["Fit", "Status", "Applications"].map((t) => h("th", {}, t)))), h("tbody", {}, l.outcomes_by_band.map((r) => h("tr", {}, h("td", {}, r.band === "unknown" ? "Not linked to a checked job" : label(r.band)), h("td", {}, label(r.status)), h("td", {}, r.count))))));
  part("Your edits to tailored resumes", "tailor a resume, change or delete a line, then press Approve and save. A line you delete is ranked lower next time.",
    l.edits.length && h("ul", { class: "plain" }, l.edits.map((e) => h("li", {}, h("span", { class: "muted small" }, e.section + ": "), h("span", { class: "was" }, e.before || "(removed)"), " to ", e.after || "(removed)"))));
  part("Approved answers kept for reuse", "fill a form that has a written question using the browser extension, check the answer, then press Yes, I submitted.",
    l.approved_answers.length && h("ul", { class: "plain" }, l.approved_answers.map((a) => h("li", {}, h("strong", {}, a.question), h("br"), a.answer))));
  part("Form field corrections", "on an application form page, change what a field means, then press Yes, I submitted. The choice is remembered for that website.",
    l.field_mappings.length && h("ul", { class: "plain" }, l.field_mappings.map((m) => h("li", {}, m.portal + ": \"" + m.label + "\" is " + (PATHS[m.path] || m.path)))));
  return out;
}

// ---------------------------------------------------------------- settings (S-10)
async function viewSettings() {
  const p = await api("/v1/preferences"), c = p.contact || {};
  const f = (name, text, v, type = "text") => h("label", {}, text, h("input", { name, type, value: v ?? "" }));
  const form = h("form", {}, h("h2", {}, "Contact details used on resumes and forms"), h("div", { class: "grid" }, f("full_name", "Full name", c.full_name), f("email", "Email", c.email, "email"), f("phone", "Phone", c.phone), f("location", "Location", c.location), f("linkedin", "LinkedIn", c.linkedin), f("github", "GitHub", c.github), f("portfolio", "Portfolio", c.portfolio), f("notice_period", "Notice period", p.notice_period)),
    h("h2", {}, "Tailoring and follow-up"), h("div", { class: "grid" }, f("ats_target", "ATS score target (50 to 95)", p.ats_target, "number"), f("followup_wait_days", "First wait, days (7 to 60)", p.followup_wait_days, "number"), f("second_wait_days", "Second wait, days (7 to 60)", p.second_wait_days, "number"), f("demo_wait_minutes", "Demo mode: use minutes instead of days (0 = off)", p.demo_wait_minutes, "number")),
    h("p", { class: "hint" }, "Waits apply to applications logged from now on."), h("button", { type: "submit" }, "Save settings"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); const v = (n) => form.elements[n].value.trim(), n = (k) => Number(form.elements[k].value);
    try { await send("PUT", "/v1/preferences", { contact: { full_name: v("full_name"), email: v("email"), phone: v("phone"), location: v("location"), linkedin: v("linkedin"), github: v("github"), portfolio: v("portfolio") }, notice_period: v("notice_period"), ats_target: n("ats_target"), followup_wait_days: n("followup_wait_days"), second_wait_days: n("second_wait_days"), demo_wait_minutes: n("demo_wait_minutes") }); say("Saved."); } catch (err) { say(err.message, true); }
  });
  return h("section", {}, h("h1", {}, "Settings"), form);
}

if (state.token) startSession().then(route, signOut); else route();
