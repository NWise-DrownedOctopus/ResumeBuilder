"""Reword: the AI suggests new wording for an included Highlight to fit the Job Posting; the user decides."""

import json

import pytest

from resumebuilder.ai import AIUnavailable
from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import CoreError, ResumeBuilder

POSTING = "Support engineer to build LLM tooling for our help desk"
TRIAGE_BOT = "Cut ticket response time by 40% by building a triage bot"
SUGGESTED = "Built an LLM triage bot for the help desk, cutting ticket response time by 40%"


class FakeAI:
    """Stands in for Claude: replies with whatever the test gives it, or fails as told."""

    def __init__(self, reply=None, error: str | None = None):
        self.reply, self.error = reply, error
        self.calls = []

    def reword(self, job_posting, highlight_text, position_title, organization):
        self.calls.append((job_posting, highlight_text, position_title, organization))
        if self.error:
            raise AIUnavailable(self.error)
        return self.reply


@pytest.fixture
def make_core(data_dir, write_record, jordan):
    write_record(jordan)

    def make(ai) -> ResumeBuilder:
        return ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)

    return make


@pytest.fixture
def acme(make_core):
    """A Resume for a Job Posting, including Northwind and its Highlights."""
    resume_id = make_core(None).create_resume("Acme", POSTING)
    make_core(None).set_position_included(resume_id, "pos-northwind", True)
    return resume_id


def saved(data_dir, resume_id) -> dict:
    return json.loads((data_dir / "resumes" / f"{resume_id}.json").read_text(encoding="utf-8"))


def saved_highlight(data_dir, resume_id, highlight_id) -> dict:
    return next(
        h
        for s in saved(data_dir, resume_id)["sections"]
        for p in s["positions"]
        for h in p["highlights"]
        if h["id"] == highlight_id
    )


def test_a_suggestion_waits_beside_the_current_wording(make_core, acme, data_dir):
    ai = FakeAI({"text": f"  {SUGGESTED} "})
    core = make_core(ai)

    suggestion = core.suggest_rewording(acme, "hl-triage-bot")

    assert suggestion.suggested_text == SUGGESTED
    assert suggestion.current_text == TRIAGE_BOT
    assert core.rewording_suggestion(acme, "hl-triage-bot") == suggestion
    assert saved_highlight(data_dir, acme, "hl-triage-bot")["text"] == TRIAGE_BOT
    assert ai.calls == [(POSTING, TRIAGE_BOT, "Support Engineer", "Northwind Logistics")]


@pytest.fixture
def suggested(make_core, acme):
    """Acme, with Reword's suggestion waiting for the triage-bot Highlight."""
    core = make_core(FakeAI({"text": SUGGESTED}))
    core.suggest_rewording(acme, "hl-triage-bot")
    return core, acme


def test_accepting_makes_the_suggestion_this_resumes_wording(suggested, data_dir):
    core, resume_id = suggested

    core.accept_rewording(resume_id, "hl-triage-bot")

    highlight = saved_highlight(data_dir, resume_id, "hl-triage-bot")
    assert highlight["text"] == SUGGESTED and highlight["source_text"] == TRIAGE_BOT
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is None
    assert TRIAGE_BOT in (data_dir / "career-record.json").read_text(encoding="utf-8")


def test_the_suggestion_can_be_edited_before_accepting(suggested, data_dir):
    core, resume_id = suggested
    edited = "Built an LLM triage bot that cut ticket response time by 40%"

    core.accept_rewording(resume_id, "hl-triage-bot", f" {edited}  ")

    assert saved_highlight(data_dir, resume_id, "hl-triage-bot")["text"] == edited
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is None


def test_an_edit_cannot_empty_the_highlight(suggested, data_dir):
    core, resume_id = suggested
    before = saved(data_dir, resume_id)

    with pytest.raises(CoreError, match="untick it instead"):
        core.accept_rewording(resume_id, "hl-triage-bot", "  ")

    assert saved(data_dir, resume_id) == before


def test_rejecting_keeps_the_wording_and_drops_the_suggestion(suggested, data_dir):
    core, resume_id = suggested

    core.reject_rewording(resume_id, "hl-triage-bot")

    assert saved_highlight(data_dir, resume_id, "hl-triage-bot")["text"] == TRIAGE_BOT
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is None
    with pytest.raises(CoreError, match="no Reword suggestion"):
        core.accept_rewording(resume_id, "hl-triage-bot")


