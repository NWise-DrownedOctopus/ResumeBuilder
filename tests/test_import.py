"""Import from pasted text: the AI extracts a draft Career Record, which the user accepts or discards."""

import json

import pytest

from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import CoreError, InvalidDraft, ResumeBuilder
from import_fake_ai import FakeAI

PASTED = """Casey Morgan
casey.morgan@example.com · 555-0199 · Lakeside
Data analyst who turns messy spreadsheets into dashboards.

EXPERIENCE
Data Analyst, Bluebird Foods, Jan 2022 – present
- Built a sales dashboard used by 30 store managers
- Cleaned five years of inventory data

EDUCATION
B.Sc. Statistics, Lakeside University, 2017 – 2021

VOLUNTEERING
Treasurer, Lakeside Chess Club, 2019 – 2021

SKILLS
Languages: Python, SQL
Tools: Excel
"""

EXTRACTION = {
    "contact": {
        "name": "Casey Morgan",
        "email": "casey.morgan@example.com",
        "phone": "555-0199",
        "location": "Lakeside",
        "links": [],
    },
    "summary": "Data analyst who turns messy spreadsheets into dashboards.",
    "sections": [
        {
            "name": "Experience",
            "positions": [
                {
                    "organization": "Bluebird Foods",
                    "title": "Data Analyst",
                    "start": "2022-01",
                    "end": "present",
                    "highlights": [
                        "Built a sales dashboard used by 30 store managers",
                        "Cleaned five years of inventory data",
                    ],
                }
            ],
        },
        {
            "name": "Education",
            "positions": [
                {
                    "organization": "Lakeside University",
                    "title": "B.Sc. Statistics",
                    "start": "2017",
                    "end": "2021",
                    "highlights": [],
                }
            ],
        },
        {
            "name": "Volunteering",
            "positions": [
                {
                    "organization": "Lakeside Chess Club",
                    "title": "Treasurer",
                    "start": "2019",
                    "end": "2021",
                    "highlights": [],
                }
            ],
        },
    ],
    "skill_groups": [
        {"name": "Languages", "skills": ["Python", "SQL"]},
        {"name": "Tools", "skills": ["Excel"]},
    ],
}


@pytest.fixture
def make_core(data_dir):
    def make(ai) -> ResumeBuilder:
        return ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)

    return make


def saved_record(data_dir) -> dict:
    return json.loads((data_dir / "career-record.json").read_text(encoding="utf-8"))


def test_pasted_text_becomes_a_draft_without_touching_the_career_record(make_core, data_dir):
    ai = FakeAI(EXTRACTION)
    core = make_core(ai)
    core.load_career_record()  # first run: an empty Career Record
    before = saved_record(data_dir)

    draft = core.import_text(f"  {PASTED}  ")

    assert ai.calls == [PASTED.strip()]
    assert draft.contact.name == "Casey Morgan"
    assert draft.summary == "Data analyst who turns messy spreadsheets into dashboards."
    assert [s.name for s in draft.sections] == ["Experience", "Education", "Projects", "Volunteering"]
    bluebird = draft.sections[0].positions[0]
    assert (bluebird.title, bluebird.organization, bluebird.start, bluebird.end) == (
        "Data Analyst",
        "Bluebird Foods",
        "2022-01",
        None,
    )
    assert [h.text for h in bluebird.highlights] == [
        "Built a sales dashboard used by 30 store managers",
        "Cleaned five years of inventory data",
    ]
    assert [(g.name, [s.name for s in g.skills]) for g in draft.skill_groups] == [
        ("Languages", ["Python", "SQL"]),
        ("Tools", ["Excel"]),
    ]
    assert core.load_import_draft() == draft
    assert saved_record(data_dir) == before


@pytest.fixture
def drafted(make_core):
    """A first-run Career Record with Import's draft waiting."""
    core = make_core(FakeAI(EXTRACTION))
    core.import_text(PASTED)
    return core


