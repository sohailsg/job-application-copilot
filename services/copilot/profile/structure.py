"""Read a resume's text into profile points by its headings, without a model. Lines are copied from the file, so
nothing can be invented, and it takes milliseconds. The caller falls back to the model when too little is found.

Handles the two common shapes: marked bullet lists, and table-style resumes where each cell is its own line and the
bullet mark follows the text."""
from __future__ import annotations

import re
from datetime import date

MARKS = "-*•–—·▪●○■□◆➢➤✓►‣∙"
_MARKER = re.compile(rf"^\s*(?:[{re.escape(MARKS)}]+|\d{{1,2}}[.)](?=\s))\s*")

# heading words -> section; the first match wins, so the specific ones come first
_RULES = (
    ("skip", r"(profile|career|professional) (summary|objective)|summary|objective|about me|declaration|references|"
             r"personal (details|information)|contact( details)?|languages( known)?"),
    ("internship", r"(summer |winter |industrial )?(internships?|training)( experience)?"),
    ("experience", r"((work|professional|relevant) )?experience|employment( history)?|work history"),
    ("project", r"((academic|personal|key|live|major|minor|selected|relevant|notable|featured) )*projects?( work| experience)?"),
    ("education", r"education(al)?( (background|qualifications?|details))?|academic (background|qualifications?|details|"
                  r"profile|credentials)|qualifications?|scholastic (record|details)"),
    ("certification", r"(licen[cs]es and )?(certifications?|certificates)( and (courses|trainings?))?|(online )?courses"),
    ("achievement", r"((key|academic) )?(achievements?|accomplishments)|awards?( and (honou?rs|achievements?|"
                    r"recognitions?))?|honou?rs( and awards)?|achievements? and awards?"),
    ("activity", r"extra ?curriculars?( activities)?|co ?curriculars?( activities)?|(other )?activities|volunteer(ing)?"
                 r"( experience)?|positions? of responsibility|leadership( experience)?|interests|hobbies( and interests)?"),
    ("skill", r"((technical|key|core|soft|computer|it) )?(skills?( set)?|competenc(y|ies))( and (tools|abilities|interests))?|"
              r"tools( and technologies)?|areas? of expertise"),
)
_TITLE = {"experience": "Experience", "internship": "Internship", "project": "Projects", "education": "Education",
          "certification": "Certifications", "achievement": "Achievements", "activity": "Activities"}

_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_POINT = (r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ .'’]*\d{2,4}|\d{4}-\d{2}|\d{1,2}/\d{4}|"
          r"(?:19|20)\d{2})")
_RANGE = re.compile(rf"(?i)({_POINT})\s*(?:-|–|—|to)\s*({_POINT}|present|current|now|ongoing|till date)")
_SCORE = re.compile(r"(?i)\b\d{1,2}(\.\d{1,2})?\s*(cgpa|gpa|sgpa|%)|(cgpa|gpa)\s*[:\-]?\s*\d|\d{2}(\.\d+)?\s*percent")
_TABLE_HEAD = {"course", "degree", "year", "institute", "institution", "college", "school", "board", "university",
               "score", "percentage", "cgpa", "marks", "board/university", "examination", "qualification", "%",
               "passing year", "year of passing", "college/university", "result", "results"}


def heading(line: str) -> str | None:
    if len(line) > 45:
        return None
    key = " ".join(re.sub(r"[^a-z ]+", " ", line.lower().replace("&", " and ")).split())
    if not key or re.search(r"\d", line):
        return None
    return next((section for section, pattern in _RULES if re.fullmatch(pattern, key)), None)


def _clean(line: str) -> str:
    return " ".join(_MARKER.sub("", line).split())


def _is_mark(line: str) -> bool:
    return bool(_MARKER.match(line)) and not _clean(line)


