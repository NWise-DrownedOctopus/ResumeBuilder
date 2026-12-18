"""Editing Positions in the Career Record: add, edit, move and delete, keeping Positions newest first."""

import pytest

from resumebuilder.core import CoreError, InvalidEdit, PositionFields


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def positions(core, section_id):
    record = core.load_career_record().record
    section = next(s for s in record.sections if s.id == section_id)
    return section.positions


def test_adding_a_position_saves_it_in_its_section_with_its_details(jordan_core):
    new_id = jordan_core.add_position("projects", PositionFields(
        title="Habit Tracker", organization="", start="2023-01", end="2023-06", tech_stack="Python, Flask",
        link_label="GitHub", link_url="https://github.example.com/javery/habits",
    ))

    added = next(p for p in positions(jordan_core, "projects") if p.id == new_id)
    assert (added.title, added.organization, added.start, added.end, added.tech_stack) == (
        "Habit Tracker", "", "2023-01", "2023-06", "Python, Flask",
    )
    assert (added.link.label, added.link.url) == ("GitHub", "https://github.example.com/javery/habits")
    assert added.highlights == []


def test_positions_sort_newest_first_after_an_add(jordan_core):
    older = jordan_core.add_position("experience", PositionFields(
        title="Help Desk Technician", organization="Contoso", start="2019-01", end="2021-02"))
    newer = jordan_core.add_position("experience", PositionFields(
        title="Support Lead", organization="Bluebird Foods", start="2022-05"))

    # Still running ones first (the later start breaks the tie), then by latest end date.
    assert [p.id for p in positions(jordan_core, "experience")] == [newer, "pos-northwind", older]


def test_editing_a_position_changes_its_details_and_keeps_its_id_and_highlights(jordan_core):
    jordan_core.edit_position("pos-northwind", PositionFields(
        title="Senior Support Engineer", organization="Northwind Logistics", start="2021-03", end="",
        tech_stack="Python, Zendesk", link_label="", link_url="",
    ))

    [edited] = positions(jordan_core, "experience")
    assert (edited.id, edited.title, edited.end, edited.tech_stack) == (
        "pos-northwind", "Senior Support Engineer", None, "Python, Zendesk",
    )
    assert [h.id for h in edited.highlights] == ["hl-triage-bot", "hl-reports"]


def test_editing_an_included_position_shows_the_changed_flag_on_the_resumes_that_include_it(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)

    jordan_core.edit_position("pos-northwind", PositionFields(
        title="Senior Support Engineer", organization="Northwind Logistics", start="2021-03"))

    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status) == ("pos-northwind", "Position", "changed")
    assert "Senior Support Engineer" in flag.now


def test_positions_sort_newest_first_after_an_edit(jordan_core):
    later = jordan_core.add_position("experience", PositionFields(
        title="Support Lead", organization="Bluebird Foods", start="2019-01", end="2020-12"))

    jordan_core.edit_position("pos-northwind", PositionFields(
        title="Support Engineer", organization="Northwind Logistics", start="2017-03", end="2018-12"))

    assert [p.id for p in positions(jordan_core, "experience")] == [later, "pos-northwind"]


def test_moving_a_position_files_it_newest_first_in_the_other_section(jordan_core):
    jordan_core.move_position("pos-shelf", "experience")

    assert positions(jordan_core, "projects") == []
    # Shelf Planner ended in 2024; Northwind is still running, so it stays first.
    assert [p.id for p in positions(jordan_core, "experience")] == ["pos-northwind", "pos-shelf"]
    assert [h.id for h in positions(jordan_core, "experience")[1].highlights] == ["hl-shelf"]


