"""Smoke tests: the pages render. Behaviour is tested through the application core."""

import io
import re
from html import unescape

from docx import Document
from fastapi.testclient import TestClient

from resumebuilder.web import create_app


def test_career_record_page_shows_the_career_record(core, write_record, jordan):
    write_record(jordan)

    page = TestClient(create_app(core)).get("/career-record")

    assert page.status_code == 200
    assert "Jordan Avery" in page.text
    assert "Support Engineer, Northwind Logistics" in page.text
    assert "Mar 2021 – Present" in page.text
    assert "Python, SQL" in page.text


def test_career_record_page_shows_a_single_year_once(core, write_record, jordan):
    jordan["sections"][1]["positions"][0]["start"] = "2023"
    jordan["sections"][1]["positions"][0]["end"] = "2023"
    write_record(jordan)

    page = TestClient(create_app(core)).get("/career-record")

    assert ">2023<" in page.text and "2023 – 2023" not in page.text


def test_pages_show_a_positions_tech_stack_and_link_and_a_blank_organization_without_a_comma(
    core, write_record, jordan
):
    jordan["sections"][2]["positions"].append({
        "id": "pos-habits", "organization": "", "title": "Habit Tracker", "start": "2023", "end": "2023",
        "tech_stack": "Python, Flask", "link": {"label": "GitHub", "url": "https://github.example.com/javery/habits"},
        "highlights": [{"id": "hl-habits", "text": "Built a habit tracker"}],
    })
    write_record(jordan)
    client = TestClient(create_app(core))
    resume_id = core.create_resume("Acme")

    career_record_page = client.get("/career-record").text
    picker = client.post(f"/resumes/{resume_id}/positions/pos-habits", data={"included": "true"}).text
    resume_page = client.get(f"/resumes/{resume_id}").text

    for page in (career_record_page, picker, resume_page):
        assert "Habit Tracker," not in page
        assert "Python, Flask" in page
        assert '<a href="https://github.example.com/javery/habits">GitHub</a>' in page


def test_career_record_page_lists_problems(core, write_record):
    write_record("{ not json")

    page = TestClient(create_app(core)).get("/career-record")

    assert page.status_code == 200
    assert "1 problem" in page.text
    assert "isn&#39;t valid JSON" in page.text


def test_resume_pages_create_tick_and_download(core, write_record, jordan):
    write_record(jordan)
    client = TestClient(create_app(core))

    created = client.post("/resumes", data={"name": "Acme", "job_posting": "Python please"}, follow_redirects=False)
    assert created.status_code == 303
    page = client.get(created.headers["location"])
    assert page.status_code == 200 and "Python please" in page.text

    picker = client.post("/resumes/acme/positions/pos-northwind", data={"included": "true"})
    assert picker.status_code == 200 and 'id="picker"' in picker.text

    download = client.get("/resumes/acme/docx")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "Acme.docx" in download.headers["content-disposition"]


def test_creating_a_resume_without_a_name_shows_the_problem(core, write_record, jordan):
    write_record(jordan)

    page = TestClient(create_app(core)).post("/resumes", data={"name": " "})

    assert page.status_code == 400 and "Give the Resume a name" in page.text


def test_first_run_page_explains_the_empty_career_record(core):
    page = TestClient(create_app(core)).get("/")  # a first-time user is sent to the Career Record

    assert page.status_code == 200
    assert "Your Career Record is empty" in page.text


