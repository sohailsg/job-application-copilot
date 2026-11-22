"""Contact details taken from a resume without a model: regular expressions over the text plus the real hyperlinks
embedded in the PDF or Word file. Nothing is guessed, so nothing can be invented; the user reviews every value
when confirming the profile, and the form filler later uses the confirmed values."""
from __future__ import annotations

import io
import re
from urllib.parse import urlsplit

KEYS = ("full_name", "email", "phone", "location", "linkedin", "github", "portfolio", "notice_period")

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![\w/.])(\+?\d[\d\s().-]{8,16}\d)(?![\w/])")
_URL = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>()\[\]|,;]+|\b(?:linkedin\.com|github\.com)/[^\s<>()\[\]|,;]+")
_NOTICE = re.compile(r"(?i)notice\s+period\s*(?:is|of|:|-|–)?\s*([^\n|;]{1,30})")
_IMMEDIATE = re.compile(r"(?i)\b(immediately available|available immediately|immediate joiner)\b")
_LOCATION = re.compile(r"^[A-Z][A-Za-z.\- ]{1,30},\s*[A-Z][A-Za-z.\- ]{1,30}(?:,\s*[A-Z][A-Za-z.\- ]{1,30})?$")
_HEADINGS = {"resume", "curriculum vitae", "cv", "summary", "profile", "experience", "education", "skills", "projects",
             "contact", "objective"}


def extract_links(data: bytes, kind: str) -> list[str]:
    """Real hyperlinks stored in the file (the clickable ones, whose address may not appear in the text)."""
    links: list[str] = []
    try:
        if kind == "pdf":
            import fitz
            for page in fitz.open(stream=data, filetype="pdf"):
                links += [l["uri"] for l in page.get_links() if l.get("uri")]
        elif kind == "docx":
            import docx
            document = docx.Document(io.BytesIO(data))
            links += [r.target_ref for r in document.part.rels.values() if r.reltype.endswith("/hyperlink")]
    except Exception:  # noqa: BLE001 - a file whose links cannot be read still has its text
        pass
    return links


def _norm_url(url: str) -> str:
    url = url.strip().rstrip(".,;:)")
    return url if url.lower().startswith(("http://", "https://")) else "https://" + url


def _segments(url: str) -> list[str]:
    return [s for s in urlsplit(url).path.split("/") if s]


def _classify(urls: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    other: list[str] = []
    for raw in urls:
        url = _norm_url(raw)
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        if not host or host.startswith("mailto"):
            continue
        if host.endswith("linkedin.com") and _segments(url)[:1] == ["in"] and "linkedin" not in out:
            out["linkedin"] = url
        elif host == "github.com" and len(_segments(url)) == 1 and "github" not in out:
            out["github"] = url  # a profile (one path segment); two segments is a project repository
        elif not host.endswith(("linkedin.com", "github.com", "gmail.com", "google.com", "mailto")):
            other.append(url)
    for url in other:  # the first personal site: a bare domain or a portfolio-like page
        if len(_segments(url)) <= 2:
            out["portfolio"] = url
            break
    return out


def parse_contact(text: str, links: list[str] | None = None) -> dict[str, str]:
    """Return only the keys that were found. `text` is the resume text, `links` the embedded hyperlinks."""
    links = links or []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    head = "\n".join(lines[:12])
    out: dict[str, str] = {}

    mail = next((l[7:].split("?")[0] for l in links if l.lower().startswith("mailto:")), None) or \
        (_EMAIL.search(head) or _EMAIL.search(text) or [None])[0]
    if mail:
        out["email"] = mail.strip().lower()

    match = _PHONE.search(head) or _PHONE.search(text)
    if match and 10 <= len(re.sub(r"\D", "", match.group(1))) <= 15:
        out["phone"] = " ".join(match.group(1).split())

    web = [u for u in links if u.lower().startswith(("http://", "https://", "www."))]
    out.update(_classify(web + _URL.findall(text)))

    for line in lines[:6]:  # the name is the first short alphabetic line near the top
        words = line.replace(".", ". ").split()
        if (2 <= len(words) <= 4 and not re.search(r"[\d@:/|]", line) and line.lower() not in _HEADINGS
                and all(w[0].isupper() and w.replace(".", "").replace("-", "").isalpha() for w in words) and not line.endswith(".") and not any(w.lower().strip(".") in _HEADINGS for w in words)):
            out["full_name"] = " ".join(w.capitalize() if w.isupper() else w for w in line.split())
            break

    for line in lines[:10]:  # location: "City, State" next to the contact details, or a "Location:" line
        explicit = re.match(r"(?i)^(?:location|address|city)\s*[:\-]\s*(.{3,60})$", line)
        if explicit:
            out["location"] = explicit.group(1).strip()
            break
        for piece in re.split(r"\s[|•·●–—]\s|\s{3,}|\t", line):
            if "@" not in piece and not re.search(r"\d|http|www\.", piece) and _LOCATION.match(piece.strip()):
                out["location"] = piece.strip()
                break
        if "location" in out:
            break

    notice = _NOTICE.search(text)
    if notice:
        out["notice_period"] = notice.group(1).strip().rstrip(".")
    elif _IMMEDIATE.search(text):
        out["notice_period"] = "Immediate"
    return out


def merge(contacts: list[dict[str, str]]) -> dict[str, str]:
    """Several documents: the first value found for each key wins."""
    merged: dict[str, str] = {}
    for c in contacts:
        for k in KEYS:
            if c.get(k) and k not in merged:
                merged[k] = c[k]
    return merged