def test_moving_an_included_position_raises_no_flag(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-shelf", True)

    jordan_core.move_position("pos-shelf", "experience")

    # The Resume keeps the Position where it was filed when included; its details haven't changed.
    assert jordan_core.change_flags(acme) == []


def test_editing_with_a_section_moves_the_position_in_the_same_save(jordan_core):
    jordan_core.edit_position("pos-shelf", PositionFields(title="Shelf Planner", start="2024-02", end="2024-05"),
                              section_id="experience")

    assert [p.id for p in positions(jordan_core, "experience")] == ["pos-northwind", "pos-shelf"]
    assert positions(jordan_core, "experience")[1].tech_stack == ""


def test_moving_to_a_section_that_does_not_exist_is_refused_and_the_file_is_unchanged(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(CoreError, match="no Section"):
        jordan_core.move_position("pos-shelf", "volunteering")

    assert jordan_core.career_record_path.read_bytes() == before


# --- Which Resumes include an item (for every kind of item, as the delete confirmations use it) ---


@pytest.fixture
def three_resumes(jordan_core):
    """Acme includes Northwind with its Highlights; Contoso includes only Python; Bluebird includes nothing."""
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    contoso = jordan_core.create_resume("Contoso")
    jordan_core.set_skill_included(contoso, "sk-python", True)
    jordan_core.create_resume("Bluebird")
    return jordan_core


def names(results):
    return [r.resume.name for r in results]


def test_the_resumes_including_a_position_are_named(three_resumes):
    assert names(three_resumes.resumes_including("pos-northwind")) == ["Acme"]
    assert names(three_resumes.resumes_including("pos-shelf")) == []


def test_the_resumes_including_a_highlight_or_skill_are_named(three_resumes):
    assert names(three_resumes.resumes_including("hl-triage-bot")) == ["Acme"]
    assert names(three_resumes.resumes_including("sk-python")) == ["Contoso"]


def test_a_section_or_skill_group_counts_as_included_when_anything_in_it_is(three_resumes):
    assert names(three_resumes.resumes_including("experience")) == ["Acme"]
    assert names(three_resumes.resumes_including("sg-languages")) == ["Contoso"]


def test_a_highlight_left_out_of_a_resume_does_not_count(three_resumes):
    acme = three_resumes.list_resumes()[0].id
    three_resumes.set_highlight_included(acme, "hl-reports", False)

    assert names(three_resumes.resumes_including("hl-reports")) == []
    assert names(three_resumes.resumes_including("pos-northwind")) == ["Acme"]


def test_asking_about_an_item_the_career_record_does_not_have_is_refused(three_resumes):
    with pytest.raises(CoreError, match="no item"):
        three_resumes.resumes_including("pos-nowhere")


# --- Deleting ---


def test_deleting_a_position_removes_it_and_its_highlights(jordan_core):
    jordan_core.delete_position("pos-northwind")

    assert positions(jordan_core, "experience") == []
    assert names(jordan_core.resumes_including("experience")) == []


def test_resumes_that_included_a_deleted_position_show_it_deleted_and_keep_their_copy(three_resumes):
    acme = three_resumes.list_resumes()[0].id

    three_resumes.delete_position("pos-northwind")

    [flag] = three_resumes.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status) == ("pos-northwind", "Position", "deleted")
    [section] = three_resumes.load_resume(acme).resume.sections
    assert [p.title for p in section.positions] == ["Support Engineer"]


def test_deleting_a_position_that_does_not_exist_is_refused(jordan_core):
    with pytest.raises(CoreError, match="no Position"):
        jordan_core.delete_position("pos-nowhere")


# --- IDs ---


def test_a_new_position_never_reuses_an_id_in_use(jordan_core):
    first = jordan_core.add_position("experience", PositionFields("Courier", "Northwind", start="2015"))
    second = jordan_core.add_position("experience", PositionFields("Driver", "Northwind", start="2014"))

    assert len({first, second, "pos-northwind"}) == 3


def test_a_new_position_never_takes_the_id_of_a_deleted_one_a_resume_remembers(three_resumes):
    acme = three_resumes.list_resumes()[0].id
    three_resumes.delete_position("pos-northwind")

    new_id = three_resumes.add_position("experience", PositionFields(
        title="Support Engineer", organization="Northwind", start="2021-03"))

    assert new_id != "pos-northwind"
    assert [f.status for f in three_resumes.change_flags(acme)] == ["deleted"]


# --- Problems: nothing is saved, and each problem is named beside its field ---


@pytest.mark.parametrize("change, problems", [
    ({"title": "  "}, {"title": "Title must not be empty"}),
    ({"start": "March 2021"}, {"start": "Start date must be a year like 2021 or a month like 2021-06"}),
    ({"start": ""}, {"start": "Start date must be a year like 2021 or a month like 2021-06"}),
    ({"end": "2020-01"}, {"end": "End date 2020-01 is before start date 2021-03"}),
    ({"end": "2022"}, {"end": "Start date 2021-03 and end date 2022 must both have a month, or both be a year only"}),
    ({"link_label": "GitHub"}, {"link.url": "URL must not be empty"}),
])
def test_an_invalid_position_is_refused_beside_its_field_and_the_file_is_unchanged(jordan_core, change, problems):
    before = jordan_core.career_record_path.read_bytes()
    details = {"title": "Support Engineer", "organization": "Northwind Logistics", "start": "2021-03", **change}

    with pytest.raises(InvalidEdit) as edited:
        jordan_core.edit_position("pos-northwind", PositionFields(**details))
    with pytest.raises(InvalidEdit) as added:
        jordan_core.add_position("experience", PositionFields(**details))

    assert edited.value.problems == problems and added.value.problems == problems
    assert jordan_core.career_record_path.read_bytes() == before