def _split(source: str) -> list[tuple[str, list[str]]]:
    parts: list[tuple[str, list[str]]] = []
    for raw in source.splitlines():
        line = raw.strip()
        if not line:
            continue
        found = heading(line)
        if found:
            parts.append((found, []))
        elif parts:
            parts[-1][1].append(line)
    return parts


def _education(lines: list[str]) -> list[str]:
    cells = [c for c in (_clean(l) for l in lines) if c and c.lower().strip(" :") not in _TABLE_HEAD]
    scores = [i for i, c in enumerate(cells) if _SCORE.search(c) and len(c) <= 15]
    if scores:  # a table read cell by cell: the score closes each row
        rows, start = [], 0
        for i in scores:
            rows.append(", ".join(cells[start:i + 1]))
            start = i + 1
        return rows + ([", ".join(cells[start:])] if cells[start:] else [])
    out: list[str] = []
    for c in cells:
        if out and (c[0].islower() or c[0] == "(" or re.search(r"(?i)(\bof|\band|&|,|-|–)$", out[-1])):
            out[-1] += f" {c}"  # a wrapped line
        elif out and _RANGE.match(c):
            out[-1] += f", {c}"  # the years and score under a course
        else:
            out.append(c)
    return out


def _entry_title(headers: list[str], section: str) -> str:
    """'Role, Company' from the lines that head an entry, without its dates."""
    text_ = " ".join(headers)
    role = re.search(r"\(([^()\d]{3,80})\)\s*$", " ".join(_RANGE.sub("", text_).split()))
    text_ = " ".join(_RANGE.sub("", text_).split())
    if role and text_[:role.start()].strip():
        text_ = f"{role.group(1)}, {text_[:role.start()].strip()}"
    text_ = re.sub(r"\(\s*\)", "", text_).strip(" ,|-–—:")
    return ", ".join([p.strip() for p in re.split(r",|\s\|\s", text_) if p.strip()][:2])[:200] or _TITLE[section]


def _entries(lines: list[str], section: str) -> list[dict]:
    """Points of one section, each with the title of the entry it belongs to."""
    if section in ("certification", "achievement", "activity") and any(" • " in l for l in lines):
        joined = " ".join(lines)  # several names on a line, separated by dots and wrapped
        return [{"text": p.strip()[:400], "title": _TITLE[section], "entry": False}
                for p in joined.split("•") if len(p.strip()) >= 4]
    marks_after = sum(1 for l in lines if _is_mark(l)) >= 2
    marked = marks_after or any(_MARKER.match(l) for l in lines)
    dated = any(_RANGE.search(l) for l in lines)
    items: list[dict] = []
    headers: list[str] = []
    title, buffer, open_ = _TITLE[section], [], False

    def add(point: str, has_entry: bool) -> None:
        if len(point) >= 4:
            items.append({"text": point[:400], "title": title, "entry": has_entry})

    def start_entry() -> None:
        nonlocal title, headers
        if headers:
            title, headers = _entry_title(headers, section), []

    in_entry = False
    if marks_after:  # header lines, then the dates, then text followed by its mark
        for line in lines:
            if _is_mark(line):
                if buffer:
                    add(" ".join(buffer), in_entry)
                buffer = []
            elif _RANGE.search(line) and len(line) <= 40:
                headers, buffer, in_entry = buffer + [line], [], True
                start_entry()
            else:
                buffer.append(_clean(line))
        if buffer:
            add(" ".join(buffer), in_entry)
        return items

    for i, line in enumerate(lines):
        clean = _clean(line)
        if not clean:
            continue
        if _MARKER.match(line):
            start_entry()
            add(clean, in_entry)
            open_ = True
        elif open_ and items and clean[0].islower():
            items[-1]["text"] = f"{items[-1]['text']} {clean}"[:400]
        elif _RANGE.search(clean) and len(clean) <= 120:
            headers.append(clean)
            in_entry, open_ = True, False
        elif (marked or dated) and len(clean) <= 70 and not clean.endswith("."):
            headers.append(clean)  # a company, role or project name
            in_entry, open_ = True, False
        else:
            start_entry()
            add(clean, in_entry)
            open_ = True
    for leftover in headers:  # a section of short undated lines, for example certificate names
        add(leftover, False)
    return items


