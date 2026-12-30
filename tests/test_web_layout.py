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
    return re.search(r'<link rel="stylesheet" href="/static/css/app\.css\?v=\w+">', page) is not None and "<style" not in page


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


def every_page(data_dir, write_record, jordan) -> tuple[dict[str, str], TestClient]:
    """One of each page, by name, rendered by an app on invented data (the AI faked)."""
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
        "Resumes": client.get("/").text,
        "Resume": client.get(f"/resumes/{resume_id}").text,
        "Delete a Resume": client.post(f"/resumes/{resume_id}/delete").text,
        "Career Record": client.get("/career-record").text,
        "Career Interview": client.post("/interview/start").text,
    }
    client.post("/interview/end")
    write_record({"sections": []})
    pages["Career Record, empty"] = client.get("/career-record").text
    client.post("/import", data={"text": "Casey Morgan"})
    pages["Import draft"] = client.get("/import").text
    return pages, client


def test_no_page_loads_a_script_stylesheet_or_font_from_another_host(data_dir, write_record, jordan):
    pages, client = every_page(data_dir, write_record, jordan)

    for name, page in pages.items():
        loaded = re.findall(r'<(?:script|link)\b[^>]*\b(?:src|href)="([^"]*)"', page)
        assert any("htmx" in url for url in loaded), name
        for url in loaded:
            assert url.startswith("/static/"), f"{name} loads {url}"
            assert client.get(url).status_code == 200, url
        assert "//" not in "".join(re.findall(r"url\(([^)]*)\)", page)), name
    stylesheet = client.get(re.search(r'href="(/static/css/app\.css[^"]*)"', pages["Resume"]).group(1)).text
    assert "http" not in "".join(re.findall(r"url\(([^)]*)\)", stylesheet))


def test_the_stylesheet_and_script_links_carry_a_version_so_an_update_is_fetched_again(data_dir, write_record, jordan):
    pages, _ = every_page(data_dir, write_record, jordan)

    links = re.findall(r'(?:src|href)="(/static/[^"]*)"', pages["Resume"])
    assert links and all(re.search(r"\?v=[0-9a-f]{8,}$", link) for link in links), links