def test_resume_page_reorders_and_shows_the_word_count(core, write_record, jordan):
    write_record(jordan)
    client = TestClient(create_app(core))
    client.post("/resumes", data={"name": "Acme"})
    client.post("/resumes/acme/positions/pos-northwind", data={"included": "true"})
    client.post("/resumes/acme/positions/pos-degree", data={"included": "true"})

    page = client.get("/resumes/acme")
    assert 'id="order"' in page.text and 'id="length"' in page.text and "of 550 words" in page.text

    order = client.post("/resumes/acme/sections/education/move", data={"by": "-1"})
    assert order.status_code == 200 and order.text.index("Education") < order.text.index("Experience")
    order = client.post("/resumes/acme/highlights/hl-reports/move", data={"by": "-1"})
    assert order.status_code == 200 and order.text.index("weekly reports") < order.text.index("triage bot")

    length = client.post("/resumes/acme/word-target", data={"word_target": "600"})
    assert length.status_code == 200 and "of 600 words" in length.text
    length = client.post("/resumes/acme/word-target", data={"word_target": "lots"})
    assert "whole number" in length.text


def test_order_and_word_count_refreshes_survive_a_broken_resume(core, write_record, jordan, data_dir):
    write_record(jordan)
    client = TestClient(create_app(core))
    client.post("/resumes", data={"name": "Acme"})
    (data_dir / "resumes" / "acme.json").write_text("{ broken", encoding="utf-8")

    for path in ["/resumes/acme/order", "/resumes/acme/word-count"]:
        refreshed = client.get(path)
        assert refreshed.status_code == 200 and "This Resume has problems" in refreshed.text


def test_resume_list_duplicates_deletes_and_shows_problems(core, write_record, jordan, data_dir):
    write_record(jordan)
    client = TestClient(create_app(core))
    client.post("/resumes", data={"name": "Acme", "job_posting": "Acme wants Python."})
    (data_dir / "resumes" / "broken.json").write_text("{ broken", encoding="utf-8")

    home = client.get("/")
    assert "Acme wants Python." in home.text and "isn&#39;t valid JSON" in home.text
    assert 'action="/resumes/acme/delete"' in home.text and "confirm(" in home.text
    assert 'href="/resumes/broken"' in home.text

    duplicated = client.post("/resumes/acme/duplicate", follow_redirects=False)
    assert duplicated.status_code == 303 and duplicated.headers["location"] == "/resumes/acme-copy"

    deleted = client.post("/resumes/broken/delete", data={"confirmed": "yes"}, follow_redirects=False)
    assert deleted.status_code == 303
    assert "broken" not in client.get("/").text

    missing = client.post("/resumes/nope/delete", data={"confirmed": "yes"})
    assert missing.status_code == 404 and "There is no Resume" in missing.text


def test_deleting_without_confirmation_asks_first(core, write_record, jordan, data_dir):
    write_record(jordan)
    client = TestClient(create_app(core))
    client.post("/resumes", data={"name": "Acme"})

    asked = client.post("/resumes/acme/delete")
    assert asked.status_code == 200 and "Delete the Resume" in asked.text
    assert (data_dir / "resumes" / "acme.json").exists()

    confirmed = client.post("/resumes/acme/delete", data={"confirmed": "yes"}, follow_redirects=False)
    assert confirmed.status_code == 303 and not (data_dir / "resumes" / "acme.json").exists()


def test_resume_page_flags_career_record_changes_and_accepts_them(core, write_record, jordan):
    write_record(jordan)
    client = TestClient(create_app(core))
    client.post("/resumes", data={"name": "Acme"})
    client.post("/resumes/acme/positions/pos-northwind", data={"included": "true"})
    jordan["sections"][0]["positions"][0]["highlights"][0]["text"] = "Cut response time by 45%"
    jordan["sections"][0]["positions"][0]["highlights"].pop(1)
    write_record(jordan)

    page = client.get("/resumes/acme")
    assert 'id="changes"' in page.text
    assert "Changed since added" in page.text and "Deleted from Career Record" in page.text

    changes = client.post("/resumes/acme/changes/hl-triage-bot/accept")
    assert changes.status_code == 200 and "items-changed" in changes.headers["hx-trigger"]
    assert "Changed since added" not in changes.text and "Deleted from Career Record" in changes.text

    refused = client.post("/resumes/acme/changes/hl-triage-bot/accept")
    assert "no change to accept" in refused.text


