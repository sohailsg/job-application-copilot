"""File type detection by content, text extraction and the deterministic grounding check for extracted lines."""
from __future__ import annotations

import io
import re
import zipfile

MAX_TEXT_CHARS = 20000


class Rejected(Exception):
    """The file is not accepted. The message is a short code the client can show."""


def detect(data: bytes, filename: str) -> str:
    """Return pdf, docx or txt from the file's bytes, never from its extension alone (VAL-01)."""
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            raise Rejected("corrupt_file") from None
        if "word/document.xml" in names:
            return "docx"
        raise Rejected("unsupported_type")
    if b"\x00" not in data[:4096] and filename.lower().endswith((".txt", ".md")):
        try:
            data[:4096].decode("utf-8")
            return "txt"
        except UnicodeDecodeError:
            pass
    raise Rejected("unsupported_type")


def extract_text(data: bytes, kind: str) -> str:
    if kind == "pdf":
        import fitz  # PyMuPDF
        try:
            doc = fitz.open(stream=data, filetype="pdf")
            text = "\n".join(page.get_text() for page in doc)
        except Exception:  # noqa: BLE001
            raise Rejected("corrupt_file") from None
    elif kind == "docx":
        import docx
        try:
            document = docx.Document(io.BytesIO(data))
        except Exception:  # noqa: BLE001
            raise Rejected("corrupt_file") from None
        text = "\n".join(p.text for p in document.paragraphs)
        for table in document.tables:
            text += "\n" + "\n".join(" | ".join(c.text for c in row.cells) for row in table.rows)
    else:
        text = data.decode("utf-8", errors="replace")
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < 40:
        raise Rejected("no_text_found")  # image-only files need OCR, which is off by default (D-03)
    return text[:MAX_TEXT_CHARS]


_MARKER = re.compile(r"^\s*(?:[-*•–—·▪●○]+|\d+[.)])\s+")


def clean_line(line: str) -> str:
    """Drop a leading bullet marker or list number and collapse whitespace."""
    return " ".join(_MARKER.sub("", line).split())


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"[a-z0-9+#.]+")


def grounded(line: str, source: str) -> bool:
    """A line extracted by the model must come from the document: every number in it appears in the source and
    most of its words do too. Catches invented figures and unrelated lines without a second model call."""
    low = source.lower()
    if any(n.replace(",", "") not in low.replace(",", "") for n in _NUM.findall(line)):
        return False
    words = _WORD.findall(line.lower())
    if not words:
        return False
    return sum(1 for w in words if w in low) / len(words) >= 0.7
