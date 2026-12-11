"""Career Interview: a conversation with the AI that builds the Career Record, one approved item at a time."""

import json

import pytest

from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import CoreError, ResumeBuilder
from interview_fake_ai import FakeAI, offline, says


@pytest.fixture
def make_core(data_dir):
    def make(ai) -> ResumeBuilder:
        return ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)

    return make


def saved_record(data_dir) -> dict:
    return json.loads((data_dir / "career-record.json").read_text(encoding="utf-8"))


def test_starting_an_interview_asks_the_first_question(make_core):
    ai = FakeAI(says("Let's start with your contact details. What's your full name?"))
    core = make_core(ai)

    interview = core.start_interview()

    assert [(e.speaker, e.text) for e in interview.messages] == [
        ("interviewer", "Let's start with your contact details. What's your full name?")
    ]
    assert ai.calls[0]["conversation"] == []
    assert ai.calls[0]["career_record"].is_empty()
    assert core.load_interview() == interview


def test_an_interview_for_the_whole_career_record_is_saved_in_the_shape_older_versions_load(make_core, data_dir):
    make_core(FakeAI(says("What's your full name?"))).start_interview()

    saved = json.loads((data_dir / "interview.json").read_text(encoding="utf-8"))
    assert set(saved) == {"schema_version", "messages", "proposal", "finished"}


BLUEBIRD = {
    "kind": "position",
    "section": "Experience",
    "organization": "Bluebird Foods",
    "title": "Data Analyst",
    "start": "2022-01",
    "end": "present",
    "highlights": ["Built a sales dashboard used by 30 store managers", "Cleaned five years of inventory data"],
}


def test_answers_go_to_the_interviewer_with_the_conversation_so_far(make_core):
    ai = FakeAI(says("What's your full name?"), says("Thanks, Casey. Where do you work now?"))
    core = make_core(ai)
    core.start_interview()

    interview = core.answer_interview("  Casey Morgan  ")

    assert ai.calls[1]["conversation"] == [
        {"speaker": "interviewer", "text": "What's your full name?"},
        {"speaker": "user", "text": "Casey Morgan"},
    ]
    assert interview.messages[-1].text == "Thanks, Casey. Where do you work now?"
    assert core.load_interview() == interview


def test_a_finished_position_is_shown_for_approval_and_saved_once_approved(make_core, data_dir):
    ai = FakeAI(
        says("Where do you work now?"),
        says("Here's that Position. Does it look right?", BLUEBIRD),
        says("Saved. Did you work anywhere before Bluebird?"),
    )
    core = make_core(ai)
    core.start_interview()
    interview = core.answer_interview("Data Analyst at Bluebird Foods since Jan 2022; built a dashboard ...")

    assert interview.proposal.organization == "Bluebird Foods"
    assert saved_record(data_dir)["sections"][0]["positions"] == []  # not saved until approved

    interview = core.approve_proposal()

    experience = saved_record(data_dir)["sections"][0]
    assert [(p["title"], p["organization"], p["start"], p["end"]) for p in experience["positions"]] == [
        ("Data Analyst", "Bluebird Foods", "2022-01", None)
    ]
    assert [h["text"] for h in experience["positions"][0]["highlights"]] == BLUEBIRD["highlights"]
    assert interview.proposal is None
    assert ai.calls[2]["conversation"][-1] == {
        "speaker": "note",
        "text": "Approved and saved to the Career Record: Position Data Analyst, Bluebird Foods (Experience).",
    }
    assert ai.calls[2]["career_record"].sections[0].positions[0].organization == "Bluebird Foods"
    assert interview.messages[-1].text == "Saved. Did you work anywhere before Bluebird?"


def test_a_draft_with_mixed_date_precision_is_not_saved(make_core, data_dir):
    mixed = {**BLUEBIRD, "start": "2022", "end": "2023-06"}
    core = make_core(FakeAI(says("Where do you work now?"), says("Here's that Position.", mixed)))
    core.start_interview()
    core.answer_interview("Data Analyst at Bluebird Foods")

    with pytest.raises(CoreError) as raised:
        core.approve_proposal()

    assert str(raised.value).endswith(
        'Position "Data Analyst at Bluebird Foods": start date 2022 and end date 2023-06 must both have a month, '
        "or both be a year only"
    )
    assert saved_record(data_dir)["sections"][0]["positions"] == []


