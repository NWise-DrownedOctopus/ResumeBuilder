"""Rewording a Highlight for one Resume, saving it back to the Career Record, and reverting it."""

import io
import json

import pytest
from docx import Document

from resumebuilder.core import CoreError

TRIAGE_BOT = "Cut ticket response time by 40% by building a triage bot"
REWORDED = "Built an LLM triage bot that cut ticket response time by 40%"


@pytest.fixture
def two_resumes(core, write_record, jordan):
    """Jordan's Career Record, and two Resumes that both include Northwind and its Highlights."""
    write_record(jordan)
    ids = core.create_resume("Acme"), core.create_resume("Globex")
    for resume_id in ids:
        core.set_position_included(resume_id, "pos-northwind", True)
    return ids


def saved_highlight(data_dir, resume_id, highlight_id) -> dict:
    saved = json.loads((data_dir / "resumes" / f"{resume_id}.json").read_text(encoding="utf-8"))
    return next(
        h for s in saved["sections"] for p in s["positions"] for h in p["highlights"] if h["id"] == highlight_id
    )


def docx_paragraphs(content: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(content)).paragraphs if p.text.strip()]


def career_highlight_text(data_dir, highlight_id) -> str:
    record = json.loads((data_dir / "career-record.json").read_text(encoding="utf-8"))
    return next(
        h["text"] for s in record["sections"] for p in s["positions"] for h in p["highlights"] if h["id"] == highlight_id
    )


def test_rewording_changes_only_this_resume(core, data_dir, two_resumes):
    acme, globex = two_resumes

    core.reword_highlight(acme, "hl-triage-bot", f"  {REWORDED} ")

    assert saved_highlight(data_dir, acme, "hl-triage-bot")["text"] == REWORDED
    assert saved_highlight(data_dir, globex, "hl-triage-bot")["text"] == TRIAGE_BOT
    assert career_highlight_text(data_dir, "hl-triage-bot") == TRIAGE_BOT
    assert core.change_flags(acme) == [] and core.change_flags(globex) == []


def test_a_highlight_cannot_be_reworded_to_nothing(core, data_dir, two_resumes):
    acme, _ = two_resumes

    with pytest.raises(CoreError, match="untick it instead"):
        core.reword_highlight(acme, "hl-triage-bot", "   ")

    assert saved_highlight(data_dir, acme, "hl-triage-bot")["text"] == TRIAGE_BOT


def test_only_highlights_on_this_resume_can_be_reworded(core, two_resumes):
    acme, _ = two_resumes
    core.set_highlight_included(acme, "hl-triage-bot", False)

    with pytest.raises(CoreError, match="no Highlight"):
        core.reword_highlight(acme, "hl-triage-bot", REWORDED)


def test_the_docx_uses_the_reworded_text(core, two_resumes):
    acme, globex = two_resumes

    core.reword_highlight(acme, "hl-triage-bot", REWORDED)

    assert REWORDED in docx_paragraphs(core.generate_docx(acme).content)
    assert TRIAGE_BOT in docx_paragraphs(core.generate_docx(globex).content)


def test_saving_back_makes_the_rewording_the_career_record_text(core, data_dir, two_resumes):
    acme, globex = two_resumes
    core.reword_highlight(acme, "hl-triage-bot", REWORDED)

    core.save_highlight_back(acme, "hl-triage-bot")

    assert career_highlight_text(data_dir, "hl-triage-bot") == REWORDED
    assert core.change_flags(acme) == []
    [flag] = core.change_flags(globex)
    assert (flag.item_id, flag.status, flag.now) == ("hl-triage-bot", "changed", REWORDED)
    assert saved_highlight(data_dir, globex, "hl-triage-bot")["text"] == TRIAGE_BOT


def test_saving_back_changes_nothing_else_in_the_career_record_file(core, data_dir, two_resumes, write_record, jordan):
    acme, _ = two_resumes
    del jordan["sections"][0]["positions"][0]["end"]  # optional, as a hand-edited file may leave it out
    write_record(jordan)
    core.reword_highlight(acme, "hl-triage-bot", REWORDED)

    core.save_highlight_back(acme, "hl-triage-bot")

    expected = json.loads(json.dumps(jordan))
    next(h for p in expected["sections"][0]["positions"] for h in p["highlights"] if h["id"] == "hl-triage-bot")[
        "text"
    ] = REWORDED
    assert json.loads((data_dir / "career-record.json").read_text(encoding="utf-8")) == expected


def test_a_highlight_deleted_from_the_career_record_cannot_be_saved_back(core, data_dir, two_resumes, write_record, jordan):
    acme, _ = two_resumes
    core.reword_highlight(acme, "hl-triage-bot", REWORDED)
    for position in jordan["sections"][0]["positions"]:
        position["highlights"] = [h for h in position["highlights"] if h["id"] != "hl-triage-bot"]
    write_record(jordan)

    with pytest.raises(CoreError, match="deleted from your Career Record"):
        core.save_highlight_back(acme, "hl-triage-bot")

    assert saved_highlight(data_dir, acme, "hl-triage-bot")["text"] == REWORDED


def test_reverting_takes_the_career_record_text_again(core, data_dir, two_resumes):
    acme, _ = two_resumes
    core.reword_highlight(acme, "hl-triage-bot", REWORDED)

    core.revert_highlight(acme, "hl-triage-bot")

    assert saved_highlight(data_dir, acme, "hl-triage-bot")["text"] == TRIAGE_BOT
    assert core.change_flags(acme) == []


def test_reverting_takes_the_latest_career_record_text(core, data_dir, two_resumes, write_record, jordan):
    acme, _ = two_resumes
    core.reword_highlight(acme, "hl-triage-bot", REWORDED)
    latest = "Cut ticket response time by 45% by building a triage bot"
    next(h for p in jordan["sections"][0]["positions"] for h in p["highlights"] if h["id"] == "hl-triage-bot")[
        "text"
    ] = latest
    write_record(jordan)

    core.revert_highlight(acme, "hl-triage-bot")

    assert saved_highlight(data_dir, acme, "hl-triage-bot")["text"] == latest
    assert core.change_flags(acme) == []