def test_each_wording_box_has_a_visible_label(data_dir, write_record, jordan):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def reword(self, job_posting, highlight_text, position_title, organization):
            return {"text": "Built an LLM triage bot"}

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())
    resume_id = core.create_resume("Acme", "LLM tooling")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.suggest_rewording(resume_id, "hl-triage-bot")

    panel = TestClient(create_app(core)).get(f"/resumes/{resume_id}/wording").text

    boxes = re.findall(r"<textarea [^>]*>", panel)
    assert len(boxes) == 3  # two Highlights, and the waiting suggestion for one of them
    for box in boxes:
        box_id = re.search(r'id="([^"]+)"', box).group(1)
        label = re.search(rf'<label class="field-label" for="{box_id}">([^<]+)</label>', panel)
        assert label and label.group(1).strip(), box


def test_the_download_step_ends_with_the_download(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    page = TestClient(create_app(core)).get(f"/resumes/{resume_id}").text
    download_step = page[page.index('id="step-7"'):page.index("</section>", page.index('id="step-7"'))]

    assert "Download .docx" in download_step and "/duplicate" not in download_step


def test_rewording_pages_reword_save_back_and_revert(core, write_record, jordan):
    write_record(jordan)
    client = TestClient(create_app(core))
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    item = f"/resumes/{resume_id}/highlights/hl-triage-bot"

    page = client.get(f"/resumes/{resume_id}")
    assert page.status_code == 200 and 'id="wording"' in page.text

    reworded = client.post(f"{item}/wording", data={"text": "Built a triage bot"})
    assert reworded.status_code == 200 and "Reworded for this Resume" in reworded.text
    assert reworded.headers["HX-Trigger"] == "wording-changed"

    empty = client.post(f"{item}/wording", data={"text": " "})
    assert "untick it instead" in empty.text

    reverted = client.post(f"{item}/revert")
    assert reverted.status_code == 200 and "Reworded for this Resume" not in reverted.text

    client.post(f"{item}/wording", data={"text": "Built a triage bot"})
    saved = client.post(f"{item}/save-back")
    assert saved.status_code == 200 and "Reworded for this Resume" not in saved.text
    assert "Built a triage bot" in client.get(f"/resumes/{resume_id}/picker").text


def test_save_back_saves_the_wording_on_screen(core, write_record, jordan, data_dir):
    write_record(jordan)
    client = TestClient(create_app(core))
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)

    client.post(f"/resumes/{resume_id}/highlights/hl-triage-bot/save-back", data={"text": "Typed just now"})

    assert "Typed just now" in (data_dir / "career-record.json").read_text(encoding="utf-8")


def test_wording_says_when_the_career_record_has_problems(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    write_record("{ not json")

    panel = TestClient(create_app(core)).get(f"/resumes/{resume_id}/wording")

    assert "Your Career Record has problems" in panel.text and "Deleted from your Career Record" not in panel.text


def test_match_panel_suggests_and_accepts(data_dir, write_record, jordan):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def match(self, job_posting, career_record):
            return {"positions": [], "highlights": [], "skills": [{"id": "sk-sql", "reason": "The posting wants SQL"}]}

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())
    client = TestClient(create_app(core))
    general, acme = core.create_resume("General"), core.create_resume("Acme", "SQL analyst")

    assert "Match needs a Job Posting" in client.get(f"/resumes/{general}").text
    assert 'id="match"' in client.get(f"/resumes/{acme}").text

    panel = client.post(f"/resumes/{acme}/match")
    assert panel.status_code == 200 and "The posting wants SQL" in panel.text

    accepted = client.post(f"/resumes/{acme}/suggestions/sk-sql/accept")
    assert accepted.status_code == 200 and "The posting wants SQL" not in accepted.text
    assert "items-changed" in accepted.headers["HX-Trigger"]