def test_accepting_the_draft_makes_it_the_career_record(drafted, data_dir):
    draft = drafted.load_import_draft()

    drafted.accept_import()

    result = drafted.load_career_record()
    assert result.ok and result.record == draft
    assert result.record.sections[0].positions[0].highlights[1].text == "Cleaned five years of inventory data"
    assert drafted.load_import_draft() is None
    assert not (data_dir / "import-draft.json").exists()


def test_discarding_the_draft_leaves_the_career_record_empty(drafted, data_dir):
    before = saved_record(data_dir)

    drafted.discard_import()

    assert drafted.load_import_draft() is None
    assert saved_record(data_dir) == before
    assert drafted.load_career_record().record.is_empty()


def test_accepting_with_no_draft_is_refused(make_core):
    with pytest.raises(CoreError, match="no Import draft"):
        make_core(None).accept_import()


def no_draft_and_nothing_changed(core, data_dir, before) -> bool:
    return core.load_import_draft() is None and saved_record(data_dir) == before


@pytest.fixture
def first_run(make_core, data_dir):
    """The empty Career Record as first run writes it, and its file contents."""
    make_core(None).load_career_record()
    return saved_record(data_dir)


def test_an_invalid_extraction_is_reported_and_not_kept(make_core, data_dir, first_run):
    reply = json.loads(json.dumps(EXTRACTION))
    reply["sections"][0]["positions"][0]["start"] = ""  # the text gave no start date
    reply["sections"][1]["positions"][0]["title"] = " "
    core = make_core(FakeAI(reply))

    with pytest.raises(InvalidDraft) as raised:
        core.import_text(PASTED)

    assert "Nothing was changed" in str(raised.value)
    assert raised.value.problems == [
        'Section "Experience" › Position "Data Analyst at Bluebird Foods": start date must be a year like 2021 '
        "or a month like 2021-06",
        'Section "Education" › Position "Lakeside University": title must not be empty',
    ]
    assert no_draft_and_nothing_changed(core, data_dir, first_run)


@pytest.mark.parametrize(
    "reply",
    [
        "Sorry, I can't help with that.",
        {"sections": "Experience"},
        {"sections": [{"name": "Experience", "positions": [{"title": 42}]}]},
        {"skill_groups": [{"name": "Tools", "skills": [{"name": "Excel"}]}]},
    ],
)
def test_a_reply_that_cant_be_understood_changes_nothing(make_core, data_dir, first_run, reply):
    core = make_core(FakeAI(reply))

    with pytest.raises(CoreError, match="couldn't be understood.*Nothing was changed"):
        core.import_text(PASTED)

    assert no_draft_and_nothing_changed(core, data_dir, first_run)


def test_when_the_ai_fails_the_reason_is_given_and_nothing_changes(make_core, data_dir, first_run):
    core = make_core(FakeAI(error="Claude couldn't be reached; check your internet connection."))

    with pytest.raises(CoreError) as raised:
        core.import_text(PASTED)

    assert str(raised.value) == (
        "Import didn't run: Claude couldn't be reached; check your internet connection. Nothing was changed."
    )
    assert no_draft_and_nothing_changed(core, data_dir, first_run)


def test_a_failed_import_keeps_the_earlier_draft(drafted, make_core):
    draft = drafted.load_import_draft()

    with pytest.raises(CoreError):
        make_core(FakeAI(error="Claude took too long to answer; try again.")).import_text(PASTED)

    assert drafted.load_import_draft() == draft


def test_without_an_ai_import_is_unavailable(make_core, first_run, data_dir):
    core = make_core(None)

    with pytest.raises(CoreError, match="AI isn't set up"):
        core.import_text(PASTED)
    assert no_draft_and_nothing_changed(core, data_dir, first_run)