def test_an_ai_failure_shows_why_and_changes_nothing(suggested, make_core, data_dir):
    _, resume_id = suggested
    before = saved(data_dir, resume_id)
    core = make_core(FakeAI(error="Claude couldn't be reached; check your internet connection."))

    with pytest.raises(CoreError, match="check your internet connection") as raised:
        core.suggest_rewording(resume_id, "hl-triage-bot")

    assert "Nothing was changed" in str(raised.value)
    assert saved(data_dir, resume_id) == before


@pytest.mark.parametrize("bad_reply", [None, SUGGESTED, [], {}, {"text": "   "}, {"text": 40}])
def test_a_malformed_reply_changes_nothing(suggested, make_core, data_dir, bad_reply):
    _, resume_id = suggested
    before = saved(data_dir, resume_id)

    with pytest.raises(CoreError, match="couldn't be understood"):
        make_core(FakeAI(bad_reply)).suggest_rewording(resume_id, "hl-triage-bot")

    assert saved(data_dir, resume_id) == before


def test_reword_is_unavailable_without_a_job_posting(make_core):
    ai = FakeAI({"text": SUGGESTED})
    core = make_core(ai)
    resume_id = core.create_resume("General")
    core.set_position_included(resume_id, "pos-northwind", True)

    with pytest.raises(CoreError, match="needs a Job Posting"):
        core.suggest_rewording(resume_id, "hl-triage-bot")

    assert ai.calls == []
    assert core.why_reword_unavailable(resume_id) == "Reword needs a Job Posting: paste one into this Resume first."


def test_only_an_included_highlight_can_be_reworded(make_core, acme):
    ai = FakeAI({"text": SUGGESTED})
    core = make_core(ai)
    core.set_highlight_included(acme, "hl-triage-bot", False)

    with pytest.raises(CoreError, match="no Highlight"):
        core.suggest_rewording(acme, "hl-triage-bot")

    assert ai.calls == []


def test_changing_the_job_posting_drops_the_suggestion(suggested):
    core, resume_id = suggested

    core.set_job_posting(resume_id, POSTING)
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is not None

    core.set_job_posting(resume_id, "Data analyst, SQL")
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is None


def test_numbers_the_current_wording_does_not_have_are_pointed_out(make_core, acme):
    core = make_core(FakeAI({"text": "Built a triage bot across 3 help desks, cutting response time by 45% (from 40%)"}))

    suggestion = core.suggest_rewording(acme, "hl-triage-bot")

    assert suggestion.new_numbers == ["3", "45"]


def test_a_suggestion_keeping_the_same_numbers_has_none_pointed_out(suggested):
    core, resume_id = suggested

    assert core.rewording_suggestion(resume_id, "hl-triage-bot").new_numbers == []


def test_without_an_api_key_reword_says_where_to_put_one(make_core, acme, data_dir, tmp_path):
    from resumebuilder.ai import ClaudeAI

    env_file = tmp_path / "project" / ".env"
    before = saved(data_dir, acme)

    with pytest.raises(CoreError, match="no Claude API key") as raised:
        make_core(ClaudeAI(env_file)).suggest_rewording(acme, "hl-triage-bot")

    assert str(env_file) in str(raised.value)
    assert saved(data_dir, acme) == before


def test_rewording_by_hand_drops_the_suggestion_made_for_the_old_wording(suggested):
    core, resume_id = suggested

    core.reword_highlight(resume_id, "hl-triage-bot", TRIAGE_BOT)
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is not None

    core.reword_highlight(resume_id, "hl-triage-bot", "Built a triage bot")
    assert core.rewording_suggestion(resume_id, "hl-triage-bot") is None


def test_reverting_drops_the_suggestion_made_for_the_old_wording(make_core, acme):
    core = make_core(FakeAI({"text": SUGGESTED}))
    core.reword_highlight(acme, "hl-triage-bot", "Built a triage bot")
    core.suggest_rewording(acme, "hl-triage-bot")

    core.revert_highlight(acme, "hl-triage-bot")

    assert core.rewording_suggestion(acme, "hl-triage-bot") is None
