"""Unit tests for the resume, form and tracking rules. No database, engine or model is needed."""
from datetime import date, timedelta

import pytest

from copilot.api.routes import ApproveIn, apply_edits
from copilot.resume import render
from copilot.resume.workers import build_blocks, ground_draft
from copilot.rules import forms as fr
from copilot.rules import resume as rr
from copilot.rules import track as rt


# -- grounding --------------------------------------------------------------------------------------------
def test_invented_number_is_unsupported():
    assert rr.unsupported("Improved latency by 40%", "Wrote SQL queries on PostgreSQL") != []


def test_supported_rewrite_passes():
    src = "Data Analyst, Northwind Retail Built Power BI dashboards for weekly sales used by 12 store managers"
    assert rr.unsupported("Built Power BI dashboards used by 12 store managers", src) == []


def test_invented_tool_is_unsupported():
    bad = rr.unsupported("Built Tableau dashboards for sales", "Built Power BI dashboards for weekly sales")
    assert "tableau" in bad


def test_ground_draft_keeps_original_on_failure_and_lists_removal():
    numbered = {1: {"item_id": "a", "title": "Analyst", "text": "Wrote SQL queries on PostgreSQL"}}
    profile = {"skills_text": "SQL", "years_experience": 2, "current_title": "Analyst"}
    result = {"summary": {"text": "Analyst with 9 years of Spark.", "sources": [1]},
              "lines": [{"id": 1, "text": "Wrote SQL queries that cut cost by 40%"}]}
    drafted, summary, removed = ground_draft(result, numbered, profile)
    assert drafted["a"]["text"] == "Wrote SQL queries on PostgreSQL" and summary is None and len(removed) == 2


# -- ats score and layout ---------------------------------------------------------------------------------
BLOCKS = {"contact": {"email": "a@b.co"}, "summary": "Analyst with SQL and Python.",
          "sections": [{"heading": "Experience", "entries": [{"title": "Analyst", "bullets": [
              {"text": "Wrote SQL queries on PostgreSQL", "sources": ["a"]},
              {"text": "Automated reports in Python", "sources": ["b"]}]}]}], "skills": ["SQL", "Python"]}
REQS = [{"text": "SQL", "level": "must"}, {"text": "Python", "level": "must"}, {"text": "Kubernetes", "level": "nice"}]


def test_ats_breakdown_sums_to_total_and_lists_missing():
    r = rr.ats_score(BLOCKS, REQS, 2)
    assert sum(r["score_breakdown"].values()) == r["ats_score"] and 0 <= r["ats_score"] <= 100
    assert r["missing_keywords"] == ["Kubernetes"] and r["likelihood_label"] == "Estimate, not a guarantee"


def test_layout_renames_headings_and_trims_to_limit():
    blocks = {"sections": [{"heading": "Work Experience", "entries": [{"title": "T", "bullets": [
        {"text": ("word " * 200).strip(), "sources": [str(i)]} for i in range(8)]}]}], "skills": [], "summary": ""}
    fixed, changes = rr.check_layout(blocks, 1, {str(i): i / 10 for i in range(8)})
    assert fixed["sections"][0]["heading"] == "Experience" and rr.word_count(fixed) <= 650 and changes


def test_file_stem_is_sanitised_and_short():
    stem = rr.file_stem("Acme & Co.", "Data Analyst / BI", "Ana Pérez", date(2026, 11, 22))
    assert stem == "Acme-Co_Data-Analyst-BI_Ana-Perez_20261122"
    assert len(rr.file_stem("x" * 200, "y", "z", date(2026, 1, 1))) <= 100


def test_exports_hold_text_and_skip_unsupported_lines():
    blocks = {**BLOCKS, "sections": [{"heading": "Experience", "entries": [{"title": "Analyst", "bullets": [
        {"text": "kept line", "sources": ["a"]}, {"text": "dropped line", "sources": ["b"], "status": "unsupported"}]}]}]}
    md = render.markdown(blocks)
    assert "kept line" in md and "dropped line" not in md
    assert render.pdf_bytes(blocks)[:5] == b"%PDF-" and render.docx_bytes(blocks)[:2] == b"PK"


def test_apply_edits_changes_text_only_and_removes_blank():
    final = apply_edits(BLOCKS, ApproveIn(summary="New summary", bullets={"a": "Edited", "b": ""}))
    bullets = final["sections"][0]["entries"][0]["bullets"]
    assert final["summary"] == "New summary" and [b["text"] for b in bullets] == ["Edited"]
    assert BLOCKS["sections"][0]["entries"][0]["bullets"][1]["text"] == "Automated reports in Python"  # input untouched


def test_build_blocks_projects_first_on_feedback():
    mapping = {"lines": [{"item_id": "1", "title": "Job, Co", "text": "x", "section": "experience"},
                         {"item_id": "2", "title": "Proj", "text": "y", "section": "project"}], "skills": []}
    blocks = build_blocks(mapping, {}, "s", {}, "keep projects first")
    assert [s["heading"] for s in blocks["sections"]] == ["Projects", "Experience"]


