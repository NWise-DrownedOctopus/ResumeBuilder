"""Smoke tests for the shared layout: the two areas, the navigation bar, the stylesheet and the fonts."""

import re

from fastapi.testclient import TestClient

from resumebuilder.web import create_app

CAREER_RECORD, RESUMES = "Career Record", "Resumes"


def current_area(page: str) -> str:
    """The navigation bar's link marked as the current area."""
    marked = re.findall(r'<a [^>]*aria-current="page"[^>]*>([^<]+)</a>', page)
    assert len(marked) == 1, f"expected one current area, found {marked}"
    return marked[0].strip()


def test_the_home_page_is_the_resumes_list_with_resumes_marked(core, write_record, jordan):
    write_record(jordan)
    core.create_resume("Acme", "Acme wants Python.")

    page = TestClient(create_app(core)).get("/")

    assert page.status_code == 200
    assert current_area(page.text) == RESUMES
    assert "Acme wants Python." in page.text and 'action="/resumes"' in page.text
    assert "Support Engineer, Northwind Logistics" not in page.text  # the Career Record has its own page


def test_the_career_record_has_its_own_page_with_career_record_marked(core, write_record, jordan):
    write_record(jordan)

    page = TestClient(create_app(core)).get("/career-record")

    assert page.status_code == 200
    assert current_area(page.text) == CAREER_RECORD
    assert "Support Engineer, Northwind Logistics" in page.text


def test_a_first_time_user_is_sent_to_the_career_record_page_which_offers_import_and_the_interview(core):
    client = TestClient(create_app(core))

    home = client.get("/", follow_redirects=False)
    assert home.status_code == 303 and home.headers["location"] == "/career-record"

    welcome = client.get("/career-record").text
    assert 'action="/import"' in welcome and 'action="/import/file"' in welcome
    assert 'action="/interview/start"' in welcome


def test_a_career_record_with_problems_is_not_redirected_and_shows_its_problems(core, write_record):
    write_record("{ not json")
    client = TestClient(create_app(core))

    assert client.get("/", follow_redirects=False).status_code == 200
    page = client.get("/career-record").text
    assert "1 problem" in page and "Fix these in the file and reload this page" in page


def uses_the_shared_layout(page: str) -> bool:
    return '<link rel="stylesheet" href="/static/css/app.css">' in page and "<style" not in page


def test_every_page_uses_the_shared_layout_and_marks_its_area(data_dir, write_record, jordan):
    from interview_fake_ai import says
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            return {"contact": {"name": "Casey Morgan"}, "sections": []}

        def interview_turn(self, conversation, career_record, target=None):
            return says("Where do you work now?")

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())
    client = TestClient(create_app(core))
    resume_id = core.create_resume("Acme")
    pages = {
        "New Resume": (client.get("/"), RESUMES),
        'id="picker"': (client.get(f"/resumes/{resume_id}"), RESUMES),
        "Delete the Resume": (client.post(f"/resumes/{resume_id}/delete"), RESUMES),
        "Support Engineer": (client.get("/career-record"), CAREER_RECORD),
        "Where do you work now?": (client.post("/interview/start"), CAREER_RECORD),
    }
    client.post("/interview/end")
    write_record({"sections": []})
    client.post("/import", data={"text": "Casey Morgan"})
    pages["Review your Import draft"] = (client.get("/import"), CAREER_RECORD)

    for name, (page, area) in pages.items():  # each page named by something only it shows
        assert page.status_code == 200 and name in page.text, name
        assert uses_the_shared_layout(page.text), name
        assert current_area(page.text) == area, name


def test_the_fonts_are_served_by_the_app_with_their_licences(core):
    client = TestClient(create_app(core))
    stylesheet = client.get("/static/css/app.css")
    page = client.get("/career-record").text

    assert stylesheet.status_code == 200
    for font in re.findall(r'url\("\.\./(fonts/[^"]+)"\)', stylesheet.text):
        assert client.get(f"/static/{font}").status_code == 200, font
    for family in ("fraunces", "dm-sans"):
        licence = client.get(f"/static/fonts/{family}/OFL.txt")
        assert licence.status_code == 200 and "SIL Open Font License" in licence.text
    assert "Fraunces" in stylesheet.text and "DM Sans" in stylesheet.text
    for page_or_sheet in (page, stylesheet.text):
        assert "fonts.googleapis" not in page_or_sheet and "fonts.gstatic" not in page_or_sheet
