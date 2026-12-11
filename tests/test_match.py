"""Match: the AI suggests which Positions, Highlights and Skills a Resume should include; the user decides."""

import json

import pytest

from resumebuilder.ai import AIUnavailable
from resumebuilder.core import CoreError, ResumeBuilder
from resumebuilder.config import TEMPLATE_PATH

POSTING = "Support engineer who loves Python automation"


class FakeAI:
    """Stands in for Claude: replies with whatever the test gives it, or fails as told."""

    def __init__(self, reply=None, error: str | None = None):
        self.reply, self.error = reply, error
        self.calls = []

    def match(self, job_posting, career_record):
        self.calls.append((job_posting, career_record))
        if self.error:
            raise AIUnavailable(self.error)
        return self.reply


def reply(positions=(), highlights=(), skills=()):
    def items(ids):
        return [{"id": i, "reason": f"The posting asks for what {i} shows"} for i in ids]

    return {"positions": items(positions), "highlights": items(highlights), "skills": items(skills)}


@pytest.fixture
def make_core(data_dir, write_record, jordan):
    write_record(jordan)

    def make(ai) -> ResumeBuilder:
        return ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)

    return make


def saved(data_dir, resume_id) -> dict:
    return json.loads((data_dir / "resumes" / f"{resume_id}.json").read_text(encoding="utf-8"))


def included(data_dir, resume_id):
    resume = saved(data_dir, resume_id)
    positions = {p["id"]: [h["id"] for h in p["highlights"]] for s in resume["sections"] for p in s["positions"]}
    skills = [k["id"] for g in resume["skill_groups"] for k in g["skills"]]
    return positions, skills


def test_match_suggests_items_with_reasons_and_ticks_nothing(make_core, data_dir):
    ai = FakeAI(reply(positions=["pos-northwind"], highlights=["hl-reports"], skills=["sk-python"]))
    core = make_core(ai)
    resume_id = core.create_resume("Acme", POSTING)

    suggestions = core.match(resume_id)

    assert [(s.kind, s.id, s.label) for s in suggestions] == [
        ("position", "pos-northwind", "Support Engineer, Northwind Logistics"),
        ("highlight", "hl-reports", "Wrote Python scripts to automate weekly reports"),
        ("skill", "sk-python", "Python"),
    ]
    assert all(s.reason == f"The posting asks for what {s.id} shows" for s in suggestions)
    assert included(data_dir, resume_id) == ({}, [])
    assert core.match_suggestions(resume_id) == suggestions
    [(posting, _record)] = ai.calls
    assert posting == POSTING


def test_suggestions_for_items_not_in_the_career_record_are_discarded(make_core):
    core = make_core(
        FakeAI(
            reply(
                positions=["pos-invented", "hl-reports", "pos-degree", "pos-degree"],
                highlights=["hl-invented"],
                skills=["sk-rust", "sk-sql"],
            )
        )
    )
    resume_id = core.create_resume("Acme", POSTING)

    assert [(s.kind, s.id) for s in core.match(resume_id)] == [("position", "pos-degree"), ("skill", "sk-sql")]


def test_items_already_on_the_resume_are_not_suggested(make_core):
    core = make_core(FakeAI(reply(positions=["pos-northwind"], highlights=["hl-reports"], skills=["sk-sql"])))
    resume_id = core.create_resume("Acme", POSTING)
    core.set_position_included(resume_id, "pos-northwind", True)

    assert [(s.kind, s.id) for s in core.match(resume_id)] == [("skill", "sk-sql")]


def test_a_suggestion_without_a_reason_is_discarded(make_core):
    core = make_core(
        FakeAI({"positions": [{"id": "pos-degree", "reason": "  "}], "highlights": [], "skills": []})
    )
    resume_id = core.create_resume("Acme", POSTING)

    assert core.match(resume_id) == []


@pytest.mark.parametrize(
    "bad_reply",
    [None, "Here are my picks: Python", [], {"positions": []}, {"positions": "all", "highlights": [], "skills": []},
     {"positions": [{"id": "pos-degree"}], "highlights": [], "skills": []}],
)
def test_a_malformed_reply_changes_nothing(make_core, data_dir, bad_reply):
    good = make_core(FakeAI(reply(skills=["sk-sql"])))
    resume_id = good.create_resume("Acme", POSTING)
    good.match(resume_id)
    before = saved(data_dir, resume_id)

    with pytest.raises(CoreError, match="couldn't be understood"):
        make_core(FakeAI(bad_reply)).match(resume_id)

    assert saved(data_dir, resume_id) == before


def test_an_ai_failure_shows_why_and_changes_nothing(make_core, data_dir):
    resume_id = make_core(None).create_resume("Acme", POSTING)
    before = saved(data_dir, resume_id)
    core = make_core(FakeAI(error="Claude couldn't be reached; check your internet connection."))

    with pytest.raises(CoreError, match="check your internet connection") as raised:
        core.match(resume_id)

    assert "Nothing was changed" in str(raised.value)
    assert saved(data_dir, resume_id) == before


