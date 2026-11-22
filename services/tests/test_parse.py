import io
import zipfile

import pytest

from copilot.profile.parse import Rejected, clean_line, detect, extract_text, grounded

SOURCE = "Built Power BI dashboards for weekly sales used by 12 store managers. Trained a model on 40,000 records."


def test_detect_uses_content_not_extension():
    assert detect(b"%PDF-1.7 ...", "cv.pdf") == "pdf"
    assert detect(b"%PDF-1.7 ...", "cv.txt") == "pdf"
    assert detect(b"hello world, plain text", "cv.txt") == "txt"
    with pytest.raises(Rejected):
        detect(b"not a resume\x00\x01\x02", "cv.pdf")
    with pytest.raises(Rejected):
        detect(b"MZ\x90\x00 an executable", "cv.docx")


def test_detect_docx_needs_word_document_part():
    def archive(*names):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n in names:
                z.writestr(n, "x")
        return buf.getvalue()
    assert detect(archive("word/document.xml", "[Content_Types].xml"), "cv.docx") == "docx"
    with pytest.raises(Rejected, match="unsupported_type"):
        detect(archive("xl/workbook.xml"), "cv.docx")


def test_short_text_is_rejected_as_image_only():
    with pytest.raises(Rejected, match="no_text_found"):
        extract_text(b"  tiny  ", "txt")


def test_grounded_accepts_source_lines_and_rejects_invented_ones():
    assert grounded("Built Power BI dashboards for weekly sales used by 12 store managers", SOURCE)
    assert grounded("Trained a model on 40,000 records", SOURCE)
    assert not grounded("Improved dashboard latency by 40% for 300 users", SOURCE)  # numbers not in the source
    assert not grounded("Led a team of analysts at Globex", SOURCE)                  # words not in the source


def test_clean_line_strips_markers():
    assert clean_line("- Built dashboards") == "Built dashboards"
    assert clean_line("•  Wrote  SQL") == "Wrote SQL"
    assert clean_line("2) Item two") == "Item two"
    assert clean_line("Power BI-based reports") == "Power BI-based reports"