def test_wording_panel_suggests_a_rewording_and_accepts_or_rejects_it(data_dir, write_record, jordan):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def reword(self, job_posting, highlight_text, position_title, organization):
            return {"text": "Built an LLM triage bot cutting response time by 45%"}

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())
    client = TestClient(create_app(core))
    general, acme = core.create_resume("General"), core.create_resume("Acme", "LLM tooling")
    for resume_id in (general, acme):
        core.set_position_included(resume_id, "pos-northwind", True)
    item = f"/resumes/{acme}/highlights/hl-triage-bot/reword"

    assert "Reword needs a Job Posting" in client.get(f"/resumes/{general}/wording").text
    assert f'hx-post="{item}"' in client.get(f"/resumes/{acme}").text

    suggested = client.post(item)
    assert suggested.status_code == 200 and "Built an LLM triage bot" in suggested.text
    assert "45" in suggested.text and "Check" in suggested.text

    rejected = client.post(f"{item}/reject")
    assert rejected.status_code == 200 and "Built an LLM triage bot" not in rejected.text

    client.post(item)
    accepted = client.post(f"{item}/accept", data={"text": "Built an LLM triage bot"})
    assert accepted.status_code == 200 and "Reworded for this Resume" in accepted.text
    assert accepted.headers["HX-Trigger"] == "wording-changed"
    assert "Built an LLM triage bot" in client.get(f"/resumes/{acme}/order").text


def test_import_pages_draft_review_and_accept(data_dir):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            position = {"organization": "Bluebird Foods", "title": "Data Analyst", "start": "2022", "end": "present"}
            return {
                "contact": {"name": "Casey Morgan"},
                "sections": [{"name": "Experience", "positions": [{**position, "highlights": ["Built a dashboard"]}]}],
            }

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())))
    assert 'action="/import"' in client.get("/").text  # a first-time user is sent to the Career Record

    imported = client.post("/import", data={"text": "Casey Morgan, Data Analyst"}, follow_redirects=False)
    assert imported.status_code == 303 and imported.headers["location"] == "/import"
    review = client.get("/import")
    assert review.status_code == 200 and "Data Analyst, Bluebird Foods" in review.text
    assert "Import draft is waiting" in client.get("/career-record").text

    accepted = client.post("/import/accept")
    assert accepted.status_code == 200 and "Built a dashboard" in accepted.text
    assert 'action="/import"' not in accepted.text
    assert client.get("/import", follow_redirects=False).status_code == 303


def test_an_import_sent_by_htmx_goes_to_the_draft_or_shows_the_page_again_with_the_problem(data_dir):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            if "Bluebird" not in text:
                return {"sections": [{"name": "Experience", "positions": [{"organization": "Bluebird Foods"}]}]}
            return {"contact": {"name": "Casey Morgan"}, "sections": []}

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())))
    htmx = {"HX-Request": "true"}

    refused = client.post("/import", data={"text": "Casey Morgan"}, headers=htmx)
    assert refused.status_code == 200  # htmx only swaps in a successful reply
    assert "title must not be empty" in refused.text and "Casey Morgan</textarea>" in refused.text

    imported = client.post("/import", data={"text": "Casey Morgan, Bluebird"}, headers=htmx, follow_redirects=False)
    assert imported.status_code == 200 and imported.headers["HX-Redirect"] == "/import"


def test_import_problems_are_shown_with_the_pasted_text_kept(data_dir):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            return {"sections": [{"name": "Experience", "positions": [{"organization": "Bluebird Foods"}]}]}

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())))

    page = client.post("/import", data={"text": "Casey Morgan at Bluebird"})
    assert page.status_code == 400
    assert "title must not be empty" in page.text and "Casey Morgan at Bluebird</textarea>" in page.text

    discarded = client.post("/import/discard")
    assert discarded.status_code == 200 and 'action="/import"' in discarded.text


