"""Editing Sections, Skill Groups and Skills in the Career Record: add, rename, delete and move up or down."""

import pytest

from resumebuilder.core import CoreError, InvalidEdit, PositionFields


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def record(core):
    return core.load_career_record().record


def section_names(core):
    return [s.name for s in record(core).sections]


def test_adding_a_section_puts_it_last_with_no_positions(jordan_core):
    new_id = jordan_core.add_section("Volunteering")

    [*_, added] = record(jordan_core).sections
    assert (added.id, added.name, added.positions) == (new_id, "Volunteering", [])
    assert section_names(jordan_core) == ["Experience", "Education", "Projects", "Volunteering"]


def test_a_section_needs_a_name_and_nothing_is_saved_without_one(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(InvalidEdit) as refused:
        jordan_core.add_section("   ")

    assert set(refused.value.problems) == {"name"}
    assert jordan_core.career_record_path.read_bytes() == before


def test_two_sections_cannot_share_a_name_since_the_career_interview_finds_sections_by_name(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(InvalidEdit) as refused:
        jordan_core.add_section("projects")

    assert refused.value.problems == {"name": 'There is already a Section called "Projects".'}
    assert jordan_core.career_record_path.read_bytes() == before


def test_renaming_a_section_keeps_its_id_and_positions(jordan_core):
    jordan_core.rename_section("experience", "Work Experience")

    [renamed, *_] = record(jordan_core).sections
    assert (renamed.id, renamed.name, [p.id for p in renamed.positions]) == (
        "experience", "Work Experience", ["pos-northwind"],
    )


def test_renaming_an_included_section_shows_the_changed_flag_on_its_resumes(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)

    jordan_core.rename_section("experience", "Work Experience")

    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status, flag.was, flag.now) == (
        "experience", "Section", "changed", "Experience", "Work Experience",
    )


def test_a_section_may_be_renamed_to_a_different_case_of_its_own_name_but_not_to_another_s(jordan_core):
    jordan_core.rename_section("experience", "EXPERIENCE")

    with pytest.raises(InvalidEdit, match="Nothing was saved"):
        jordan_core.rename_section("experience", "Education")
    with pytest.raises(InvalidEdit):
        jordan_core.rename_section("experience", "")
    assert section_names(jordan_core)[0] == "EXPERIENCE"


def test_renaming_a_section_the_career_record_lacks_is_refused(jordan_core):
    with pytest.raises(CoreError, match='no Section with ID "volunteering"'):
        jordan_core.rename_section("volunteering", "Volunteering")


def test_deleting_a_section_deletes_its_positions_and_their_highlights(jordan_core):
    jordan_core.delete_section("experience")

    assert section_names(jordan_core) == ["Education", "Projects"]
    every_id = {p.id for s in record(jordan_core).sections for p in s.positions}
    assert "pos-northwind" not in every_id


def test_deleting_an_included_section_flags_it_once_and_its_resumes_keep_their_copy(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)

    jordan_core.delete_section("experience")

    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status) == ("experience", "Section", "deleted")
    kept = jordan_core.load_resume(acme).resume
    assert [p.id for s in kept.sections for p in s.positions] == ["pos-northwind"]