def test_a_rejected_draft_is_not_saved_and_the_interviewer_hears_what_to_change(make_core, data_dir):
    revised = {**BLUEBIRD, "highlights": ["Built a sales dashboard used by 30 store managers"]}
    ai = FakeAI(
        says("Where do you work now?"),
        says("Here's that Position.", BLUEBIRD),
        says("Here it is without that Highlight.", revised),
    )
    core = make_core(ai)
    core.start_interview()
    core.answer_interview("Data Analyst at Bluebird Foods ...")

    interview = core.reject_proposal("  I didn't clean the inventory data, a colleague did  ")

    assert saved_record(data_dir)["sections"][0]["positions"] == []
    assert ai.calls[2]["conversation"][-2:] == [
        {"speaker": "note", "text": "Rejected, not saved: Position Data Analyst, Bluebird Foods (Experience)."},
        {"speaker": "user", "text": "I didn't clean the inventory data, a colleague did"},
    ]
    assert interview.proposal.highlights == ["Built a sales dashboard used by 30 store managers"]


def test_a_draft_can_be_rejected_without_saying_why(make_core):
    ai = FakeAI(says("Where do you work now?"), says("Here's that Position.", BLUEBIRD), says("What should change?"))
    core = make_core(ai)
    core.start_interview()
    core.answer_interview("Data Analyst at Bluebird Foods ...")

    interview = core.reject_proposal("")

    assert ai.calls[2]["conversation"][-1]["speaker"] == "note"
    assert interview.proposal is None


def test_answering_while_a_draft_waits_is_refused(make_core):
    core = make_core(FakeAI(says("Where do you work now?"), says("Here's that Position.", BLUEBIRD)))
    core.start_interview()
    core.answer_interview("Data Analyst at Bluebird Foods ...")

    with pytest.raises(CoreError, match="Approve or reject the draft first"):
        core.answer_interview("Also, I like chess")


def test_an_ai_failure_keeps_the_answer_and_a_retry_carries_on(make_core):
    ai = FakeAI(says("Where do you work now?"), offline(), says("And what did you do there?"))
    core = make_core(ai)
    core.start_interview()

    with pytest.raises(CoreError, match="couldn't be reached.*Nothing you said or approved was lost"):
        core.answer_interview("Bluebird Foods")

    waiting = core.load_interview()
    assert waiting.messages[-1].text == "Bluebird Foods" and waiting.awaiting_interviewer
    interview = core.retry_interview()
    assert ai.calls[2]["conversation"][-1] == {"speaker": "user", "text": "Bluebird Foods"}
    assert interview.messages[-1].text == "And what did you do there?" and not interview.awaiting_interviewer


def test_an_ai_failure_after_approval_keeps_the_saved_position(make_core, data_dir):
    ai = FakeAI(says("Where do you work now?"), says("Here's that Position.", BLUEBIRD), offline())
    core = make_core(ai)
    core.start_interview()
    core.answer_interview("Data Analyst at Bluebird Foods ...")

    with pytest.raises(CoreError, match="couldn't be reached"):
        core.approve_proposal()

    assert saved_record(data_dir)["sections"][0]["positions"][0]["organization"] == "Bluebird Foods"
    interview = core.load_interview()
    assert interview.proposal is None and interview.awaiting_interviewer


@pytest.mark.parametrize(
    "reply",
    [
        "Sorry, I can't help with that",
        {"message": ""},
        says("Here's that Position.", {**BLUEBIRD, "start": "January 2022"}),
        says("Here's that Position.", {**BLUEBIRD, "start": "2023", "end": "2022"}),
        says("Here's that Position.", {**BLUEBIRD, "kind": "hobby"}),
    ],
)
def test_an_unusable_reply_changes_nothing(make_core, reply):
    core = make_core(FakeAI(says("Where do you work now?"), reply))
    core.start_interview()
    before = core.load_interview()

    with pytest.raises(CoreError, match="couldn't be understood"):
        core.answer_interview("Bluebird Foods")

    after = core.load_interview()
    assert after.messages == [*before.messages, after.messages[-1]] and after.messages[-1].speaker == "user"
    assert after.proposal is None


