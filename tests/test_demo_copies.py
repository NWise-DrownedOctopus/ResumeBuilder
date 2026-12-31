"""The demo's private copies of the sample data: who gets which, and when one is deleted."""

import pytest

from resumebuilder.config import TEMPLATE_PATH, ConfigError, demo_mode
from resumebuilder.demo import VisitorCopies


class Clock:
    """A clock the test moves by hand, in seconds."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


HOUR = 60 * 60


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def copies(tmp_path, clock) -> VisitorCopies:
    return VisitorCopies(tmp_path / "copies", TEMPLATE_PATH, clock=clock, most=3)


def folders(copies: VisitorCopies) -> int:
    return len(list(copies.folder.iterdir())) if copies.folder.exists() else 0


def test_a_new_copy_holds_the_sample_career_record_and_one_half_finished_resume(copies):
    core = copies.create().core

    career = core.load_career_record()
    assert career.ok, career.problems
    assert career.record.contact.name == "Jordan Avery"
    highlights = [h for s in career.record.sections for p in s.positions for h in p.highlights]
    assert len(highlights) == 15

    [listed] = core.list_resumes()
    assert listed.ok, listed.problems
    assert "Junior Data Engineer" in listed.resume.job_posting
    included = list(listed.resume.highlights())
    assert 0 < len(included) < len(highlights)
    assert core.change_flags(listed.id) == []  # the Resume's copies match the Career Record
    assert core.generate_docx(listed.id).content


def test_each_copy_is_separate_and_found_by_its_own_id(copies):
    first, second = copies.create(), copies.create()

    first.core.edit_summary("Only in the first copy.")

    assert first.id != second.id
    assert copies.find(first.id).core.load_career_record().record.summary == "Only in the first copy."
    assert second.core.load_career_record().record.summary != "Only in the first copy."


@pytest.mark.parametrize("made_up", ["", ".", "..", "../..", "/", "C:\\", "copy", "0" * 64, "\x00", "é"])
def test_an_id_never_handed_out_finds_nothing(copies, made_up):
    copies.create()

    assert copies.find(made_up) is None


def test_the_name_of_a_copys_folder_is_not_an_id(copies):
    copies.create()

    [folder] = copies.folder.iterdir()

    assert copies.find(folder.name) is None


def test_a_copy_unused_for_two_hours_is_deleted(copies, clock):
    copy = copies.create()

    clock.now += 2 * HOUR

    assert copies.find(copy.id) is None
    assert folders(copies) == 0


def test_using_a_copy_keeps_it(copies, clock):
    copy = copies.create()

    for _ in range(3):
        clock.now += 2 * HOUR - 1
        assert copies.find(copy.id) is copy


def test_expired_copies_go_when_anyone_arrives(copies, clock):
    copies.create()
    clock.now += 2 * HOUR

    copies.create()

    assert folders(copies) == 1


def test_at_the_cap_the_copy_unused_for_longest_makes_way(copies, clock):
    first, second, third = copies.create(), copies.create(), copies.create()
    clock.now += 1
    copies.find(first.id)

    fourth = copies.create()

    assert copies.find(second.id) is None
    assert all(copies.find(copy.id) for copy in (first, third, fourth))
    assert folders(copies) == 3


@pytest.mark.parametrize(("value", "on"), [(None, False), ("", False), ("0", False), ("off", False), ("1", True), ("On", True)])
def test_demo_mode_is_off_unless_the_setting_turns_it_on(value, on):
    assert demo_mode({} if value is None else {"RESUMEBUILDER_DEMO": value}) is on


def test_a_demo_setting_that_is_neither_on_nor_off_is_refused():
    # Guessing "off" would serve the real data folder to whoever was meant to see the demo.
    with pytest.raises(ConfigError, match="RESUMEBUILDER_DEMO"):
        demo_mode({"RESUMEBUILDER_DEMO": "ture"})
