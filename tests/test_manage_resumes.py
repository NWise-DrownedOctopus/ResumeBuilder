"""Listing, duplicating and deleting Resumes, through the application core."""

import pytest

from resumebuilder.core import CoreError


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def test_duplicate_is_an_independent_copy_with_its_own_file(jordan_core, data_dir):
    original = jordan_core.create_resume("Acme", "Acme wants Python.")
    jordan_core.set_position_included(original, "pos-northwind", True)
    jordan_core.move_highlight(original, "hl-reports", -1)
    jordan_core.set_word_target(original, 380)

    copy = jordan_core.duplicate_resume(original)

    assert copy != original and (data_dir / "resumes" / f"{copy}.json").exists()
    duplicate = jordan_core.load_resume(copy).resume
    assert duplicate.name == "Acme (copy)"
    assert duplicate.job_posting == "Acme wants Python."
    assert duplicate.word_target == 380
    assert [h.id for h in duplicate.find_position("pos-northwind").highlights] == ["hl-reports", "hl-triage-bot"]

    jordan_core.set_highlight_included(copy, "hl-reports", False)
    jordan_core.set_summary(copy, "A different angle.")

    kept = jordan_core.load_resume(original).resume
    assert [h.id for h in kept.find_position("pos-northwind").highlights] == ["hl-reports", "hl-triage-bot"]
    assert kept.summary == "Support engineer who automates the boring parts."


def test_a_resume_with_problems_cannot_be_duplicated(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    (data_dir / "resumes" / f"{resume_id}.json").write_text("{ broken", encoding="utf-8")

    with pytest.raises(CoreError, match="problems"):
        jordan_core.duplicate_resume(resume_id)


def test_deleting_removes_only_that_resume(jordan_core, data_dir):
    doomed = jordan_core.create_resume("Acme")
    kept = jordan_core.create_resume("Contoso")

    jordan_core.delete_resume(doomed)

    assert not (data_dir / "resumes" / f"{doomed}.json").exists()
    assert [r.id for r in jordan_core.list_resumes()] == [kept]
    assert (data_dir / "career-record.json").exists()


def test_a_resume_with_problems_can_still_be_deleted(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    (data_dir / "resumes" / f"{resume_id}.json").write_text("{ broken", encoding="utf-8")

    jordan_core.delete_resume(resume_id)

    assert jordan_core.list_resumes() == []


@pytest.mark.parametrize("resume_id", ["no-such-resume", "../career-record"])
def test_deleting_an_unknown_resume_is_refused(jordan_core, data_dir, resume_id):
    with pytest.raises(CoreError, match="no Resume"):
        jordan_core.delete_resume(resume_id)

    assert (data_dir / "career-record.json").exists()


def test_every_resume_is_listed_and_ones_with_problems_carry_them(jordan_core, data_dir):
    jordan_core.create_resume("Contoso", "Contoso wants SQL.")
    jordan_core.create_resume("Acme")
    (data_dir / "resumes" / "zz-hand-made.json").write_text('{"name": "Hand made", "colour": "blue"}', encoding="utf-8")

    listed = jordan_core.list_resumes()

    assert [(r.id, r.ok) for r in listed] == [("acme", True), ("contoso", True), ("zz-hand-made", False)]
    assert listed[1].resume.job_posting == "Contoso wants SQL."
    assert any('unknown field "colour"' in p for p in listed[2].problems)


def test_a_resume_file_with_an_unusable_name_is_listed_with_the_problem(jordan_core, data_dir):
    jordan_core.create_resume("Acme")
    data_dir.joinpath("resumes", "My Resume.json").write_text('{"name": "Mine"}', encoding="utf-8")

    listed = jordan_core.list_resumes()

    assert [r.ok for r in listed] == [True, False]
    assert "My Resume.json" in listed[1].problems[0]
    assert "lowercase letters, digits and hyphens" in listed[1].problems[0]


def test_a_resume_file_with_an_unusable_name_can_still_be_deleted(jordan_core, data_dir):
    path = data_dir.joinpath("resumes", "My Resume.json")
    data_dir.joinpath("resumes").mkdir(parents=True)
    path.write_text('{"name": "Mine"}', encoding="utf-8")

    jordan_core.delete_resume("My Resume")

    assert not path.exists()


def test_folders_and_unreadable_entries_do_not_break_the_list(jordan_core, data_dir):
    jordan_core.create_resume("Acme")
    data_dir.joinpath("resumes", "odd.json").mkdir()

    assert [r.id for r in jordan_core.list_resumes()] == ["acme"]


def test_listed_resumes_say_whether_they_can_be_opened(jordan_core, data_dir):
    jordan_core.create_resume("Acme")
    data_dir.joinpath("resumes", "broken.json").write_text("{ broken", encoding="utf-8")
    data_dir.joinpath("resumes", "My Resume.json").write_text('{"name": "Mine"}', encoding="utf-8")

    listed = {r.id: r.can_open for r in jordan_core.list_resumes()}

    assert listed == {"acme": True, "broken": True, "My Resume": False}
