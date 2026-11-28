"""Deterministic resume rules (no LLM): grounding of drafted statements (FR-RESUME-004), the ATS score
(FR-RESUME-006), the layout check (FR-RESUME-005) and the job-specific file name (FR-RESUME-011)."""
from __future__ import annotations

import re
import unicodedata
from datetime import date

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?%?")
# A "tool-like" token: has an inner capital or a digit or a symbol (PostgreSQL, scikit-learn, C++, S3, Node.js),
# or is a capitalised word that is not the first word of the sentence (Kafka, Tableau, Google).
_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#./-]*[A-Za-z0-9+#]|[A-Za-z]")
STOP = set("""a an and are as at be by for from has have in into is it its of on or our that the their this to
with within we you your will who what which per via using use used across over under more most than then""".split())
COMMON_CAPS = {"I", "A", "The", "Built", "Led", "Wrote", "Created", "Developed", "Designed", "Automated", "Trained",
               "Managed", "Improved", "Delivered", "Analysed", "Analyzed", "Reduced", "Increased", "Worked"}


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFKC", word).lower().strip(".,;:()[]{}\"'")
    w = w.replace("isation", "ization").replace("ising", "izing").replace("ise", "ize")
    for suffix in ("ing", "es", "s"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            return w[: -len(suffix)]
    return w


def words(text: str) -> list[str]:
    return [_norm(w) for w in re.findall(r"[A-Za-z0-9+#.]+", text) if _norm(w) and _norm(w) not in STOP]


def numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip("%") for n in NUM.findall(text)}


def tool_tokens(text: str) -> set[str]:
    """Names a statement claims: tools, employers, credentials. Lower-cased for comparison."""
    out: set[str] = set()
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        for i, token in enumerate(_TOKEN.findall(sentence)):
            inner = any(c.isupper() for c in token[1:]) or any(c.isdigit() for c in token) or any(c in "+#" for c in token)
            capital = token[0].isupper() and i > 0 and token not in COMMON_CAPS
            if inner or capital:
                out.add(token.lower().rstrip("."))
    return out


def unsupported(statement: str, source: str, allowed: set[str] | frozenset = frozenset()) -> list[str]:
    """Return what the statement claims that the cited source does not hold: numbers and tool-like names.
    `allowed` are extra names that may appear (for example the job title the candidate is applying for)."""
    src_low = source.lower()
    bad = [n for n in numbers(statement) if n not in numbers(source)]
    bad += sorted(t for t in tool_tokens(statement) if t not in src_low and t not in allowed)
    return bad


# -- ATS score ------------------------------------------------------------------------------------------------
STANDARD_HEADINGS = ("Summary", "Experience", "Projects", "Skills", "Education", "Skill Highlights",
                     "Certifications", "Achievements", "Activities", "Additional")


def resume_text(blocks: dict) -> str:
    parts = [blocks.get("summary", "")]
    for section in blocks.get("sections", []):
        parts.append(section["heading"])
        for entry in section.get("entries", []):
            parts.append(entry.get("title", ""))
            parts += [b["text"] for b in entry.get("bullets", [])]
    parts.append(", ".join(blocks.get("skills", [])))
    return "\n".join(p for p in parts if p)


def covered(requirement: str, text_words: set[str]) -> bool:
    """A requirement counts as present when most of its content words appear in the resume."""
    req = [w for w in words(requirement) if len(w) > 1]
    if not req:
        return True
    hits = sum(1 for w in req if w in text_words)
    return hits / len(req) >= 0.6


def word_count(blocks: dict) -> int:
    return len(resume_text(blocks).split())


def length_limit(years: float) -> int:
    """About one page below 5 years of experience, two pages from 5 years."""
    return 650 if years < 5 else 1100


