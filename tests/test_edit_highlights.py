"""Editing a Position's Highlights in the Career Record: add, edit, delete and move up/down."""

import pytest

from resumebuilder.core import CoreError, InvalidEdit


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def highlights(core, position_id="pos-northwind"):
    record = core.load_career_record().record
    position = next(p for s in record.sections for p in s.positions if p.id == position_id)
    return [(h.id, h.text) for h in position.highlights]


def test_adding_a_highlight_puts_it_last_under_its_position(jordan_core):
    new_id = jordan_core.add_highlight("pos-northwind", "  Trained three new support hires  ")

    assert highlights(jordan_core) == [
        ("hl-triage-bot", "Cut ticket response time by 40% by building a triage bot"),
        ("hl-reports", "Wrote Python scripts to automate weekly reports"),
        (new_id, "Trained three new support hires"),
    ]


def test_a_highlight_with_no_text_is_refused_beside_its_field_and_the_file_is_unchanged(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(InvalidEdit) as refused:
        jordan_core.add_highlight("pos-northwind", "   ")

    assert list(refused.value.problems) == ["text"]
    assert jordan_core.career_record_path.read_bytes() == before


def test_editing_a_highlight_changes_its_text_and_keeps_its_id_and_place(jordan_core):
    jordan_core.edit_highlight("hl-triage-bot", "Cut ticket response time by 45% with a triage bot")

    assert highlights(jordan_core) == [
        ("hl-triage-bot", "Cut ticket response time by 45% with a triage bot"),
        ("hl-reports", "Wrote Python scripts to automate weekly reports"),
    ]


def test_editing_an_included_highlight_shows_the_changed_flag_on_the_resumes_that_include_it(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    jordan_core.create_resume("Bluebird")

    jordan_core.edit_highlight("hl-reports", "Automated weekly reports with Python")

    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status) == ("hl-reports", "Highlight", "changed")
    assert (flag.was, flag.now) == ("Wrote Python scripts to automate weekly reports",
                                    "Automated weekly reports with Python")
    assert jordan_core.change_flags(jordan_core.list_resumes()[1].id) == []


def test_deleting_a_highlight_removes_only_it(jordan_core):
    jordan_core.delete_highlight("hl-triage-bot")

    assert highlights(jordan_core) == [("hl-reports", "Wrote Python scripts to automate weekly reports")]


def test_resumes_that_included_a_deleted_highlight_show_it_deleted_and_keep_their_copy(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    assert [r.resume.name for r in jordan_core.resumes_including("hl-reports")] == ["Acme"]

    jordan_core.delete_highlight("hl-reports")

    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status) == ("hl-reports", "Highlight", "deleted")
    [section] = jordan_core.load_resume(acme).resume.sections
    assert [h.id for h in section.positions[0].highlights] == ["hl-triage-bot", "hl-reports"]


def test_a_new_highlight_never_takes_the_id_of_a_deleted_one_a_resume_remembers(jordan_core):
    first = jordan_core.add_highlight("pos-northwind", "Trained three new support hires")
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    jordan_core.delete_highlight(first)

    second = jordan_core.add_highlight("pos-northwind", "Trained three new support hires")

    assert second != first
    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.status) == (first, "deleted")


def test_changing_a_highlight_that_does_not_exist_is_refused_and_the_file_is_unchanged(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(CoreError, match="no Highlight"):
        jordan_core.edit_highlight("hl-nowhere", "Anything")
    with pytest.raises(CoreError, match="no Highlight"):
        jordan_core.delete_highlight("hl-nowhere")
    with pytest.raises(CoreError, match="no Position"):
        jordan_core.add_highlight("pos-nowhere", "Anything")

    assert jordan_core.career_record_path.read_bytes() == before


# --- Moving up and down ---


def ids(core, position_id="pos-northwind"):
    return [highlight_id for highlight_id, _ in highlights(core, position_id)]


def test_a_highlight_moves_up_and_down_within_its_position(jordan_core):
    third = jordan_core.add_highlight("pos-northwind", "Trained three new support hires")

    jordan_core.move_career_highlight(third, -1)
    assert ids(jordan_core) == ["hl-triage-bot", third, "hl-reports"]

    jordan_core.move_career_highlight("hl-triage-bot", 1)
    assert ids(jordan_core) == [third, "hl-triage-bot", "hl-reports"]


def test_a_highlight_already_at_the_end_stays_there(jordan_core):
    jordan_core.move_career_highlight("hl-triage-bot", -1)
    jordan_core.move_career_highlight("hl-reports", 1)

    assert ids(jordan_core) == ["hl-triage-bot", "hl-reports"]


def test_reordering_highlights_in_the_career_record_leaves_existing_resumes_order_unchanged(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)

    jordan_core.move_career_highlight("hl-reports", -1)

    assert ids(jordan_core) == ["hl-reports", "hl-triage-bot"]
    [section] = jordan_core.load_resume(acme).resume.sections
    assert [h.id for h in section.positions[0].highlights] == ["hl-triage-bot", "hl-reports"]
    assert jordan_core.change_flags(acme) == []


def test_moving_a_highlight_that_does_not_exist_is_refused(jordan_core):
    with pytest.raises(CoreError, match="no Highlight"):
        jordan_core.move_career_highlight("hl-nowhere", 1)