def test_import_from_a_file_drafts_or_explains(data_dir):
    from resume_files import make_docx, make_pdf
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            position = {"organization": "Bluebird Foods", "title": "Data Analyst", "start": "2022", "end": "present"}
            return {"contact": {"name": "Casey Morgan"}, "sections": [{"name": "Experience", "positions": [position]}]}

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())))
    assert 'action="/import/file"' in client.get("/").text

    scanned = client.post("/import/file", files={"file": ("scan.pdf", make_pdf([]), "application/pdf")})
    assert scanned.status_code == 400 and "scan.pdf has no text" in scanned.text
    assert 'action="/import/file"' in scanned.text

    no_file = client.post("/import/file")
    assert no_file.status_code == 400 and "Choose a .docx or PDF file" in no_file.text

    resume_file = ("Casey.docx", make_docx(["Casey Morgan", "Data Analyst, Bluebird Foods"]), "application/octet-stream")
    imported = client.post("/import/file", files={"file": resume_file}, follow_redirects=False)
    assert imported.status_code == 303 and imported.headers["location"] == "/import"
    assert "Data Analyst, Bluebird Foods" in client.get("/import").text


def test_an_incomplete_import_from_a_file_puts_its_text_in_the_paste_box(data_dir):
    from resume_files import make_pdf
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def extract_career_record(self, text):
            return {"sections": [{"name": "Experience", "positions": [{"organization": "Bluebird Foods"}]}]}

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())))

    page = client.post("/import/file", files={"file": ("cv.pdf", make_pdf(["Casey Morgan at Bluebird"]), "application/pdf")})
    assert page.status_code == 400
    assert "title must not be empty" in page.text and "Casey Morgan at Bluebird</textarea>" in page.text


def test_career_interview_pages_chat_approve_and_resume(data_dir):
    from interview_fake_ai import FakeAI, offline, says
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    position = {"kind": "position", "section": "Experience", "organization": "Bluebird Foods", "title": "Data Analyst",
                "start": "2022-01", "end": "present", "highlights": ["Built a sales dashboard"]}
    ai = FakeAI(says("Where do you work now?"), says("Here's that Position.", position), offline(), says("Anywhere before?"))
    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)))
    assert 'action="/interview/start"' in client.get("/").text

    started = client.post("/interview/start")
    assert started.status_code == 200 and "Where do you work now?" in started.text
    assert 'href="/interview"' in client.get("/career-record").text  # the interview in progress can be resumed

    drafted = client.post("/interview/answer", data={"text": "Data Analyst at Bluebird Foods"})
    assert "Data Analyst at Bluebird Foods" in drafted.text and "Built a sales dashboard" in drafted.text
    assert 'action="/interview/approve"' in drafted.text and 'action="/interview/answer"' not in drafted.text

    failed = client.post("/interview/approve")
    assert failed.status_code == 400 and "be reached; check your internet" in failed.text
    assert AI_ERROR in failed.text  # the one error style for every AI failure
    assert 'action="/interview/retry"' in failed.text
    assert "Built a sales dashboard" in client.get("/career-record").text  # approved and saved despite the failure

    retried = client.post("/interview/retry")
    assert retried.status_code == 200 and "Anywhere before?" in retried.text

    ended = client.post("/interview/end")
    assert ended.status_code == 200 and 'action="/interview/start"' in ended.text
    assert client.get("/interview", follow_redirects=False).status_code == 303


def test_a_career_interview_can_be_aimed_at_one_new_position(data_dir):
    from interview_fake_ai import FakeAI, says
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    position = {"kind": "position", "section": "Volunteering", "organization": "Lakeside Chess Club",
                "title": "Treasurer", "start": "2024", "end": "present", "highlights": []}
    ai = FakeAI(says("Tell me about it."), says("Here it is.", position))
    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)))
    home = client.get("/").text
    assert 'name="section"' in home and "<option>Projects</option>" in home and 'name="new_position"' in home

    started = client.post("/interview/start", data={"section": "Experience", "new_section": "Volunteering",
                                                    "new_position": "yes"})
    assert started.status_code == 200 and "one new Position in Volunteering" in started.text
    assert ai.calls[0]["target"] == {"kind": "position", "section": "Volunteering"}

    client.post("/interview/answer", data={"text": "Treasurer of the chess club since 2024"})
    saved = client.post("/interview/approve")
    assert saved.status_code == 200 and "is saved to your Career Record" in saved.text
    assert 'action="/interview/answer"' not in saved.text and 'action="/interview/retry"' not in saved.text


