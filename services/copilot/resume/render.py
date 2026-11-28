"""Resume export: Markdown, DOCX and PDF from the same blocks. Always one column, plain text, standard headings,
one font (FR-RESUME-002). Statements marked unsupported are never exported (FR-RESUME-004)."""
from __future__ import annotations

import html
import io


def _contact_line(blocks: dict) -> str:
    c = blocks.get("contact") or {}
    return " | ".join(v for v in (c.get("email"), c.get("phone"), c.get("location"), c.get("linkedin"),
                                  c.get("github"), c.get("portfolio")) if v)


def _sections(blocks: dict):
    """Yield (heading, [(entry title, [bullet text])]) in export order, Skills after Projects."""
    if blocks.get("summary"):
        yield "Summary", [("", [blocks["summary"]])]
    order = {"Experience": 0, "Projects": 1, "Skill Highlights": 2, "Education": 3, "Certifications": 4,
             "Achievements": 5, "Activities": 6, "Additional": 7}
    sections = sorted(blocks.get("sections", []), key=lambda s: order.get(s["heading"], 2))
    for s in sections:
        if s["heading"] == "Education" and blocks.get("skills"):
            yield "Skills", [("", [", ".join(blocks["skills"])])]
        yield s["heading"], [(e.get("title", ""), [b["text"] for b in e.get("bullets", [])
                                                     if b.get("status") != "unsupported"]) for e in s.get("entries", [])]
    if blocks.get("skills") and not any(s["heading"] == "Education" for s in sections):
        yield "Skills", [("", [", ".join(blocks["skills"])])]


def markdown(blocks: dict) -> str:
    c = blocks.get("contact") or {}
    out = [f"# {c.get('full_name') or 'Resume'}"]
    if _contact_line(blocks):
        out.append(_contact_line(blocks))
    for heading, entries in _sections(blocks):
        out.append(f"\n## {heading}")
        for title, bullets in entries:
            if title:
                out.append(f"\n**{title}**")
            if heading in ("Summary", "Skills"):
                out += bullets
            else:
                out += [f"- {b}" for b in bullets]
    return "\n".join(out).strip() + "\n"


def docx_bytes(blocks: dict) -> bytes:
    import docx
    from docx.shared import Pt

    document = docx.Document()
    style = document.styles["Normal"]
    style.font.name, style.font.size = "Calibri", Pt(10.5)
    c = blocks.get("contact") or {}
    document.add_heading(c.get("full_name") or "Resume", level=0)
    if _contact_line(blocks):
        document.add_paragraph(_contact_line(blocks))
    for heading, entries in _sections(blocks):
        document.add_heading(heading, level=1)
        for title, bullets in entries:
            if title:
                document.add_paragraph().add_run(title).bold = True
            for b in bullets:
                document.add_paragraph(b, style=None if heading in ("Summary", "Skills") else "List Bullet")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def pdf_bytes(blocks: dict) -> bytes:
    import fitz

    e = html.escape
    c = blocks.get("contact") or {}
    parts = [f"<h1>{e(c.get('full_name') or 'Resume')}</h1>"]
    if _contact_line(blocks):
        parts.append(f"<p>{e(_contact_line(blocks))}</p>")
    for heading, entries in _sections(blocks):
        parts.append(f"<h2>{e(heading)}</h2>")
        for title, bullets in entries:
            if title:
                parts.append(f"<p><b>{e(title)}</b></p>")
            if heading in ("Summary", "Skills"):
                parts += [f"<p>{e(b)}</p>" for b in bullets]
            elif bullets:
                parts.append("<ul>" + "".join(f"<li>{e(b)}</li>" for b in bullets) + "</ul>")
    css = ("* {font-family: sans-serif; font-size: 10.5pt;} h1 {font-size: 17pt; margin: 0 0 2pt 0;} "
           "h2 {font-size: 12pt; margin: 9pt 0 3pt 0; border-bottom: 1px solid #888;} p {margin: 1pt 0;} "
           "ul {margin: 1pt 0 3pt 0;} li {margin: 0;}")
    story = fitz.Story(html="".join(parts), user_css=css)
    buffer = io.BytesIO()
    writer = fitz.DocumentWriter(buffer)
    page = fitz.paper_rect("a4")
    where = page + (48, 48, -48, -48)
    more = True
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    return buffer.getvalue()