def test_a_section_added_after_one_was_deleted_never_reuses_an_id_a_resume_remembers(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    jordan_core.delete_section("experience")

    new_id = jordan_core.add_section("Experience")

    assert new_id != "experience"
    assert [f.status for f in jordan_core.change_flags(acme)] == ["deleted"]


def test_moving_a_section_up_or_down_reorders_the_career_record_and_stops_at_the_ends(jordan_core):
    jordan_core.move_career_section("projects", -1)
    assert section_names(jordan_core) == ["Experience", "Projects", "Education"]

    jordan_core.move_career_section("experience", -1)
    jordan_core.move_career_section("education", 1)
    assert section_names(jordan_core) == ["Experience", "Projects", "Education"]


def test_moving_a_section_in_the_career_record_never_reorders_an_existing_resume(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    jordan_core.set_position_included(acme, "pos-degree", True)

    jordan_core.move_career_section("education", -1)

    assert [s.id for s in jordan_core.load_resume(acme).resume.sections] == ["experience", "education"]
    assert jordan_core.change_flags(acme) == []


def group_names(core):
    return [g.name for g in record(core).skill_groups]


def test_adding_a_skill_group_puts_it_last_with_no_skills(jordan_core):
    new_id = jordan_core.add_skill_group("Tools")

    [*_, added] = record(jordan_core).skill_groups
    assert (added.id, added.name, added.skills) == (new_id, "Tools", [])
    assert group_names(jordan_core) == ["Languages", "Tools"]


def test_a_skill_group_needs_a_name(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(InvalidEdit) as refused:
        jordan_core.add_skill_group("")
    with pytest.raises(InvalidEdit):
        jordan_core.rename_skill_group("sg-languages", " ")

    assert set(refused.value.problems) == {"name"}
    assert jordan_core.career_record_path.read_bytes() == before


def test_renaming_an_included_skill_group_keeps_its_skills_and_shows_the_changed_flag(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-python", True)

    jordan_core.rename_skill_group("sg-languages", "Programming Languages")

    [group] = record(jordan_core).skill_groups
    assert (group.id, group.name, [s.id for s in group.skills]) == (
        "sg-languages", "Programming Languages", ["sk-python", "sk-sql"],
    )
    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status, flag.now) == (
        "sg-languages", "Skill Group", "changed", "Programming Languages",
    )


def test_deleting_an_included_skill_group_deletes_its_skills_and_flags_the_group_once(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-python", True)
    jordan_core.set_skill_included(acme, "sk-sql", True)

    jordan_core.delete_skill_group("sg-languages")

    assert record(jordan_core).skill_groups == []
    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status) == ("sg-languages", "Skill Group", "deleted")


def test_moving_a_skill_group_reorders_the_career_record_but_never_an_existing_resume(jordan_core):
    tools = jordan_core.add_skill_group("Tools")
    git = jordan_core.add_skill(tools, "Git")
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-python", True)
    jordan_core.set_skill_included(acme, git, True)

    jordan_core.move_skill_group(tools, -1)

    assert group_names(jordan_core) == ["Tools", "Languages"]
    assert [g.id for g in jordan_core.load_resume(acme).resume.skill_groups] == ["sg-languages", tools]
    assert jordan_core.change_flags(acme) == []


def test_editing_a_skill_group_the_career_record_lacks_is_refused(jordan_core):
    with pytest.raises(CoreError, match='no Skill Group with ID "sg-tools"'):
        jordan_core.delete_skill_group("sg-tools")


def skill_names(core, group_id="sg-languages"):
    group = next(g for g in record(core).skill_groups if g.id == group_id)
    return [s.name for s in group.skills]


def test_adding_a_skill_puts_it_last_in_its_group_with_a_new_id(jordan_core):
    new_id = jordan_core.add_skill("sg-languages", "Go")

    assert skill_names(jordan_core) == ["Python", "SQL", "Go"]
    assert new_id not in {"sk-python", "sk-sql", "sg-languages"}


def test_a_skill_needs_a_name_and_a_group_the_career_record_has(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(InvalidEdit) as refused:
        jordan_core.add_skill("sg-languages", "  ")
    with pytest.raises(CoreError, match='no Skill Group with ID "sg-tools"'):
        jordan_core.add_skill("sg-tools", "Git")

    assert set(refused.value.problems) == {"name"}
    assert jordan_core.career_record_path.read_bytes() == before


def test_renaming_an_included_skill_shows_the_changed_flag(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-sql", True)

    jordan_core.rename_skill("sk-sql", "PostgreSQL")

    assert skill_names(jordan_core) == ["Python", "PostgreSQL"]
    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.kind, flag.status, flag.was, flag.now) == (
        "sk-sql", "Skill", "changed", "SQL", "PostgreSQL",
    )


def test_deleting_an_included_skill_shows_the_deleted_flag_and_the_resume_keeps_its_copy(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-sql", True)

    jordan_core.delete_skill("sk-sql")

    assert skill_names(jordan_core) == ["Python"]
    [flag] = jordan_core.change_flags(acme)
    assert (flag.item_id, flag.status) == ("sk-sql", "deleted")
    [group] = jordan_core.load_resume(acme).resume.skill_groups
    assert [s.id for s in group.skills] == ["sk-sql"]


def test_moving_a_skill_reorders_its_group_and_stops_at_the_ends(jordan_core):
    jordan_core.move_skill("sk-sql", -1)
    assert skill_names(jordan_core) == ["SQL", "Python"]

    jordan_core.move_skill("sk-sql", -1)
    assert skill_names(jordan_core) == ["SQL", "Python"]


def test_moving_a_skill_in_the_career_record_never_reorders_an_existing_resume(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-python", True)
    jordan_core.set_skill_included(acme, "sk-sql", True)

    jordan_core.move_skill("sk-sql", -1)

    [group] = jordan_core.load_resume(acme).resume.skill_groups
    assert [s.id for s in group.skills] == ["sk-python", "sk-sql"]
    assert jordan_core.change_flags(acme) == []


def test_editing_a_skill_the_career_record_lacks_is_refused(jordan_core):
    with pytest.raises(CoreError, match='no Skill with ID "sk-go"'):
        jordan_core.rename_skill("sk-go", "Go")


def test_the_resumes_including_a_section_or_skill_group_count_what_is_inside_it(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_skill_included(acme, "sk-sql", True)
    jordan_core.set_position_included(acme, "pos-shelf", True)
    jordan_core.create_resume("Bluebird")

    assert [r.id for r in jordan_core.resumes_including("sg-languages")] == [acme]
    assert [r.id for r in jordan_core.resumes_including("projects")] == [acme]
    assert jordan_core.resumes_including("education") == []


def test_editing_is_refused_while_the_career_record_has_problems(core, write_record, jordan):
    jordan["sections"][0]["name"] = ""
    path = write_record(jordan)
    before = path.read_bytes()

    with pytest.raises(CoreError, match="Fix them first"):
        core.add_skill_group("Tools")

    assert path.read_bytes() == before


def test_a_deletion_says_what_goes_and_what_goes_with_it(jordan_core):
    acme = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(acme, "pos-northwind", True)
    jordan_core.add_section("Volunteering")

    cases = {
        "experience": ('the Section "Experience"', "Its 1 Position and its 2 Highlights will be deleted with it."),
        "volunteering": ('the Section "Volunteering"', ""),
        "pos-northwind": ('the Position "Support Engineer, Northwind Logistics"',
                          "Its 2 Highlights will be deleted with it."),
        "pos-degree": ('the Position "A.S. Computer Science, Riverside Community College"', ""),
        "hl-reports": ('the Highlight "Wrote Python scripts to automate weekly reports"', ""),
        "sg-languages": ('the Skill Group "Languages"', "Its 2 Skills will be deleted with it."),
        "sk-sql": ('the Skill "SQL"', ""),
    }
    for item_id, (what, goes_with_it) in cases.items():
        deletion = jordan_core.deletion(item_id)
        assert (deletion.what, deletion.goes_with_it) == (what, goes_with_it), item_id

    assert [r.resume.name for r in jordan_core.deletion("experience").resumes] == ["Acme"]
    assert jordan_core.deletion("sg-languages").resumes == []
    with pytest.raises(CoreError, match="no item"):
        jordan_core.deletion("sk-nowhere")


def test_a_section_with_positions_but_no_highlights_says_only_the_positions_go(jordan_core):
    section_id = jordan_core.add_section("Volunteering")
    for title, start in [("Treasurer", "2023"), ("Coach", "2024")]:
        jordan_core.add_position(section_id, PositionFields(title=title, start=start))

    assert jordan_core.deletion(section_id).goes_with_it == "Its 2 Positions will be deleted with it."
