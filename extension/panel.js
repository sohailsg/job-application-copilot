"use strict";
// Side panel: sign in, read the form's labels, show suggestions, fill on the user's press, ask "Did you submit?".
const $ = (id) => document.getElementById(id);
const S = { base: "", token: null, form: null, formId: null, values: {}, answers: [] };
const say = (m, err) => { $("msg").textContent = m || ""; $("msg").hidden = !m; $("msg").className = err ? "error" : ""; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const li = (text, cls) => { const e = document.createElement("li"); e.textContent = text; if (cls) e.className = cls; return e; };

async function api(path, method = "GET", body) {
  const headers = { "Content-Type": "application/json", Authorization: "Bearer " + S.token };
  if (method === "POST") headers["Idempotency-Key"] = crypto.randomUUID();
  const res = await fetch(S.base + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed (" + res.status + ")");
  return data;
}
async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) throw new Error("No active tab.");
  return tab;
}
// activeTab grants access to the current tab only after the user presses a button here.
async function inPage(func, args = []) {
  const tab = await activeTab();
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["page.js"] });
  const [res] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func, args });
  return res.result;
}

function show(signedIn) { $("auth").hidden = signedIn; $("main").hidden = !signedIn; }
$("signin").addEventListener("click", async () => {
  S.base = $("base").value.replace(/\/$/, "");
  try {
    const res = await fetch(S.base + "/v1/auth/signin", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: $("email").value, password: $("pw").value }) });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Sign in failed");
    S.token = data.token; $("pw").value = "";
    await chrome.storage.session.set({ token: S.token, base: S.base });
    await loadJobs(); show(true); say("");
  } catch (e) { say(e.message, true); }
});
$("signout").addEventListener("click", async () => { S.token = null; await chrome.storage.session.clear(); show(false); });

async function loadJobs() {
  const { jobs } = await api("/v1/jobs");
  const sel = $("job"); sel.replaceChildren();
  const none = document.createElement("option"); none.value = ""; none.textContent = "(no job: fill my details only)"; sel.append(none);
  for (const j of jobs) {
    const o = document.createElement("option"); o.value = j.job_id;
    o.textContent = (j.title || "Job") + " at " + (j.company || "?") + (j.resume_status === "approved" ? " (resume ready)" : "");
    sel.append(o);
  }
}

$("read").addEventListener("click", async () => {
  $("read").disabled = true; $("proposals").replaceChildren(); $("copy").hidden = true; $("ask").hidden = true;
  try {
    S.form = await inPage(() => copilotReadForm());
    if (!S.form.fields.length) throw new Error("No fillable fields found on this page.");
    say("Read " + S.form.fields.length + " fields. Asking your profile...");
    const sent = await api("/v1/applications/forms", "POST", { page_url: S.form.url, page_title: S.form.title,
      job_id: $("job").value || undefined, fields: S.form.fields });
    S.formId = sent.form_id;
    let f = null;
    for (let i = 0; i < 80 && !f; i++) { await sleep(3000); const x = await api("/v1/applications/forms/" + S.formId); if (x.proposals) f = x; }
    if (!f) throw new Error("Taking longer than usual. Press Read form again in a minute.");
    S.values = {}; S.answers = [];
    const ul = $("proposals");
    for (const p of f.proposals) {
      if (p.value) {
        S.values[p.field_id] = p.value;
        if (p.kind === "question") S.answers.push({ question: p.label, answer: p.value });
        ul.append(li(p.label + ": " + (p.value.length > 60 ? p.value.slice(0, 60) + "..." : p.value)));
      } else ul.append(li(p.label + ": " + (p.flag || "left empty"), "flag"));
    }
    const entries = Object.entries(f.copy_panel);
    $("copy").hidden = !entries.length; $("copylist").replaceChildren(...entries.map(([k, v]) => li(k + ": " + v)));
    $("fill").disabled = !Object.keys(S.values).length; $("watch").disabled = false;
    say("Ready. Review the suggestions, then press Fill.");
  } catch (e) { say(e.message, true); } finally { $("read").disabled = false; }
});
$("fill").addEventListener("click", async () => {
  try { const n = await inPage((v) => copilotFill(v), [S.values]); say("Filled " + n + " field(s). Check them, then submit on the page yourself."); }
  catch (e) { say(e.message, true); }
});
$("watch").addEventListener("click", async () => {
  try { await inPage(() => copilotWatchSubmit()); say("Watching for your own submit click."); }
  catch (e) { say(e.message, true); }
});
chrome.runtime.onMessage.addListener((m) => { if (m.type === "copilot-submit-detected" && S.formId) { $("ask").hidden = false; say("A submit click was detected."); } });

async function answer(a) {
  try {
    await api("/v1/applications/forms/" + S.formId + "/submitted", "POST", { answer: a, approved_answers: a === "yes" ? S.answers.slice(0, 20) : [], corrections: [] });
    $("ask").hidden = a !== "later";
    say(a === "yes" ? "Application logged. Open the web app to follow it." : a === "no" ? "Noted: not submitted." : "OK, ask me again later.");
  } catch (e) { say(e.message, true); }
}
$("yes").addEventListener("click", () => answer("yes"));
$("no").addEventListener("click", () => answer("no"));
$("later").addEventListener("click", () => answer("later"));

(async () => {
  const s = await chrome.storage.session.get(["token", "base"]);
  if (s.token) { S.token = s.token; S.base = s.base; try { await loadJobs(); show(true); } catch (e) { show(false); } }
})();