def test_empty_text_is_refused_without_asking_the_ai(make_core):
    ai = FakeAI(EXTRACTION)

    with pytest.raises(CoreError, match="Paste the text"):
        make_core(ai).import_text("  \n ")
    assert ai.calls == []


def test_import_is_refused_when_the_career_record_has_content(make_core, write_record, jordan, data_dir):
    write_record(jordan)
    ai = FakeAI(EXTRACTION)
    core = make_core(ai)

    with pytest.raises(CoreError, match="only fills an empty Career Record"):
        core.import_text(PASTED)

    assert ai.calls == []
    assert core.load_import_draft() is None
    assert saved_record(data_dir) == jordan


def test_accepting_is_refused_if_the_career_record_gained_content_meanwhile(drafted, write_record, jordan, data_dir):
    write_record(jordan)  # hand-edited while the draft waited

    with pytest.raises(CoreError, match="only fills an empty Career Record"):
        drafted.accept_import()

    assert saved_record(data_dir) == jordan
    assert drafted.load_import_draft() is not None


def test_import_is_refused_while_the_career_record_has_problems(make_core, write_record):
    write_record("{ not json")
    ai = FakeAI(EXTRACTION)

    with pytest.raises(CoreError, match="has problems"):
        make_core(ai).import_text(PASTED)
    assert ai.calls == []


def test_every_imported_item_gets_its_own_id(make_core, write_record):
    write_record({"sections": [{"id": "volunteer-work", "name": "Volunteering"}]})
    same_org = {"organization": "Bluebird Foods", "start": "2020", "end": "2021", "highlights": ["Did the thing", "Did the thing"]}
    reply = {
        "sections": [
            {"name": "volunteering", "positions": [{**same_org, "title": "Helper"}]},
            {"name": "Experience", "positions": [{**same_org, "title": "Analyst"}, {**same_org, "title": "Intern"}]},
        ],
        "skill_groups": [{"name": "Tools", "skills": ["C++", "C#"]}],
    }

    draft = make_core(FakeAI(reply)).import_text(PASTED)

    # The Career Record's own Section takes the matching Positions, whatever the extraction's capitals.
    assert [(s.id, s.name, len(s.positions)) for s in draft.sections] == [
        ("volunteer-work", "Volunteering", 1),
        ("experience", "Experience", 2),
    ]
    ids = [
        item.id
        for s in draft.sections
        for item in [s, *s.positions, *(h for p in s.positions for h in p.highlights)]
    ] + [item.id for g in draft.skill_groups for item in [g, *g.skills]]
    assert len(ids) == len(set(ids)) == 14


def test_a_missing_end_date_is_reported_not_taken_as_present(make_core, data_dir, first_run):
    reply = json.loads(json.dumps(EXTRACTION))
    reply["sections"][1]["positions"][0]["end"] = ""  # the text gave no end date: not the same as ongoing
    core = make_core(FakeAI(reply))

    with pytest.raises(InvalidDraft) as raised:
        core.import_text(PASTED)

    assert raised.value.problems == [
        'Section "Education" › Position "B.Sc. Statistics at Lakeside University": end date must be a year like '
        "2021 or a month like 2021-06"
    ]
    assert no_draft_and_nothing_changed(core, data_dir, first_run)


def test_a_draft_with_mixed_date_precision_is_reported(make_core, data_dir, first_run):
    reply = json.loads(json.dumps(EXTRACTION))
    reply["sections"][1]["positions"][0]["start"] = "2017"
    reply["sections"][1]["positions"][0]["end"] = "2021-06"
    core = make_core(FakeAI(reply))

    with pytest.raises(InvalidDraft) as raised:
        core.import_text(PASTED)

    assert raised.value.problems == [
        'Section "Education" › Position "B.Sc. Statistics at Lakeside University": start date 2017 and end date '
        "2021-06 must both have a month, or both be a year only"
    ]
    assert no_draft_and_nothing_changed(core, data_dir, first_run)
