"""Smoke tests for editing the Career Record in place: Edit opens a form, Save saves, Cancel restores."""

import pytest
from fastapi.testclient import TestClient

from resumebuilder.web import create_app


@pytest.fixture
def client(core, write_record, jordan):
    write_record(jordan)
    return TestClient(create_app(core))


def test_each_item_on_the_career_record_page_has_an_edit_button(client):
    page = client.get("/career-record").text

    assert 'hx-get="/career-record/contact/edit"' in page
    assert 'hx-get="/career-record/summary/edit"' in page


def test_edit_opens_the_contact_details_form_filled_in(client):
    form = client.get("/career-record/contact/edit").text

    assert 'hx-post="/career-record/contact"' in form
    assert 'name="name" value="Jordan Avery"' in form
    assert 'value="https://example.com/jordan"' in form
    assert ">Save<" in form and 'hx-get="/career-record/contact"' in form  # Cancel


def test_save_saves_and_shows_the_item_read_only_again(client, core):
    saved = client.post("/career-record/summary", data={"summary": "Turns repeated chores into tools."})

    assert saved.status_code == 200
    assert "Turns repeated chores into tools." in saved.text
    assert 'hx-get="/career-record/summary/edit"' in saved.text and "<form" not in saved.text
    assert core.load_career_record().record.summary == "Turns repeated chores into tools."


def test_an_invalid_save_shows_the_problem_beside_its_field_and_keeps_the_input(client, core):
    before = core.career_record_path.read_bytes()

    refused = client.post("/career-record/contact", data={
        "name": "Jordan Q. Avery", "email": "", "phone": "", "location": "",
        "link_label": ["Portfolio", "GitHub"], "link_url": ["https://example.com/jordan", ""],
    })

    assert refused.status_code == 200
    assert 'value="Jordan Q. Avery"' in refused.text and 'value="GitHub"' in refused.text
    assert 'id="contact-links-1-url-problem"' in refused.text and "URL must not be empty" in refused.text
    assert core.career_record_path.read_bytes() == before


def test_cancel_puts_the_item_back_as_it_was(client):
    cancelled = client.get("/career-record/contact").text

    assert "Jordan Avery" in cancelled and "<form" not in cancelled
    assert 'hx-get="/career-record/contact/edit"' in cancelled


def test_opening_a_second_form_closes_the_first(client):
    second = client.get("/career-record/summary/edit", params={"open_item": "contact"}).text

    assert 'hx-post="/career-record/summary"' in second
    # The Contact details form that was open comes back read-only, swapped out of band.
    assert 'id="contact" hx-swap-oob="true"' in second
    assert 'hx-get="/career-record/contact/edit"' in second


def test_an_import_draft_is_shown_without_edit_buttons(data_dir):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            return {"contact": {"name": "Casey Morgan"}, "summary": "Analyst who likes tidy data.", "sections": []}

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())))
    client.post("/import", data={"text": "Casey Morgan, Data Analyst"})

    review = client.get("/import").text
    assert "Casey Morgan" in review and "Analyst who likes tidy data." in review
    assert "/edit" not in review