def offline_ai(*methods):
    """A fake AI whose every named method fails as if Claude couldn't be reached."""
    from resumebuilder.ai import AIUnavailable

    def fail(*args, **kwargs):
        raise AIUnavailable("Claude couldn't be reached; check your internet connection.")

    return type("OfflineAI", (), {name: staticmethod(fail) for name in methods})()


AI_ERROR = 'class="ai-error"'


def test_a_match_failure_shows_in_the_shared_ai_error_style(data_dir, write_record, jordan):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=offline_ai("match"))
    client = TestClient(create_app(core))
    acme = core.create_resume("Acme", "SQL analyst")

    page = client.get(f"/resumes/{acme}").text
    assert "Matching against the Job Posting… this can take a minute" in page

    failed = client.post(f"/resumes/{acme}/match")
    assert failed.status_code == 200 and AI_ERROR in failed.text
    assert "couldn&#39;t be reached" in failed.text


def test_a_reword_failure_shows_in_the_shared_ai_error_style_and_keeps_the_wording(data_dir, write_record, jordan):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=offline_ai("reword"))
    client = TestClient(create_app(core))
    acme = core.create_resume("Acme", "LLM tooling")
    core.set_position_included(acme, "pos-northwind", True)
    client.post(f"/resumes/{acme}/highlights/hl-triage-bot/wording", data={"text": "Built a triage bot"})

    assert "Rewording in the Job Posting&#39;s language…" in client.get(f"/resumes/{acme}/wording").text

    failed = client.post(f"/resumes/{acme}/highlights/hl-triage-bot/reword")
    assert failed.status_code == 200 and AI_ERROR in failed.text
    assert "Built a triage bot</textarea>" in failed.text


def test_an_import_failure_shows_in_the_shared_ai_error_style_and_keeps_the_pasted_text(data_dir):
    from resume_files import make_docx
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    client = TestClient(create_app(ResumeBuilder(data_dir, TEMPLATE_PATH, ai=offline_ai("extract_career_record"))))

    page = client.get("/career-record").text
    assert page.count("Extraction can take a minute") == 2  # beside Import file and Import
    assert page.count('class="spinner"') == 2
    for url, wait in [("/import/file", "import-file-running"), ("/import", "import-text-running")]:
        form = page[page.index(f'action="{url}"'):].split(">", 1)[0]
        assert f'hx-post="{url}"' in form and f'hx-indicator="#{wait}"' in form and "hx-disabled-elt" in form
    assert "<script>" not in page  # htmx shows the wait, as for Match and Reword

    failed = client.post("/import", data={"text": "Casey Morgan, Data Analyst"})
    assert failed.status_code == 400 and AI_ERROR in failed.text
    assert "Casey Morgan, Data Analyst</textarea>" in failed.text

    resume_file = ("Casey.docx", make_docx(["Casey Morgan", "Data Analyst, Bluebird Foods"]), "application/octet-stream")
    failed_file = client.post("/import/file", files={"file": resume_file})
    assert failed_file.status_code == 400 and AI_ERROR in failed_file.text


STEP_NAMES = ["Job Posting", "Match", "What to include", "Order", "Wording", "Summary", "Download"]


