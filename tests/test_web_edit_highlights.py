"""Smoke tests for editing Highlights in place: the form opens, saves and cancels; moves; deleting asks first."""

import pytest
from fastapi.testclient import TestClient

from resumebuilder.web import create_app


@pytest.fixture
def client(core, write_record, jordan):
    write_record(jordan)
    return TestClient(create_app(core))


REPORTS = "/career-record/highlight-hl-reports"


def highlight_ids(core, position_id="pos-northwind"):
    record = core.load_career_record().record
    return [h.id for s in record.sections for p in s.positions if p.id == position_id for h in p.highlights]


def test_each_highlight_offers_edit_delete_and_moves_and_each_position_add(client):
    page = client.get("/career-record").text

    assert f'hx-get="{REPORTS}/edit"' in page
    assert f'hx-get="{REPORTS}/delete"' in page
    assert page.count(f'hx-post="{REPORTS}/move"') == 2
    assert 'hx-get="/career-record/new-highlight-pos-northwind/edit"' in page


def test_edit_opens_the_highlight_form_filled_in_and_cancel_puts_it_back(client):
    form = client.get(f"{REPORTS}/edit").text
    assert f'hx-post="{REPORTS}"' in form
    assert ">Wrote Python scripts to automate weekly reports</textarea>" in form
    assert f'hx-get="{REPORTS}"' in form  # Cancel

    cancelled = client.get(REPORTS).text
    assert "Wrote Python scripts to automate weekly reports" in cancelled and "<form" not in cancelled


def test_save_redraws_the_sections_with_the_highlight_saved(client, core):
    saved = client.post(REPORTS, data={"text": "Automated weekly reports with Python"})

    assert saved.headers["HX-Retarget"] == "#record-sections"
    assert "Automated weekly reports with Python" in saved.text and "<form" not in saved.text


def test_an_empty_highlight_is_refused_beside_its_field(client, core):
    before = core.career_record_path.read_bytes()

    refused = client.post(REPORTS, data={"text": "  "})

    assert "HX-Retarget" not in refused.headers
    assert 'id="highlight-hl-reports-text-problem"' in refused.text
    assert core.career_record_path.read_bytes() == before


def test_adding_a_highlight_saves_it_last_under_its_position(client, core):
    url = "/career-record/new-highlight-pos-northwind"
    assert f'hx-post="{url}"' in client.get(f"{url}/edit").text

    saved = client.post(url, data={"text": "Trained three new support hires"})

    assert saved.headers["HX-Retarget"] == "#record-sections" and "Trained three new support hires" in saved.text
    assert highlight_ids(core)[:2] == ["hl-triage-bot", "hl-reports"] and len(highlight_ids(core)) == 3


def test_moving_a_highlight_redraws_the_sections_in_the_new_order(client, core):
    moved = client.post(f"{REPORTS}/move", data={"by": "-1"})

    assert moved.headers["HX-Retarget"] == "#record-sections"
    assert moved.text.index("Wrote Python scripts") < moved.text.index("Cut ticket response time")
    assert highlight_ids(core) == ["hl-reports", "hl-triage-bot"]


def test_the_delete_confirmation_names_the_resumes_that_include_the_highlight(client, core):
    acme = core.create_resume("Acme Data Engineer")
    core.set_position_included(acme, "pos-northwind", True)

    confirmation = client.get(f"{REPORTS}/delete").text

    assert "Wrote Python scripts to automate weekly reports" in confirmation
    assert "Acme Data Engineer" in confirmation and f'href="/resumes/{acme}"' in confirmation
    assert f'hx-post="{REPORTS}/delete"' in confirmation


def test_confirming_deletes_the_highlight_and_flags_it_on_the_resume(client, core):
    acme = core.create_resume("Acme")
    core.set_position_included(acme, "pos-northwind", True)

    deleted = client.post(f"{REPORTS}/delete")

    assert deleted.headers["HX-Retarget"] == "#record-sections"
    assert "Wrote Python scripts" not in deleted.text
    assert [(f.item_id, f.status) for f in core.change_flags(acme)] == [("hl-reports", "deleted")]


def test_an_unknown_highlight_is_not_found(client):
    assert client.get("/career-record/highlight-hl-nowhere/edit").status_code == 404
    assert client.post("/career-record/highlight-hl-nowhere/move", data={"by": "1"}).status_code == 404


def test_after_a_move_the_focus_stays_on_a_move_button_of_that_highlight(client):
    import re

    def focused(html):
        return re.findall(r'<button[^>]*hx-post="([^"]+)" hx-vals=\'\{"by": (-?1)\}\'[^>]*autofocus', html)

    # Moved down to the end: Move down is now disabled, so Move up keeps the focus.
    moved = client.post("/career-record/highlight-hl-triage-bot/move", data={"by": "1"}).text
    assert focused(moved) == [("/career-record/highlight-hl-triage-bot/move", "-1")]


def test_a_move_keeps_an_open_form_open_with_what_was_typed(client):
    import re

    page = client.get("/career-record").text
    move_buttons = re.findall(r'<button[^>]*hx-post="[^"]+/move"[^>]*>', page)
    assert move_buttons and all('hx-include="#record form"' in button for button in move_buttons)

    # Another Position's form is open, with a new title typed but not saved, when a Highlight moves.
    open_form = {"open_item": "position-pos-shelf", "title": "Shelf Planner 2", "organization": "",
                 "start": "2024-02", "end": "2024-05", "tech_stack": "Python, SQLite", "link_label": "GitHub",
                 "link_url": "https://github.example.com/javery/shelf", "section_id": "projects"}
    moved = client.post(f"{REPORTS}/move", data={"by": "-1", **open_form}).text

    form = moved[moved.index('id="position-pos-shelf"'):]
    form = form[:form.index("</form>")]
    assert 'hx-post="/career-record/position-pos-shelf"' in form
    assert 'value="Shelf Planner 2"' in form and '<option value="projects" selected>' in form
    assert "autofocus" not in form  # the focus stays on the Move button pressed
    assert re.search(rf'hx-post="{REPORTS}/move"[^>]*autofocus', moved)