def ats_score(blocks: dict, requirements: list[dict], years: float = 0.0) -> dict:
    """Integer 0 to 100: keyword coverage (60), skill coverage (25), format checks (15). The breakdown sums to
    the total. Requirements: [{"text", "level"}]. Must-have requirements weigh 3, nice-to-have 1."""
    all_words = set(words(resume_text(blocks)))
    skill_words = set(words(", ".join(blocks.get("skills", []))))
    num = den = 0.0
    missing = []
    for r in requirements:
        weight = 3 if r.get("level") == "must" else 1
        den += weight
        if covered(r["text"], all_words):
            num += weight
        else:
            missing.append(r["text"])
    keyword = round(60 * num / den) if den else 60
    skill_hits = [r for r in requirements if covered(r["text"], skill_words)]
    # Many requirements are activities, not skills; full skill points at half of the requirements.
    skill = min(25, round(25 * len(skill_hits) / max(1, len(requirements) / 2)))
    headings = [s["heading"] for s in blocks.get("sections", [])]
    checks = {
        "single_column": True,  # the export is always one column of plain text
        "standard_headings": all(h in STANDARD_HEADINGS for h in headings),
        "length_ok": word_count(blocks) <= length_limit(years),
        "contact_present": bool((blocks.get("contact") or {}).get("email")),
        "no_tables_or_symbols": "|" not in resume_text(blocks) and "\t" not in resume_text(blocks),
    }
    fmt = 3 * sum(1 for ok in checks.values() if ok)
    total = keyword + skill + fmt
    return {"ats_score": total, "score_breakdown": {"keywords": keyword, "skills": skill, "format": fmt},
            "format_checks": checks, "missing_keywords": missing,
            "likelihood": "high" if total >= 80 else "medium" if total >= 60 else "low",
            "likelihood_label": "Estimate, not a guarantee"}


def check_layout(blocks: dict, years: float, ranking: dict[str, float]) -> tuple[dict, list[str]]:
    """FR-RESUME-005: plain text only, standard headings, within the length limit. Drops the lowest-ranked
    bullets first when the draft is too long. Returns the fixed blocks and the list of changes."""
    changes: list[str] = []
    rename = {"work experience": "Experience", "employment": "Experience", "professional experience": "Experience",
              "academic projects": "Projects", "personal projects": "Projects", "technical skills": "Skills",
              "qualifications": "Education", "profile": "Summary", "objective": "Summary"}
    for section in blocks.get("sections", []):
        fixed = rename.get(section["heading"].lower(), section["heading"])
        if fixed != section["heading"]:
            changes.append(f"Renamed heading '{section['heading']}' to '{fixed}'")
            section["heading"] = fixed
        for entry in section.get("entries", []):
            for b in entry.get("bullets", []):
                clean = " ".join(b["text"].replace("|", ",").replace("\t", " ").split())
                if clean != b["text"]:
                    changes.append("Replaced a table or tab layout with plain text")
                    b["text"] = clean
    limit = length_limit(years)
    while word_count(blocks) > limit:
        bullets = [(ranking.get(b.get("sources", [""])[0], 0.0), si, ei, bi)
                   for si, s in enumerate(blocks["sections"]) if s["heading"] != "Education"
                   for ei, e in enumerate(s["entries"]) for bi, b in enumerate(e["bullets"])]
        if len(bullets) <= 3:
            break
        _, si, ei, bi = min(bullets)
        removed = blocks["sections"][si]["entries"][ei]["bullets"].pop(bi)
        changes.append(f"Removed the least relevant line to fit {limit} words: {removed['text'][:60]}")
    for section in blocks.get("sections", []):
        section["entries"] = [e for e in section["entries"] if e["bullets"] or section["heading"] == "Education"]
    blocks["sections"] = [s for s in blocks.get("sections", []) if s["entries"]]
    return blocks, sorted(set(changes), key=changes.index)


def file_stem(company: str | None, role: str | None, name: str | None, day: date) -> str:
    """Company_Role_Name_YYYYMMDD, sanitised, at most 100 characters (FR-RESUME-011)."""
    def clean(part: str | None) -> str:
        part = unicodedata.normalize("NFKD", part or "").encode("ascii", "ignore").decode()
        return re.sub(r"[^A-Za-z0-9]+", "-", part).strip("-")
    parts = [clean(company) or "Company", clean(role) or "Role", clean(name) or "Resume", day.strftime("%Y%m%d")]
    stem = "_".join(parts)
    return stem[-100:] if len(stem) > 100 else stem
