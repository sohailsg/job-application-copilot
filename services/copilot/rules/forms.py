"""Form field classification rules (FR-FORM-003). Deterministic label patterns first; the model only sees the
labels these rules cannot place. A value is filled only at confidence 0.8 or more."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

FILL_THRESHOLD = 0.8
# Fields the extension must never read or send (FR-FORM-002, FR-FORM-005). The server drops them as well.
BLOCKED_TYPES = {"password", "hidden", "file", "submit", "button", "reset", "image"}
BLOCKED_LABEL = re.compile(r"(?i)\b(password|passcode|otp|one[- ]time|captcha|verification code|cvv|card number|ssn)\b")

PATHS = {
    "contact.full_name": "Full name",
    "contact.first_name": "First name",
    "contact.last_name": "Last name",
    "contact.email": "Email",
    "contact.phone": "Phone",
    "contact.location": "Current location / city",
    "contact.linkedin": "LinkedIn URL",
    "contact.github": "GitHub URL",
    "contact.portfolio": "Portfolio or website URL",
    "profile.years_experience": "Years of experience",
    "profile.current_title": "Current or last job title",
    "profile.current_company": "Current or last employer",
    "profile.education": "Highest education",
    "profile.skills": "Skills",
    "prefs.notice_period": "Notice period",
}

RULES: list[tuple[str, re.Pattern]] = [
    ("contact.first_name", re.compile(r"(?i)\b(first|given)\s*name\b")),
    ("contact.last_name", re.compile(r"(?i)\b(last|family|sur)\s*name\b|\bsurname\b")),
    ("contact.full_name", re.compile(r"(?i)^\s*(full\s*)?name\s*\*?\s*$|\bfull name\b|\byour name\b")),
    ("contact.email", re.compile(r"(?i)\be-?mail\b")),
    ("contact.phone", re.compile(r"(?i)\b(phone|mobile|contact number|telephone|whatsapp)\b")),
    ("contact.linkedin", re.compile(r"(?i)linked\s*in")),
    ("contact.github", re.compile(r"(?i)\bgit\s*hub\b")),
    ("contact.portfolio", re.compile(r"(?i)\b(portfolio|personal website|website|blog)\b")),
    ("contact.location", re.compile(r"(?i)\b(current (city|location)|location|city of residence|where are you based)\b")),
    ("profile.years_experience", re.compile(r"(?i)\b(years?|yrs?) of (work |total |relevant )?experience\b|\btotal experience\b")),
    ("profile.current_title", re.compile(r"(?i)\b(current|present|last|recent)\s+(job\s+)?(title|designation|role|position)\b")),
    ("profile.current_company", re.compile(r"(?i)\b(current|present|last|recent)\s+(employer|company|organi[sz]ation)\b")),
    ("profile.education", re.compile(r"(?i)\b(highest (education|qualification|degree)|education|degree|qualification)\b")),
    ("profile.skills", re.compile(r"(?i)\b(key |technical |primary )?skills\b")),
    ("prefs.notice_period", re.compile(r"(?i)\bnotice period\b|\bhow soon can you (join|start)\b")),
]


def clean_url(url: str) -> tuple[str, str]:
    """Drop the query string and fragment (FR-FORM-002). Returns (url, domain)."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")), (parts.hostname or "").lower()


def allowed_field(field: dict) -> bool:
    return (field.get("type") or "text").lower() not in BLOCKED_TYPES and not BLOCKED_LABEL.search(field.get("label") or "")


def is_question(field: dict) -> bool:
    """A free-text question for the answer drafter: a text area, or a long label phrased as a question."""
    label = (field.get("label") or "").strip()
    return field.get("type") == "textarea" or (len(label) > 30 and label.endswith("?"))


def classify_by_rule(label: str) -> tuple[str, float] | None:
    for path, pattern in RULES:
        if pattern.search(label):
            return path, 0.95
    return None


def value_for(path: str, contact: dict, profile: dict, prefs: dict) -> str | None:
    if path.startswith("contact."):
        key = path.split(".", 1)[1]
        full = (contact.get("full_name") or "").strip()
        if key == "first_name":
            return contact.get("first_name") or (full.split()[0] if full else None)
        if key == "last_name":
            return contact.get("last_name") or (" ".join(full.split()[1:]) if len(full.split()) > 1 else None)
        return contact.get(key) or None
    if path.startswith("prefs."):
        return prefs.get(path.split(".", 1)[1]) or None
    key = path.split(".", 1)[1]
    value = profile.get("skills_text" if key == "skills" else key)
    if isinstance(value, float):
        return f"{value:g}"
    return value or None
