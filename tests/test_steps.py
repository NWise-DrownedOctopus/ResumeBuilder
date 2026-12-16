"""The Resume page's seven steps: each step's status line, worked out from the Resume and the Career Record."""

import pytest

from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import ResumeBuilder


class FakeAI:
    """Stands in for the AI; status lines only care that one is set up."""


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def statuses(core, resume_id) -> dict[str, str]:
    return {step.name: step.status for step in core.steps(resume_id)}


def test_the_seven_steps_come_in_order_with_their_numbers(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    steps = jordan_core.steps(resume_id)

    assert [(s.number, s.name) for s in steps] == [
        (1, "Job Posting"), (2, "Match"), (3, "What to include"), (4, "Order"),
        (5, "Wording"), (6, "Summary"), (7, "Download"),
    ]


def test_a_new_resume_without_a_job_posting_says_so_and_has_nothing_included(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    assert statuses(jordan_core, resume_id) == {
        "Job Posting": "No Job Posting yet",
        "Match": "No Job Posting yet, so Match is unavailable",
        "What to include": "Nothing included yet",
        "Order": "Nothing to order yet",
        "Wording": "No Highlights included yet",
        "Summary": "The Career Record's default Summary, 7 words",
        "Download": "7 of 550 words",
    }


def test_included_items_are_counted_and_their_sections_named_in_order(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_position_included(resume_id, "pos-degree", True)
    jordan_core.set_skill_included(resume_id, "sk-python", True)
    jordan_core.move_section(resume_id, "education", -1)

    lines = statuses(jordan_core, resume_id)

    assert lines["What to include"] == "2 Positions, 2 Highlights and 1 Skill included"
    assert lines["Order"] == "Sections in this order: Education, Experience"
    assert lines["Wording"] == "0 of 2 Highlights reworded for this Resume"


def test_a_lone_position_is_counted_without_highlights(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-degree", True)

    assert statuses(jordan_core, resume_id)["What to include"] == "1 Position included"


def test_with_a_job_posting_but_no_ai_match_says_the_ai_is_not_set_up(jordan_core):
    resume_id = jordan_core.create_resume("Acme", "Acme wants Python and SQL.")

    lines = statuses(jordan_core, resume_id)

    assert lines["Job Posting"] == "5 words pasted"
    assert lines["Match"] == "The AI isn't set up, so Match is unavailable"


def test_match_says_when_it_is_ready_and_how_many_suggestions_wait(data_dir, write_record, jordan):
    class MatchingAI:
        def match(self, job_posting, career_record):
            return {
                "positions": [{"id": "pos-northwind", "reason": "Support work"}],
                "highlights": [],
                "skills": [{"id": "sk-sql", "reason": "The posting wants SQL"}],
            }

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=MatchingAI())
    resume_id = core.create_resume("Acme", "SQL analyst")
    assert statuses(core, resume_id)["Match"] == "Ready to suggest what to include from the Job Posting"

    core.match(resume_id)
    assert statuses(core, resume_id)["Match"] == "2 suggestions waiting for you"

    core.accept_suggestion(resume_id, "sk-sql")
    assert statuses(core, resume_id)["Match"] == "1 suggestion waiting for you"


def test_wording_counts_reworded_highlights_and_waiting_reword_suggestions(data_dir, write_record, jordan):
    class RewordingAI:
        def reword(self, job_posting, highlight_text, position_title, organization):
            return {"text": "Built a triage bot for support tickets"}

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=RewordingAI())
    resume_id = core.create_resume("Acme", "Support tooling")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.reword_highlight(resume_id, "hl-reports", "Automated weekly reports in Python")
    core.suggest_rewording(resume_id, "hl-triage-bot")

    assert statuses(core, resume_id)["Wording"] == (
        "1 of 2 Highlights reworded for this Resume, 1 Reword suggestion waiting"
    )


def test_summary_says_whether_it_is_empty_the_default_or_written_for_this_resume(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    jordan_core.set_summary(resume_id, "Support engineer for Acme.")
    assert statuses(jordan_core, resume_id)["Summary"] == "Written for this Resume, 4 words"

    jordan_core.set_summary(resume_id, "  ")
    assert statuses(jordan_core, resume_id)["Summary"] == "No Summary yet"


def test_download_says_how_far_over_the_word_target_the_resume_is(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_word_target(resume_id, 20)

    assert statuses(jordan_core, resume_id)["Download"] == "30 of 20 words, 10 over"


def test_a_career_record_with_problems_makes_match_unavailable_but_keeps_the_other_lines(
    jordan_core, write_record
):
    resume_id = jordan_core.create_resume("Acme", "SQL analyst")
    jordan_core.set_position_included(resume_id, "pos-degree", True)
    write_record("{ not json")
    with_ai = ResumeBuilder(jordan_core.data_dir, TEMPLATE_PATH, ai=FakeAI())

    lines = statuses(with_ai, resume_id)

    assert lines["Match"] == "Your Career Record has problems, so Match is unavailable"
    assert lines["What to include"] == "1 Position included"
    assert lines["Summary"] == "7 words"  # whether it is still the default can't be told