def test_a_new_session_resumes_the_interview_where_it_stopped(make_core, data_dir):
    first = make_core(FakeAI(says("Where do you work now?"), says("Here's that Position.", BLUEBIRD)))
    first.start_interview()
    first.answer_interview("Data Analyst at Bluebird Foods ...")

    later = make_core(FakeAI(says("Saved. Anywhere before Bluebird?")))
    resumed = later.start_interview()  # carries on; doesn't ask the AI again or start over
    assert resumed.proposal.organization == "Bluebird Foods" and len(resumed.messages) == 3

    later.approve_proposal()
    assert len(saved_record(data_dir)["sections"][0]["positions"]) == 1


def test_ending_the_interview_keeps_everything_approved(make_core, data_dir):
    core = make_core(
        FakeAI(says("Where do you work now?"), says("Here's that Position.", BLUEBIRD), says("Anywhere before?"))
    )
    core.start_interview()
    core.answer_interview("Data Analyst at Bluebird Foods ...")
    core.approve_proposal()

    core.end_interview()

    assert core.load_interview() is None
    assert saved_record(data_dir)["sections"][0]["positions"][0]["organization"] == "Bluebird Foods"


def test_without_the_ai_the_interview_explains_why_it_is_unavailable(data_dir):
    core = ResumeBuilder(data_dir, TEMPLATE_PATH)

    with pytest.raises(CoreError, match="The AI isn't set up"):
        core.start_interview()


def test_contact_details_summary_and_skills_are_drafted_and_saved_on_approval(make_core, data_dir):
    contact = {
        "kind": "contact",
        "name": "Casey Morgan",
        "email": "casey.morgan@example.com",
        "phone": "",
        "location": "Lakeside",
        "links": [{"label": "Portfolio", "url": "https://casey.example.com"}],
    }
    summary = {"kind": "summary", "summary": "Data analyst who turns messy spreadsheets into dashboards."}
    skills = {"kind": "skills", "skill_groups": [{"name": "Languages", "skills": ["Python", "SQL"]}]}
    ai = FakeAI(
        says("Let's begin.", contact),
        says("Here's your Summary.", summary),
        says("Here are your Skills.", skills),
        says("That covers everything.", finished=True),
    )
    core = make_core(ai)
    core.start_interview()
    core.approve_proposal()
    core.approve_proposal()
    interview = core.approve_proposal()

    record = saved_record(data_dir)
    assert record["contact"] == {k: v for k, v in contact.items() if k != "kind"}
    assert record["summary"] == "Data analyst who turns messy spreadsheets into dashboards."
    assert [(g["name"], [s["name"] for s in g["skills"]]) for g in record["skill_groups"]] == [
        ("Languages", ["Python", "SQL"])
    ]
    assert [e.text for e in interview.messages if e.speaker == "note"] == [
        "Approved and saved to the Career Record: contact details.",
        "Approved and saved to the Career Record: Summary.",
        "Approved and saved to the Career Record: Skills.",
    ]
    assert interview.finished


def test_skills_join_the_skill_groups_already_there_without_repeats(make_core, write_record, data_dir):
    write_record(
        {
            "sections": [{"id": "experience", "name": "Experience"}],
            "skill_groups": [{"id": "group-languages", "name": "Languages", "skills": [{"id": "skill-python", "name": "Python"}]}],
        }
    )
    skills = {
        "kind": "skills",
        "skill_groups": [
            {"name": "languages", "skills": ["python", "SQL"]},
            {"name": "Tools", "skills": ["Excel"]},
        ],
    }
    core = make_core(FakeAI(says("Here are your Skills.", skills), says("What next?")))
    core.start_interview()
    core.approve_proposal()

    groups = saved_record(data_dir)["skill_groups"]
    assert [(g["name"], [s["name"] for s in g["skills"]]) for g in groups] == [
        ("Languages", ["Python", "SQL"]),
        ("Tools", ["Excel"]),
    ]
    ids = [g["id"] for g in groups] + [s["id"] for g in groups for s in g["skills"]]
    assert len(ids) == len(set(ids))


def test_a_position_in_a_new_section_adds_the_section(make_core, data_dir):
    chess = {**BLUEBIRD, "section": "Volunteering", "organization": "Lakeside Chess Club", "title": "Treasurer",
             "start": "2019", "end": "2021", "highlights": []}
    core = make_core(FakeAI(says("Here's that Position.", chess), says("What next?")))
    core.start_interview()
    core.approve_proposal()

    sections = saved_record(data_dir)["sections"]
    assert [s["name"] for s in sections] == ["Experience", "Education", "Projects", "Volunteering"]
    assert sections[-1]["positions"][0]["title"] == "Treasurer"


