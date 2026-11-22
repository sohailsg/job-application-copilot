"""Application status machine (FR-TRACK-010) and wait durations (FR-TRACK-004, FR-TRACK-005). No LLM."""
from __future__ import annotations

import re
from datetime import timedelta

STATUSES = ("applied", "following_up", "no_response", "replied", "interview", "test", "rejected", "withdrawn",
            "offer", "closed")
TERMINAL = {"no_response", "rejected", "withdrawn", "offer", "closed"}
OUTCOMES = {"rejected": "rejected", "interview": "interview", "test": "test", "offer": "offer", "other": "replied"}

ALLOWED: dict[str | None, set[str]] = {
    None: {"applied"},
    "applied": {"following_up", "replied", "interview", "test", "rejected", "offer", "withdrawn", "closed"},
    "following_up": {"no_response", "replied", "interview", "test", "rejected", "offer", "withdrawn", "closed"},
    "replied": {"interview", "test", "rejected", "offer", "withdrawn", "closed"},
    "interview": {"test", "interview", "rejected", "offer", "withdrawn", "closed"},
    "test": {"interview", "test", "rejected", "offer", "withdrawn", "closed"},
}


def can_move(current: str | None, target: str) -> bool:
    """Duplicate or out-of-order events are ignored: a terminal status never changes."""
    if current in TERMINAL:
        return False
    return target in ALLOWED.get(current, set())


_ISO = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def duration(iso: str) -> timedelta:
    """Parse the subset of ISO 8601 durations the timers use: PnD, PTnH, PTnM, PTnS and combinations."""
    match = _ISO.match(iso or "")
    if not match or not any(match.groups()):
        raise ValueError(f"not an ISO 8601 duration: {iso!r}")
    d, h, m, s = (int(g or 0) for g in match.groups())
    return timedelta(days=d, hours=h, minutes=m, seconds=s)


def waits(preferences: dict) -> tuple[str, str]:
    """First and second wait as ISO durations. Days are clamped to 7 to 60; a demo setting in minutes (1 to 120)
    overrides both so the whole cycle can be watched in one sitting."""
    demo = int(preferences.get("demo_wait_minutes") or 0)
    if demo > 0:
        demo = max(1, min(120, demo))
        return f"PT{demo}M", f"PT{demo}M"
    first = max(7, min(60, int(preferences.get("followup_wait_days") or 21)))
    second = max(7, min(60, int(preferences.get("second_wait_days") or 14)))
    return f"P{first}D", f"P{second}D"


def followup_fallback(role: str | None, company: str | None, applied: str, name: str | None) -> dict:
    """Deterministic follow-up email used when the model is unavailable (FR-TRACK-004)."""
    role, company = role or "the role", company or "your company"
    body = (f"Dear Hiring Team,\n\nI applied for the {role} position at {company} on {applied}. I remain very "
            f"interested in the role and would be glad to share anything else that helps your review.\n\n"
            f"Could you let me know whether there is an update on my application?\n\nThank you for your time.\n\n"
            f"Kind regards,\n{name or ''}").rstrip()
    return {"subject": f"Following up on my application for {role}", "body": body}
