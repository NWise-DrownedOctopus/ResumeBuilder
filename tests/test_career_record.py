"""Loading, first-run creation and validation of the Career Record, through the application core."""

import json

import pytest


def test_first_run_creates_data_folder_and_empty_career_record(core, data_dir):
    result = core.load_career_record()

    assert result.ok
    assert result.record.is_empty()
    assert [s.name for s in result.record.sections] == ["Experience", "Education", "Projects"]
    saved = json.loads((data_dir / "career-record.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in saved["sections"]] == ["experience", "education", "projects"]


def test_existing_folder_without_a_career_record_gets_one(core, data_dir):
    data_dir.mkdir(parents=True)

    assert core.load_career_record().ok
    assert (data_dir / "career-record.json").exists()


def test_created_career_record_loads_again_unchanged(core, data_dir):
    core.load_career_record()
    before = (data_dir / "career-record.json").read_text(encoding="utf-8")

    assert core.load_career_record().ok
    assert (data_dir / "career-record.json").read_text(encoding="utf-8") == before


def test_valid_career_record_loads_everything(core, write_record, jordan):
    write_record(jordan)

    record = core.load_career_record().record

    assert record.contact.name == "Jordan Avery"
    experience = record.sections[0]
    assert experience.positions[0].title == "Support Engineer"
    assert experience.positions[0].end is None
    assert [h.text for h in experience.positions[0].highlights] == [
        "Cut ticket response time by 40% by building a triage bot",
        "Wrote Python scripts to automate weekly reports",
    ]
    assert [s.name for s in record.skill_groups[0].skills] == ["Python", "SQL"]
    assert not record.is_empty()


def test_broken_json_is_reported_with_its_location(core, write_record):
    write_record('{"sections": [}')

    result = core.load_career_record()

    assert not result.ok
    assert len(result.problems) == 1
    assert "isn't valid JSON" in result.problems[0]
    assert "line 1" in result.problems[0]


def test_missing_highlight_text_names_the_position_and_highlight(core, write_record, jordan):
    del jordan["sections"][0]["positions"][0]["highlights"][1]["text"]
    write_record(jordan)

    assert core.load_career_record().problems == [
        'Section "Experience" › Position "Support Engineer at Northwind Logistics" › Highlight 2: text is missing'
    ]


def test_every_problem_is_reported_at_once(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["title"] = ""
    jordan["skill_groups"][0]["skills"][1]["name"] = 42
    del jordan["sections"][1]["positions"][0]["start"]
    write_record(jordan)

    problems = core.load_career_record().problems

    assert len(problems) == 3
    assert 'Section "Experience" › Position "Northwind Logistics": title must not be empty' in problems
    assert 'Skill Group "Languages" › Skill 2: name must be text' in problems
    assert (
        'Section "Education" › Position "A.S. Computer Science at Riverside Community College": start date is missing'
        in problems
    )


def test_misspelled_field_is_reported_as_unknown(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["orgnization"] = "typo"
    write_record(jordan)

    assert core.load_career_record().problems == [
        'Section "Experience" › Position "Support Engineer at Northwind Logistics": '
        'has an unknown field "orgnization" (check its spelling)'
    ]


def test_badly_formatted_date_is_explained(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["start"] = "March 2021"
    write_record(jordan)

    assert core.load_career_record().problems == [
        'Section "Experience" › Position "Support Engineer at Northwind Logistics": '
        "start date must be a year like 2021 or a month like 2021-06"
    ]


def test_end_date_before_start_date_is_reported(core, write_record, jordan):
    jordan["sections"][1]["positions"][0]["end"] = "2017"
    write_record(jordan)

    assert core.load_career_record().problems == [
        'Section "Education" › Position "A.S. Computer Science at Riverside Community College": '
        "end date 2017 is before start date 2018"
    ]


@pytest.mark.parametrize(("start", "end"), [("2018", "2020-06"), ("2018-09", "2020")])
def test_start_and_end_dates_of_different_precision_are_reported(core, write_record, jordan, start, end):
    jordan["sections"][1]["positions"][0]["start"] = start
    jordan["sections"][1]["positions"][0]["end"] = end
    write_record(jordan)

    assert core.load_career_record().problems == [
        'Section "Education" › Position "A.S. Computer Science at Riverside Community College": '
        f"start date {start} and end date {end} must both have a month, or both be a year only"
    ]


@pytest.mark.parametrize("start", ["2018", "2018-09"])
def test_an_ongoing_position_may_start_with_a_month_or_a_year(core, write_record, jordan, start):
    jordan["sections"][1]["positions"][0]["start"] = start
    jordan["sections"][1]["positions"][0]["end"] = None
    write_record(jordan)

    assert core.load_career_record().ok


def test_duplicate_ids_name_both_items(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["highlights"][1]["id"] = "hl-triage-bot"
    write_record(jordan)

    assert core.load_career_record().problems == [
        'ID "hl-triage-bot" is used by both '
        'Section "Experience" › Position "Support Engineer at Northwind Logistics" › Highlight 1 and '
        'Section "Experience" › Position "Support Engineer at Northwind Logistics" › Highlight 2; '
        "every ID must be unique"
    ]


def test_ids_are_unique_across_different_kinds_of_item(core, write_record, jordan):
    jordan["skill_groups"][0]["id"] = "experience"
    write_record(jordan)

    problems = core.load_career_record().problems

    assert problems == [
        'ID "experience" is used by both Section "Experience" and Skill Group "Languages"; every ID must be unique'
    ]


def test_missing_sections_list_is_reported(core, write_record):
    write_record({"summary": "Hello"})

    assert core.load_career_record().problems == ["Career Record: list of Sections is missing"]


def test_wrong_top_level_shape_is_reported(core, write_record):
    write_record("[1, 2, 3]")

    assert core.load_career_record().problems == ["Career Record must be an object (in curly braces)"]


def test_invalid_career_record_is_never_modified(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["start"] = "soon"
    path = write_record(jordan)
    before = path.read_bytes()

    core.load_career_record()
    core.load_career_record()

    assert path.read_bytes() == before


def test_broken_json_is_never_replaced(core, write_record):
    path = write_record("{ not json")

    core.load_career_record()

    assert path.read_text(encoding="utf-8") == "{ not json"


def test_a_first_time_user_has_an_empty_career_record_no_import_draft_and_no_interview(core, write_record, jordan):
    assert core.is_first_time()

    write_record(jordan)
    assert not core.is_first_time()


def test_an_import_draft_or_an_interview_in_progress_means_not_a_first_time_user(core, data_dir):
    core.load_career_record()
    core.import_draft_path.write_text("{}", encoding="utf-8")
    assert not core.is_first_time()

    core.import_draft_path.unlink()
    core.interview_path.write_text("{}", encoding="utf-8")
    assert not core.is_first_time()


def test_a_career_record_with_problems_is_not_a_first_time_users(core, write_record):
    write_record("{ not json")

    assert not core.is_first_time()