def test_resume_page_is_seven_numbered_steps_with_a_rail_of_status_lines(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)

    page = TestClient(create_app(core)).get(f"/resumes/{resume_id}").text

    headings = [page.index(f'id="step-{n}-heading"') for n in range(1, 8)]
    assert headings == sorted(headings)
    for n, name in enumerate(STEP_NAMES, start=1):
        assert f'<a href="#step-{n}"' in page  # the rail jumps to each step
        assert name in page[headings[n - 1]:headings[n - 1] + 300]
    assert page.count("1 Position and 2 Highlights included") == 2  # in the rail and in the step
    assert "No Job Posting yet, so Match is unavailable" in page
    for old_heading in ["<h2>Match</h2>", "<h2>Order</h2>", "<h2>Wording</h2>", "<h2>What to include</h2>"]:
        assert old_heading not in page
    assert "IntersectionObserver" in page  # the rail marks the step in view


def test_status_lines_refresh_out_of_band_after_every_resume_change(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    client = TestClient(create_app(core))
    page = client.get(f"/resumes/{resume_id}").text
    listener = page[page.index('id="step-statuses"'):].split(">", 1)[0]
    for event in ["resume-changed", "wording-changed", "order-changed", "items-changed",
                  "job-posting-changed", "suggestions-changed", "word-target-changed"]:
        assert f"{event} from:body" in listener

    core.set_position_included(resume_id, "pos-degree", True)
    refreshed = client.get(f"/resumes/{resume_id}/steps").text

    assert 'hx-swap-oob="innerHTML:#rail-status-3"' in refreshed
    assert 'hx-swap-oob="innerHTML:#step-status-3"' in refreshed
    assert "1 Position included" in refreshed


def test_saving_the_word_target_fires_the_refresh_event(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    saved = TestClient(create_app(core)).post(f"/resumes/{resume_id}/word-target", data={"word_target": "400"})

    assert saved.headers["HX-Trigger"] == "word-target-changed"


def test_match_and_reword_responses_fire_the_refresh_event(data_dir, write_record, jordan):
    from resumebuilder.config import TEMPLATE_PATH
    from resumebuilder.core import ResumeBuilder

    class FakeAI:
        def match(self, job_posting, career_record):
            return {"positions": [], "highlights": [], "skills": [{"id": "sk-sql", "reason": "The posting wants SQL"},
                                                                  {"id": "sk-python", "reason": "And Python"}]}

        def reword(self, job_posting, highlight_text, position_title, organization):
            return {"text": "Built a triage bot for SQL support"}

    write_record(jordan)
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI())
    client = TestClient(create_app(core))
    resume_id = core.create_resume("Acme", "SQL analyst")
    core.set_position_included(resume_id, "pos-northwind", True)
    item = f"/resumes/{resume_id}/highlights/hl-triage-bot"

    assert client.post(f"/resumes/{resume_id}/match").headers["HX-Trigger"] == "suggestions-changed"
    assert client.post(f"/resumes/{resume_id}/suggestions/sk-sql/reject").headers["HX-Trigger"] == "suggestions-changed"
    assert client.post(f"/resumes/{resume_id}/match/reject-all").headers["HX-Trigger"] == "suggestions-changed"
    assert client.post(f"{item}/reword").headers["HX-Trigger"] == "suggestions-changed"
    assert client.post(f"{item}/reword/reject").headers["HX-Trigger"] == "suggestions-changed"


def test_change_flags_show_as_one_collapsible_notice_above_step_one(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    jordan["sections"][0]["positions"][0]["highlights"].pop(1)
    write_record(jordan)

    page = TestClient(create_app(core)).get(f"/resumes/{resume_id}").text

    assert page.count("<details") == 1 and "1 change in your Career Record to review" in page
    assert page.index("<details") < page.index('id="step-1"')
    assert re.search(r"<details[^>]* open[ >]", page)  # open when the page loads


def test_redrawing_the_change_flag_notice_keeps_it_open_or_collapsed_as_the_user_left_it(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    jordan["sections"][0]["positions"][0]["highlights"][0]["text"] = "Cut response time by 45%"
    jordan["sections"][0]["positions"][0]["highlights"].pop(1)
    write_record(jordan)
    client = TestClient(create_app(core))
    page = client.get(f"/resumes/{resume_id}").text
    notice = page[page.index("<details"):].split(">", 1)[0]

    redrawn = client.get(f"/resumes/{resume_id}/changes").text
    accepted = client.post(f"/resumes/{resume_id}/changes/hl-triage-bot/accept").text

    # The notice itself stays on the page; only what's inside it is redrawn, so its open state is the user's.
    assert 'hx-swap="innerHTML"' in notice and f'hx-get="/resumes/{resume_id}/changes"' in notice
    assert "<details" not in redrawn and "2 changes in your Career Record to review" in redrawn
    assert "<details" not in accepted and "1 change in your Career Record to review" in accepted


def test_resumes_list_shows_each_resumes_open_change_flag_count(core, write_record, jordan):
    write_record(jordan)
    acme, general = core.create_resume("Acme"), core.create_resume("General")
    core.set_position_included(acme, "pos-northwind", True)
    jordan["sections"][0]["positions"][0]["highlights"][0]["text"] = "Cut response time by 45%"
    jordan["sections"][0]["positions"][0]["highlights"].pop(1)
    write_record(jordan)

    page = TestClient(create_app(core)).get("/").text

    assert "2 changes to review" in page and page.count("to review") == 1  # General has none


def preview_text(html: str) -> str:
    """The Preview's text as a reader sees it: tags dropped, entities decoded, runs of space collapsed."""
    start = html.index('id="preview"')
    text = re.sub(r"<[^>]+>", " ", html[start:])
    return " ".join(unescape(text).split())


def test_resume_page_shows_a_preview_labelled_approximate_with_the_word_count_above(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)

    page = TestClient(create_app(core)).get(f"/resumes/{resume_id}").text

    assert 'class="preview-col' in page
    assert "Approximate" in page and "the .docx is the real Resume" in page
    assert page.index('id="word-count"') < page.index('id="preview"')
    assert page.index('id="step-7"') < page.index('id="word-count"')  # moved out of the Download step
    assert "Page 1 ends about here" in page
    listener = page[page.index('id="preview"'):].split(">", 1)[0]
    for event in ["resume-changed", "wording-changed", "order-changed"]:
        assert f"{event} from:body" in listener


def test_the_preview_shows_the_lines_of_the_docx_in_the_same_order(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    for position in ["pos-northwind", "pos-degree", "pos-shelf"]:
        core.set_position_included(resume_id, position, True)
    core.set_skill_included(resume_id, "sk-python", True)
    core.set_skill_included(resume_id, "sk-sql", True)
    core.reword_highlight(resume_id, "hl-reports", "Automated the weekly reports with Python")
    docx = Document(io.BytesIO(core.generate_docx(resume_id).content))
    pieces = [part.strip() for p in docx.paragraphs for part in p.text.split("\t") if part.strip()]

    shown = preview_text(TestClient(create_app(core)).get(f"/resumes/{resume_id}/preview").text)

    at = 0
    for piece in pieces:
        found = shown.find(piece, at)
        assert found >= 0, f"{piece!r} is missing from the Preview, or out of order"
        at = found + len(piece)


def test_the_preview_shows_just_the_title_of_a_position_with_no_organization(core, write_record, jordan):
    for section in jordan["sections"]:
        for position in section["positions"]:
            position["organization"] = ""
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.set_position_included(resume_id, "pos-degree", True)

    shown = preview_text(TestClient(create_app(core)).get(f"/resumes/{resume_id}/preview").text)

    assert "Support Engineer 03/21 – Present" in shown and "A.S. Computer Science 2018 – 2020" in shown
    assert " - " not in shown


def test_the_preview_says_when_the_career_record_has_problems(core, write_record, jordan):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    write_record("{ not json")

    preview = TestClient(create_app(core)).get(f"/resumes/{resume_id}/preview")

    assert preview.status_code == 200
    assert 'id="preview"' in preview.text and "Career Record has problems" in preview.text