def test_a_new_position_never_takes_the_id_of_one_a_resume_still_remembers(make_core, write_record, data_dir):
    old = {"id": "pos-bluebird-foods", "organization": "Bluebird Foods", "title": "Intern", "start": "2020",
           "end": "2020", "highlights": [{"id": "hl-bluebird-foods-1", "text": "Stocked shelves"}]}
    write_record({"sections": [{"id": "experience", "name": "Experience", "positions": [old]}]})
    core = make_core(FakeAI(says("Here's that Position.", BLUEBIRD), says("What next?")))
    resume_id = core.create_resume("Bluebird application")
    core.set_position_included(resume_id, "pos-bluebird-foods", True)
    write_record({"sections": [{"id": "experience", "name": "Experience"}]})  # deleted by hand since

    core.start_interview()
    core.approve_proposal()

    position = saved_record(data_dir)["sections"][0]["positions"][0]
    assert position["id"] != "pos-bluebird-foods"
    assert "hl-bluebird-foods-1" not in [h["id"] for h in position["highlights"]]
    assert {f.status for f in core.change_flags(resume_id)} == {"deleted"}


def test_contact_details_left_out_of_a_draft_are_kept(make_core, write_record, data_dir):
    write_record(
        {
            "contact": {"name": "Casey Morgan", "email": "casey.morgan@example.com", "phone": "555-0199",
                        "links": [{"label": "Portfolio", "url": "https://casey.example.com"}]},
            "sections": [{"id": "experience", "name": "Experience"}],
        }
    )
    draft = {"kind": "contact", "name": "Casey Morgan", "email": "", "phone": "", "location": "Lakeside",
             "links": [{"label": "Profile", "url": "https://profiles.example.com/casey"}]}
    core = make_core(FakeAI(says("Here are your contact details.", draft), says("What next?")))
    core.start_interview()
    core.approve_proposal()

    assert saved_record(data_dir)["contact"] == {
        "name": "Casey Morgan",
        "email": "casey.morgan@example.com",
        "phone": "555-0199",
        "location": "Lakeside",
        "links": [
            {"label": "Portfolio", "url": "https://casey.example.com"},
            {"label": "Profile", "url": "https://profiles.example.com/casey"},
        ],
    }


def test_a_second_answer_waits_until_the_interviewer_has_replied(make_core):
    core = make_core(FakeAI(says("Where do you work now?"), offline()))
    core.start_interview()
    with pytest.raises(CoreError, match="couldn't be reached"):
        core.answer_interview("Bluebird Foods")

    with pytest.raises(CoreError, match="hasn't replied"):
        core.answer_interview("Bluebird Foods, as a Data Analyst")

    assert [m.text for m in core.load_interview().messages if m.speaker == "user"] == ["Bluebird Foods"]


# --- Aimed at one Section, or at one new Position --------------------------------------------------------


def test_an_interview_aimed_at_a_section_tells_the_interviewer_its_aim(make_core, write_record, jordan):
    write_record(jordan)
    ai = FakeAI(says("Let's add to your Projects. What have you built lately?"))
    core = make_core(ai)

    interview = core.start_interview(section="projects")

    assert ai.calls[0]["target"] == {"kind": "section", "section": "Projects"}  # named as the Career Record does
    assert interview.target.kind == "section" and interview.target.section == "Projects"
    assert core.load_interview() == interview


@pytest.mark.parametrize(
    "draft",
    [
        {**BLUEBIRD, "section": "Experience"},
        {"kind": "summary", "summary": "Analyst who builds dashboards."},
        {"kind": "contact", "name": "Jordan A. Avery", "email": "", "phone": "", "location": "", "links": []},
        {"kind": "skills", "skill_groups": [{"name": "Languages", "skills": ["Rust"]}]},
    ],
)
def test_an_interview_aimed_at_a_section_never_drafts_anything_else(make_core, write_record, jordan, data_dir, draft):
    write_record(jordan)
    before = saved_record(data_dir)
    core = make_core(FakeAI(says("What have you built lately?"), says("Here's a draft.", draft)))
    core.start_interview(section="Projects")

    with pytest.raises(CoreError, match="only adds Positions to Projects.*Nothing you said or approved was lost"):
        core.answer_interview("A budgeting app")

    interview = core.load_interview()
    assert interview.proposal is None and interview.last_answer == "A budgeting app"
    assert saved_record(data_dir) == before


