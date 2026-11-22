// Injected into the page by the side panel with chrome.scripting.executeScript (files: ["page.js"]); the panel then
// calls one of these functions. FR-FORM-002/005: they read labels and types only. Never a value, never a password,
// OTP, CAPTCHA, hidden or file field. FR-FORM-006: nothing here submits a form or clicks a submit control.
// Only the user's own click on the portal's submit control does that.

function copilotReadForm() {
  const BLOCKED_TYPES = ["password", "hidden", "file", "submit", "button", "reset", "image"];
  const BLOCKED = /\b(password|passcode|otp|one[- ]time|captcha|verification code|cvv|card number|ssn)\b/i;
  const labelOf = (el) => {
    const byFor = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
    const ledBy = el.getAttribute("aria-labelledby");
    const text = el.getAttribute("aria-label") || (byFor && byFor.textContent) || (el.closest("label") && el.closest("label").textContent)
      || (ledBy && ledBy.split(" ").map((i) => (document.getElementById(i) || {}).textContent || "").join(" "))
      || el.placeholder || el.name || "";
    return text.replace(/\s+/g, " ").trim().slice(0, 300);
  };
  const fields = [];
  document.querySelectorAll("input, select, textarea").forEach((el, i) => {
    const type = el.tagName === "SELECT" ? "select" : el.tagName === "TEXTAREA" ? "textarea" : (el.type || "text").toLowerCase();
    if (BLOCKED_TYPES.includes(type) || el.disabled || el.autocomplete === "one-time-code") return;
    const label = labelOf(el);
    if (!label || BLOCKED.test(label) || BLOCKED.test(el.name || "") || BLOCKED.test(el.id || "")) return;
    const id = el.getAttribute("data-copilot-id") || "cf" + i;
    el.setAttribute("data-copilot-id", id);
    fields.push({ field_id: id, label, type, required: el.required,
                  options: el.tagName === "SELECT" ? [...el.options].map((o) => o.textContent.trim()).slice(0, 60) : [] });
  });
  return { url: location.origin + location.pathname, title: document.title.slice(0, 300), fields: fields.slice(0, 150) };
}

function copilotFill(values) {
  let filled = 0;
  for (const [id, value] of Object.entries(values)) {
    const el = document.querySelector('[data-copilot-id="' + CSS.escape(id) + '"]');
    if (!el || ["password", "hidden", "file"].includes((el.type || "").toLowerCase())) continue;
    if (el.tagName === "SELECT") {
      const option = [...el.options].find((o) => o.textContent.trim().toLowerCase() === String(value).toLowerCase());
      if (!option) continue;
      el.value = option.value;
    } else {
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    }
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.style.outline = "2px solid #2b7a3d";
    filled++;
  }
  return filled;
}

// Watches for the user's own submit. It sends an event only: no field values leave the page.
function copilotWatchSubmit(panelMessage) {
  if (window.__copilotWatching) return;
  window.__copilotWatching = true;
  const tell = () => chrome.runtime.sendMessage({ type: "copilot-submit-detected" }).catch(() => {});
  document.addEventListener("submit", tell, true);
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest('button[type="submit"], input[type="submit"], button:not([type])');
    if (b && b.form) tell();
  }, true);
}