def _skills(lines: list[str]) -> tuple[list[str], list[str]]:
    skills, sentences = [], []
    for line in lines:
        clean = _clean(line)
        label = re.match(r"^[A-Za-z &/]{2,35}:\s*(.+)$", clean)
        body = label.group(1) if label else clean
        pieces = [p.strip(" .") for p in re.split(r"[,;|•·●▪■]|\s{3,}", body) if p.strip(" .")]
        if any(len(p.split()) > 6 for p in pieces):
            sentences.append(clean)  # a sentence about what was done, not a list of names
        else:
            skills += [p[:80] for p in pieces if len(p) > 1 or p.lower() in ("c", "r")]
    return list(dict.fromkeys(skills))[:60], sentences


def _month(point: str, today: date) -> int | None:
    low = point.lower()
    if low in ("present", "current", "now", "ongoing", "till date"):
        return today.year * 12 + today.month - 1
    if m := re.match(r"(\d{4})-(\d{2})", low):
        return int(m[1]) * 12 + int(m[2]) - 1
    if m := re.match(r"(\d{1,2})/(\d{4})", low):
        return int(m[2]) * 12 + int(m[1]) - 1
    if m := re.match(r"([a-z]{3})[a-z]*[ .'’]*(\d{2,4})", low):
        year = int(m[2]) + (2000 if len(m[2]) == 2 else 0)
        return year * 12 + _MONTHS.index(m[1]) if m[1] in _MONTHS else None
    return int(low) * 12 if low.isdigit() else None


def years_of_experience(source: str, work_lines: list[str], today: date) -> float:
    """What the resume says about itself, else the length of the dated jobs. Internships are not counted."""
    if m := re.search(r"(?i)\b(\d{1,2}(?:\.\d)?)\s*\+?\s*years?\s+(?:of\s+)?(?:[a-z]+\s+){0,3}experience", source):
        return float(m[1])
    months: set[int] = set()
    for line in work_lines:
        for start, end in _RANGE.findall(line):
            a, b = _month(start, today), _month(end, today)
            if a is not None and b is not None and 0 <= b - a <= 600:
                months |= set(range(a, b))
    return round(len(months) / 12, 1)


def parse_resume(source: str, today: date | None = None) -> dict:
    """{"items": [{"section", "title", "text"}], "skills": [...], "years_experience": float}"""
    items: list[dict] = []
    skills: list[str] = []
    work: list[str] = []
    for found, lines in _split(source):
        if found == "skip":
            continue
        if found == "skill":
            names, sentences = _skills(lines)
            skills += names
            items += [{"section": "skill_use", "title": "Skills", "text": s[:400]} for s in sentences]
        elif found == "education":
            items += [{"section": "education", "title": "Education", "text": t[:400]} for t in _education(lines)]
        else:
            if found == "experience":
                work += lines
            section = "experience" if found == "internship" else found
            for point in _entries(lines, found):
                actual = section
                if found == "certification" and point["entry"] and len(point["text"]) > 60:
                    actual = "project"  # dated work with descriptions is more than a certificate name
                title = point["title"] if point["title"] != _TITLE["internship"] else "Internship"
                items.append({"section": actual, "title": title, "text": point["text"]})
    return {"items": items, "skills": list(dict.fromkeys(skills)),
            "years_experience": years_of_experience(source, work, today or date.today())}


def enough(parsed: dict) -> bool:
    """True when the headings gave a usable profile; otherwise the model reads the file."""
    return len(parsed["items"]) >= 3 and len({i["section"] for i in parsed["items"]} | ({"skill"} if parsed["skills"] else set())) >= 2