BUDGET_APP = {
    "kind": "position",
    "section": "projects",
    "organization": "Pocket Ledger",
    "title": "Creator",
    "start": "2023-05",
    "end": "present",
    "highlights": ["Built a budgeting app used by 200 people"],
}


def test_an_interview_aimed_at_a_section_only_adds_positions_and_resumes_are_unaffected(
    make_core, write_record, jordan, data_dir
):
    write_record(jordan)
    second_project = {**BUDGET_APP, "organization": "Trail Map", "highlights": []}
    ai = FakeAI(
        says("What have you built lately?"),
        says("Here's that project.", BUDGET_APP),
        says("Saved. Any other projects?"),
        says("Here's that one.", second_project),
        says("Saved. Anything else for Projects?"),
    )
    core = make_core(ai)
    resume_id = core.create_resume("Northwind support role")
    core.set_position_included(resume_id, "pos-northwind", True)
    resume_before = core.load_resume(resume_id).resume

    core.start_interview(section="Projects")
    core.answer_interview("A budgeting app called Pocket Ledger")
    core.approve_proposal()
    core.answer_interview("Also a hiking map")
    interview = core.approve_proposal()

    record = saved_record(data_dir)
    already = len(jordan["sections"][2]["positions"])
    added = record["sections"][2]["positions"][already:]
    assert [(p["organization"], p["title"]) for p in added] == [("Pocket Ledger", "Creator"), ("Trail Map", "Creator")]
    del record["sections"][2]["positions"][already:]
    assert record == jordan  # everything else exactly as it was
    assert not interview.finished and interview.messages[-1].text == "Saved. Anything else for Projects?"

    assert core.load_resume(resume_id).resume == resume_before
    assert core.change_flags(resume_id) == []
    core.set_position_included(resume_id, added[0]["id"], True)
    assert core.load_resume(resume_id).resume.find_position(added[0]["id"]) is not None


def test_an_interview_for_one_new_position_finishes_once_it_is_saved(make_core, write_record, jordan, data_dir):
    write_record(jordan)
    new_job = {**BLUEBIRD, "section": "Experience", "start": "2025-01"}
    ai = FakeAI(says("Tell me about your new job."), says("Here's your new Position.", new_job))
    core = make_core(ai)

    started = core.start_interview(section="Experience", new_position=True)
    assert ai.calls[0]["target"] == {"kind": "position", "section": "Experience"}
    assert started.target.kind == "position"
    core.answer_interview("I started as a Data Analyst at Bluebird Foods in January")
    interview = core.approve_proposal()  # the interviewer isn't asked again: its one Position is saved

    assert len(ai.calls) == 2
    assert interview.finished and not interview.awaiting_interviewer and interview.proposal is None
    assert (interview.messages[-1].speaker, interview.messages[-1].text) == (
        "note",
        "Approved and saved to the Career Record: Position Data Analyst, Bluebird Foods (Experience).",
    )
    experience = saved_record(data_dir)["sections"][0]["positions"]
    assert [p["organization"] for p in experience] == ["Northwind Logistics", "Bluebird Foods"]
    assert experience[0] == jordan["sections"][0]["positions"][0]
    with pytest.raises(CoreError, match="has saved its new Position"):
        core.answer_interview("I also started a side project")
    assert core.retry_interview() == interview and len(ai.calls) == 2


def test_an_interview_for_one_new_position_needs_a_section(make_core):
    with pytest.raises(CoreError, match="Choose the Section"):
        make_core(FakeAI()).start_interview(new_position=True)


def test_a_differently_aimed_interview_waits_until_the_one_in_progress_ends(make_core, write_record, jordan):
    write_record(jordan)
    core = make_core(FakeAI(says("What have you built lately?"), says("Tell me about your new job.")))
    core.start_interview(section="Projects")

    with pytest.raises(CoreError, match="already in progress.*end it first"):
        core.start_interview(section="Experience", new_position=True)
    assert core.start_interview(section="Projects").target.section == "Projects"  # the same aim carries on

    core.end_interview()
    assert core.start_interview(section="Experience", new_position=True).target.kind == "position"
