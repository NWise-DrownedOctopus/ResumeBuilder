"""Smoke tests for editing Positions in place: the form opens, saves and cancels; deleting asks first."""

import pytest
from fastapi.testclient import TestClient

from resumebuilder.web import create_app


@pytest.fixture
def client(core, write_record, jordan):
    write_record(jordan)
    return TestClient(create_app(core))


NORTHWIND = "/career-record/position-pos-northwind"
DETAILS = {"title": "Senior Support Engineer", "organization": "Northwind Logistics", "start": "2021-03", "end": "",
           "tech_stack": "", "link_label": "", "link_url": "", "section_id": "experience"}


def test_each_position_and_section_offers_edit_delete_and_add(client):
    page = client.get("/career-record").text

    assert f'hx-get="{NORTHWIND}/edit"' in page
    assert f'hx-get="{NORTHWIND}/delete"' in page
    assert 'hx-get="/career-record/new-position-projects/edit"' in page


def test_edit_opens_the_position_form_filled_in_with_its_section_chosen(client):
    form = client.get(f"{NORTHWIND}/edit").text

    assert f'hx-post="{NORTHWIND}"' in form
    assert 'name="title" value="Support Engineer"' in form
    assert 'name="start" value="2021-03"' in form
    assert '<option value="experience" selected>' in form
    assert ">Save<" in form and f'hx-get="{NORTHWIND}"' in form  # Cancel


def test_cancel_puts_the_position_back_as_it_was(client):
    cancelled = client.get(NORTHWIND).text

    assert "Support Engineer, Northwind Logistics" in cancelled and "<form" not in cancelled


def test_save_redraws_the_sections_with_the_position_saved(client, core):
    saved = client.post(NORTHWIND, data={**DETAILS, "section_id": "projects"})

    assert saved.status_code == 200
    assert saved.headers["HX-Retarget"] == "#record-sections"
    assert "Senior Support Engineer" in saved.text and "<form" not in saved.text
    projects = next(s for s in core.load_career_record().record.sections if s.id == "projects")
    assert [p.id for p in projects.positions] == ["pos-northwind", "pos-shelf"]  # still running, so first


def test_an_invalid_save_shows_the_problem_beside_its_field_and_keeps_the_input(client, core):
    before = core.career_record_path.read_bytes()

    refused = client.post(NORTHWIND, data={**DETAILS, "end": "2020-01"})

    assert "HX-Retarget" not in refused.headers
    assert 'value="Senior Support Engineer"' in refused.text and 'value="2020-01"' in refused.text
    assert 'id="position-pos-northwind-end-problem"' in refused.text
    assert "End date 2020-01 is before start date 2021-03" in refused.text
    assert core.career_record_path.read_bytes() == before


def test_adding_a_position_saves_it_into_its_section(client, core):
    form = client.get("/career-record/new-position-projects/edit").text
    assert 'hx-post="/career-record/new-position-projects"' in form

    saved = client.post("/career-record/new-position-projects", data={**DETAILS, "title": "Habit Tracker",
                                                                       "organization": "", "start": "2023", "end": "2023"})

    assert saved.headers["HX-Retarget"] == "#record-sections" and "Habit Tracker" in saved.text
    projects = next(s for s in core.load_career_record().record.sections if s.id == "projects")
    assert [p.title for p in projects.positions] == ["Shelf Planner", "Habit Tracker"]


def test_the_delete_confirmation_names_the_resumes_that_include_the_position(client, core):
    acme = core.create_resume("Acme Data Engineer")
    core.set_position_included(acme, "pos-northwind", True)

    confirmation = client.get(f"{NORTHWIND}/delete").text

    assert "Acme Data Engineer" in confirmation and f'href="/resumes/{acme}"' in confirmation
    assert f'hx-post="{NORTHWIND}/delete"' in confirmation
    assert f'hx-get="{NORTHWIND}"' in confirmation  # Keep it


def test_the_delete_confirmation_says_when_no_resume_includes_it(client):
    confirmation = client.get("/career-record/position-pos-shelf/delete").text

    assert "No Resume includes it" in confirmation


def test_confirming_deletes_the_position_and_redraws_the_sections(client, core):
    acme = core.create_resume("Acme")
    core.set_position_included(acme, "pos-northwind", True)

    deleted = client.post(f"{NORTHWIND}/delete")

    assert deleted.headers["HX-Retarget"] == "#record-sections"
    assert "Northwind" not in deleted.text
    assert [f.status for f in core.change_flags(acme)] == ["deleted"]


def test_an_unknown_position_is_not_found(client):
    assert client.get("/career-record/position-pos-nowhere/edit").status_code == 404


def test_opening_a_position_form_closes_the_form_or_confirmation_already_open(client):
    second = client.get(f"{NORTHWIND}/edit", params={"open_item": "position-pos-shelf"}).text

    assert 'id="position-pos-shelf" hx-swap-oob="true"' in second
    assert 'hx-get="/career-record/position-pos-shelf/edit"' in second