# -- forms ------------------------------------------------------------------------------------------------
def test_form_rules_classify_and_block_secrets():
    assert fr.classify_by_rule("Email address *")[0] == "contact.email"
    assert fr.classify_by_rule("Current CTC") is None
    assert not fr.allowed_field({"label": "Password", "type": "text"})
    assert not fr.allowed_field({"label": "x", "type": "password"})
    assert not fr.allowed_field({"label": "Enter the OTP", "type": "text"})
    assert fr.allowed_field({"label": "Full name", "type": "text"})


def test_url_loses_query_and_values_come_from_profile():
    assert fr.clean_url("https://Jobs.Acme.com/apply/1?utm=x#top") == ("https://Jobs.Acme.com/apply/1", "jobs.acme.com")
    assert fr.value_for("contact.first_name", {"full_name": "Ana Rao Singh"}, {}, {}) == "Ana"
    assert fr.value_for("contact.last_name", {"full_name": "Ana Rao Singh"}, {}, {}) == "Rao Singh"
    assert fr.value_for("profile.years_experience", {}, {"years_experience": 2.0}, {}) == "2"


# -- tracking ---------------------------------------------------------------------------------------------
def test_status_machine():
    assert rt.can_move("applied", "following_up") and rt.can_move("following_up", "no_response")
    assert not rt.can_move("rejected", "no_response")      # late timer after a rejection (FR-TRACK-010)
    assert not rt.can_move("applied", "no_response")       # must pass through following up
    assert rt.can_move("interview", "offer") and not rt.can_move("withdrawn", "applied")


def test_durations_and_waits():
    assert rt.duration("P21D") == timedelta(days=21) and rt.duration("PT5M") == timedelta(minutes=5)
    with pytest.raises(ValueError):
        rt.duration("21 days")
    assert rt.waits({}) == ("P21D", "P14D")
    assert rt.waits({"followup_wait_days": 2, "second_wait_days": 99}) == ("P7D", "P60D")
    assert rt.waits({"demo_wait_minutes": 3}) == ("PT3M", "PT3M")


def test_followup_fallback_names_role_company_and_date():
    mail = rt.followup_fallback("Data Analyst", "Acme", "22 November 2026", "Ana")
    assert "Data Analyst" in mail["subject"] and "Acme" in mail["body"] and "22 November 2026" in mail["body"]


# -- extension safety (FR-FORM-002, FR-FORM-005, FR-FORM-006) ----------------------------------------------
import re
from pathlib import Path

EXT = next((p for p in (Path(__file__).resolve().parents[2] / "extension", Path("/app/extension")) if p.is_dir()), None)


@pytest.mark.skipif(EXT is None, reason="extension folder not mounted")
def test_extension_never_submits_and_never_reads_values():
    code = "\n".join(p.read_text(encoding="utf-8") for p in EXT.glob("*.js"))
    assert not re.search(r"\.submit\s*\(", code), "form.submit() found"
    assert not re.search(r"requestSubmit|dispatchEvent\(\s*new\s+(Event|MouseEvent)\(\s*['\"](submit|click)", code)
    assert not re.search(r"\.(click)\s*\(\s*\)", code), "synthetic click found"
    assert "eval(" not in code and "new Function" not in code and "importScripts" not in code  # no remote or dynamic code
    reads = "\n".join(re.findall(r"function copilotReadForm.*?\n}\n", code, flags=re.S))
    assert ".value" not in reads, "the form reader must not read field values"
    assert "password" in reads and "hidden" in reads and "file" in reads
    manifest = (EXT / "manifest.json").read_text(encoding="utf-8")
    assert '"<all_urls>"' not in manifest and "http://*/*" not in manifest and "https://*/*" not in manifest


# -- contact details from the resume ------------------------------------------------------------------------
from copilot.profile.contact import merge, parse_contact


def test_contact_from_text_and_embedded_links():
    text = ("ASHA VERMA\nPune, Maharashtra | asha.verma@example.test | +91 98765 43210\n"
            "github.com/asha-v github.com/asha-v/clickstream\nPortfolio: https://asha.dev\nNotice period: 30 days\n")
    c = parse_contact(text, ["https://www.linkedin.com/in/asha-v-real/", "mailto:asha@work.test"])
    assert c["full_name"] == "Asha Verma" and c["location"] == "Pune, Maharashtra" and c["phone"] == "+91 98765 43210"
    assert c["linkedin"] == "https://www.linkedin.com/in/asha-v-real/"   # a link hidden behind text is found
    assert c["github"] == "https://github.com/asha-v"                    # the profile, not the repository
    assert c["portfolio"] == "https://asha.dev" and c["notice_period"] == "30 days" and c["email"] == "asha@work.test"


def test_contact_never_invents_and_merges_first_wins():
    assert parse_contact("Summary\nData analyst with SQL.\nExperience\n") == {}
    assert merge([{"email": "a@x.io"}, {"email": "b@x.io", "phone": "9876543210"}]) == {"email": "a@x.io", "phone": "9876543210"}