def test_match_is_unavailable_without_a_job_posting(make_core):
    ai = FakeAI(reply(skills=["sk-sql"]))
    core = make_core(ai)
    resume_id = core.create_resume("General")

    with pytest.raises(CoreError, match="needs a Job Posting"):
        core.match(resume_id)

    assert ai.calls == []
    assert core.match_available(resume_id) == (False, "Match needs a Job Posting: paste one into this Resume first.")


@pytest.fixture
def matched(make_core):
    """A Resume for Acme with Match suggestions for Northwind, one of its Highlights, the degree and Python."""
    core = make_core(
        FakeAI(reply(positions=["pos-northwind", "pos-degree"], highlights=["hl-reports"], skills=["sk-python"]))
    )
    resume_id = core.create_resume("Acme", POSTING)
    core.match(resume_id)
    return core, resume_id


def waiting(core, resume_id):
    return [(s.kind, s.id) for s in core.match_suggestions(resume_id)]


def test_accepting_a_skill_ticks_it(matched, data_dir):
    core, resume_id = matched

    core.accept_suggestion(resume_id, "sk-python")

    assert included(data_dir, resume_id) == ({}, ["sk-python"])
    assert ("skill", "sk-python") not in waiting(core, resume_id)


def test_accepting_a_position_adds_it_with_only_the_highlights_match_suggested(matched, data_dir):
    core, resume_id = matched

    core.accept_suggestion(resume_id, "pos-northwind")
    assert included(data_dir, resume_id) == ({"pos-northwind": []}, [])

    core.accept_suggestion(resume_id, "hl-reports")
    assert included(data_dir, resume_id) == ({"pos-northwind": ["hl-reports"]}, [])


def test_accepting_a_highlight_adds_its_position_too(matched, data_dir):
    core, resume_id = matched

    core.accept_suggestion(resume_id, "hl-reports")

    assert included(data_dir, resume_id) == ({"pos-northwind": ["hl-reports"]}, [])
    assert waiting(core, resume_id) == [("position", "pos-degree"), ("skill", "sk-python")]


def test_rejecting_a_suggestion_ticks_nothing(matched, data_dir):
    core, resume_id = matched

    core.reject_suggestion(resume_id, "sk-python")

    assert included(data_dir, resume_id) == ({}, [])
    assert ("skill", "sk-python") not in waiting(core, resume_id)


def test_rejecting_a_position_rejects_its_highlights_too(matched, data_dir):
    core, resume_id = matched

    core.reject_suggestion(resume_id, "pos-northwind")

    assert waiting(core, resume_id) == [("position", "pos-degree"), ("skill", "sk-python")]


def test_accepting_all_ticks_everything_suggested(matched, data_dir):
    core, resume_id = matched

    core.accept_all_suggestions(resume_id)

    assert included(data_dir, resume_id) == ({"pos-northwind": ["hl-reports"], "pos-degree": []}, ["sk-python"])
    assert waiting(core, resume_id) == []


def test_rejecting_all_ticks_nothing(matched, data_dir):
    core, resume_id = matched

    core.reject_all_suggestions(resume_id)

    assert included(data_dir, resume_id) == ({}, [])
    assert waiting(core, resume_id) == []


def test_only_a_waiting_suggestion_can_be_accepted(matched):
    core, resume_id = matched
    core.reject_suggestion(resume_id, "sk-python")

    with pytest.raises(CoreError, match="no Match suggestion"):
        core.accept_suggestion(resume_id, "sk-python")
    with pytest.raises(CoreError, match="no Match suggestion"):
        core.accept_suggestion(resume_id, "sk-sql")


def test_a_suggestion_ticked_by_hand_is_no_longer_waiting(matched):
    core, resume_id = matched

    core.set_skill_included(resume_id, "sk-python", True)

    assert ("skill", "sk-python") not in waiting(core, resume_id)


def test_changing_the_job_posting_drops_the_suggestions(matched):
    core, resume_id = matched

    core.set_job_posting(resume_id, "Data analyst, SQL")

    assert waiting(core, resume_id) == []


def test_without_an_api_key_match_says_where_to_put_one(make_core, data_dir, tmp_path):
    from resumebuilder.ai import ClaudeAI

    env_file = tmp_path / "project" / ".env"
    core = make_core(ClaudeAI(env_file))
    resume_id = core.create_resume("Acme", POSTING)
    before = saved(data_dir, resume_id)

    with pytest.raises(CoreError, match="no Claude API key") as raised:
        core.match(resume_id)

    assert str(env_file) in str(raised.value)
    assert saved(data_dir, resume_id) == before
