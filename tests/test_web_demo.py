"""The demo over HTTP: separate visitors, expiry, limits, and what the server refuses."""

import io
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
import uvicorn
from docx import Document
from fastapi.testclient import TestClient

from demo_folders import folders
from resumebuilder.config import DATA_DIR_VARIABLE, DEMO_VARIABLE, ENV_FILE
from resumebuilder.demo_web import COOKIE, MAX_REQUEST_BYTES, create_demo_app
from resumebuilder.web import create_app

RESUME = "/resumes/tidewater-junior-data-engineer"
SUMMARY = "/career-record/summary"
HTMX = {"HX-Request": "true"}
NOTE = "fresh copy"
SAMPLE_TAG = '<span class="tag">Sample</span>'


@pytest.fixture
def visitor(copies):
    """Makes a new visitor: a browser with its own cookies. They all visit the same demo."""
    app = create_demo_app(copies)
    return lambda **options: TestClient(app, **options)


def test_a_new_visitor_lands_on_the_resumes_list_with_the_sample_resume_and_the_banner(visitor):
    page = visitor().get("/", follow_redirects=False)

    assert page.status_code == 200
    assert "Tidewater junior data engineer" in page.text
    banner = re.search(r'<aside class="demo-banner".*?</aside>', page.text, re.S).group()
    assert "invented" in banner and "sample" in banner and "temporary" in banner
    assert "https://github.com/NWise-DrownedOctopus/ResumeBuilder" in banner
    assert "Start over" in banner
    assert NOTE not in page.text


def test_every_page_has_the_banner_in_demo_mode_and_none_has_it_otherwise(visitor, core, write_record, jordan):
    write_record(jordan)
    core.create_resume("Tidewater junior data engineer")

    def pages(client):
        paths = ("/", "/career-record", RESUME, "/resumes/none")
        return [client.get(path) for path in paths] + [client.post(f"{RESUME}/delete")]

    for page in pages(visitor()):
        assert "demo-banner" in page.text, page.url
    for page in pages(TestClient(create_app(core))):
        assert "demo" not in page.text.lower(), page.url
        assert "set-cookie" not in page.headers


def test_two_visitors_do_not_see_each_others_edits(visitor):
    one, two = visitor(), visitor()
    one.get("/"), two.get("/")

    one.post(SUMMARY, data={"summary": "Written by visitor one."})
    two.post(SUMMARY, data={"summary": "Written by visitor two."})
    one.post(f"{RESUME}/delete", data={"confirmed": "yes"})

    first, second = one.get("/career-record").text, two.get("/career-record").text
    assert "Written by visitor one." in first and "Written by visitor two." not in first
    assert "Written by visitor two." in second and "Written by visitor one." not in second
    assert "Tidewater" not in one.get("/").text and "Tidewater" in two.get("/").text


def test_visitors_at_the_same_moment_each_get_their_own_copy(visitor):
    names = ["Ash", "Birch", "Cedar"]

    def edit_and_read(name):
        client = visitor()
        client.get("/")
        for n in range(5):
            client.post(SUMMARY, data={"summary": f"{name} {n}"})
        return client.get("/career-record").text

    with ThreadPoolExecutor(len(names)) as threads:
        pages = list(threads.map(edit_and_read, names))

    for name, page in zip(names, pages):
        assert f"{name} 4" in page and not any(f"{other} " in page for other in names if other != name)


def test_a_visitor_tailors_previews_and_downloads_the_sample_resume(visitor):
    client = visitor()
    client.get("/")

    client.post(f"{RESUME}/highlights/hl-triage", data={"included": "true"})

    assert "sorts and routes new tickets" in client.get(f"{RESUME}/preview").text
    document = Document(io.BytesIO(client.get(f"{RESUME}/docx").content))
    assert any("sorts and routes new tickets" in p.text for p in document.paragraphs)


@pytest.mark.parametrize("by_htmx", [True, False])
def test_start_over_restores_the_sample_data_for_that_visitor_only(visitor, copies, by_htmx):
    one, two = visitor(), visitor()
    one.get("/"), two.get("/")
    one.post(SUMMARY, data={"summary": "Written by visitor one."})
    two.post(SUMMARY, data={"summary": "Written by visitor two."})

    reply = one.post("/demo/start-over", headers=HTMX if by_htmx else {}, follow_redirects=False)

    assert (reply.headers["hx-redirect"] if by_htmx else reply.headers["location"]) == "/"
    assert "Written by visitor one." not in one.get("/career-record").text
    assert "Written by visitor two." in two.get("/career-record").text
    assert folders(copies) == 2
    assert NOTE not in one.get("/").text  # they asked for it, so there is nothing to explain


def test_a_visitor_whose_copy_expired_gets_a_fresh_one_and_a_note_once(visitor, clock):
    client = visitor()
    client.post("/resumes", data={"name": "Mine"})
    clock.now += 2 * 60 * 60

    page = client.get("/resumes/mine")

    assert page.status_code == 200 and page.url.path == "/"
    assert NOTE in page.text and "Tidewater" in page.text
    assert NOTE not in client.get("/").text


def test_an_in_page_update_after_expiry_reloads_the_app_with_the_note(visitor, clock, copies):
    client = visitor()
    client.get(RESUME)
    clock.now += 2 * 60 * 60

    reply = client.post(f"{RESUME}/summary", data={"summary": "Too late"}, headers=HTMX)

    assert reply.status_code == 200 and reply.headers["hx-redirect"] == "/"
    assert NOTE in client.get("/").text
    assert "Too late" not in client.get(RESUME).text
    assert folders(copies) == 1


def test_a_visitor_whose_copy_made_way_at_the_cap_gets_a_fresh_one(visitor, copies):
    first = visitor()
    first.get("/")
    for _ in range(3):
        visitor().get("/")

    page = first.get("/career-record")

    assert page.status_code == 200 and NOTE in page.text
    assert folders(copies) == 3


@pytest.mark.parametrize("cookie", ["..", "../../data", "%2e%2e%2f", "/etc", "C:\\Windows", '"', "x" * 5000, "a; b=c", "\xff"])
def test_a_made_up_cookie_only_ever_gets_a_fresh_copy(visitor, copies, cookie):
    client = visitor()

    reply = client.get(
        "/career-record", headers={"Cookie": f"{COOKIE}={cookie}".encode("latin-1")}, follow_redirects=False
    )

    assert reply.status_code == 303 and reply.headers["location"] == "/"
    assert re.search(rf"{COOKIE}=[0-9a-f]{{64}};", reply.headers["set-cookie"])
    assert folders(copies) == 1


def test_the_cookie_is_kept_from_scripts_and_other_sites_and_secure_over_https(visitor):
    plain = visitor().get("/").headers["set-cookie"].lower()
    https = visitor(base_url="https://testserver").get("/").headers["set-cookie"].lower()

    for cookie in (plain, https):
        assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "secure" not in plain and "secure" in https


def test_static_files_health_checks_and_unknown_addresses_make_no_copies(visitor, copies):
    client = visitor()

    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/healthz").status_code == 200
    assert client.get("/wp-login.php").status_code == 404
    for path in ("/", "/career-record"):  # uptime checks and link previews often ask only for the headers
        assert client.head(path).status_code == 200

    assert folders(copies) == 0
    assert not client.cookies


def test_every_demo_response_asks_search_engines_not_to_index_it(visitor):
    client = visitor()
    replies = [client.get(path) for path in ("/", "/career-record", f"{RESUME}/docx", "/static/css/app.css", "/none")]
    replies += [client.head("/"), client.get("/interview"), client.post("/demo/start-over", follow_redirects=False)]
    replies.append(client.post(SUMMARY, data={"summary": "x" * MAX_REQUEST_BYTES}))

    assert [reply.status_code for reply in replies] == [200, 200, 200, 200, 404, 200, 403, 303, 413]
    for reply in replies:
        assert reply.headers["x-robots-tag"] == "noindex", reply.url


def test_even_a_crash_in_the_demo_asks_search_engines_not_to_index_it(copies):
    app = create_demo_app(copies)

    @app.get("/broken")
    def broken():
        raise RuntimeError("broken")

    reply = TestClient(app, raise_server_exceptions=False).get("/broken")

    assert reply.status_code == 500
    assert reply.headers["x-robots-tag"] == "noindex"


def test_the_normal_app_says_nothing_to_search_engines(core):
    assert "x-robots-tag" not in TestClient(create_app(core)).get("/").headers


def test_a_health_check_clears_out_expired_copies(visitor, copies, clock):
    visitor().get("/")
    clock.now += 2 * 60 * 60

    visitor().get("/healthz")

    assert folders(copies) == 0


def test_an_oversized_request_is_refused_and_changes_nothing(visitor):
    client = visitor()
    client.get("/")
    before = client.get("/career-record").text

    page = client.post("/resumes", data={"name": "Big", "job_posting": "x" * MAX_REQUEST_BYTES})
    in_page = client.post(SUMMARY, data={"summary": "x" * MAX_REQUEST_BYTES}, headers=HTMX)

    def in_pieces():  # sent without saying how long it is
        yield b"summary="
        for _ in range(20):
            yield b"x" * (MAX_REQUEST_BYTES // 10)

    streamed = client.post(
        SUMMARY, content=in_pieces(), headers={"Content-Type": "application/x-www-form-urlencoded"}
    )

    assert [page.status_code, in_page.status_code, streamed.status_code] == [413, 413, 413]
    assert "too large" in page.text and "demo-banner" in page.text
    # In a page, the reason shows in the banner, and the form keeps what was typed.
    assert in_page.headers["hx-retarget"] == "#demo-notice" and "too large" in in_page.text
    assert client.get("/career-record").text == before


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/import"), ("POST", "/import/file"), ("GET", "/interview"), ("POST", "/interview/start"),
        ("POST", "/interview/answer"), ("POST", "/interview/approve"), ("POST", "/interview/reject"),
        ("POST", "/interview/retry"), ("POST", "/interview/end"),
        # Other spellings the app's routes would accept.
        ("POST", "/import%0A"), ("POST", "/%69mport"), ("GET", "/interview%0A"), ("POST", "/import/file%0A"),
        ("PUT", "/import"), ("GET", "/import/file"), ("POST", "/import/accept%0A"),
    ],
)
def test_a_visitors_own_resume_and_the_career_interview_are_refused_by_the_server(visitor, copies, method, path):
    client = visitor()

    page = client.request(method, path, data={"text": "My real resume"} if method == "POST" else None)

    assert page.status_code == 403
    assert re.search(r'aria-current="page">Career Record', page.text)
    assert "demo" in page.text and "My real resume" not in page.text
    assert folders(copies) == 0


def test_the_career_record_page_offers_a_sample_import_and_explains_the_interview(visitor):
    client = visitor()

    page = client.get("/career-record").text

    assert 'action="/import' not in page and "/interview/start" not in page
    assert "Try a sample import" in page and 'action="/demo/sample-import"' in page
    assert "Career Interview" in page
    assert "copy-" not in page  # the server's folder is nobody's business


def test_match_and_reword_give_answers_labelled_as_samples(visitor):
    client = visitor()

    match = client.post(f"{RESUME}/match").text
    reworded = client.post(f"{RESUME}/highlights/hl-reports/reword").text

    assert "PostgreSQL" in match and SAMPLE_TAG in match
    assert "Reword suggests" in reworded and SAMPLE_TAG in reworded


def test_match_and_reword_say_so_when_the_text_has_changed(visitor):
    client = visitor()
    client.post(f"{RESUME}/highlights/hl-reports/wording", data={"text": "My own words"})
    reworded = client.post(f"{RESUME}/highlights/hl-reports/reword").text
    client.post(f"{RESUME}/job-posting", data={"job_posting": "Pastry chef"})
    match = client.post(f"{RESUME}/match").text

    for page in (reworded, match):
        assert re.search(r'class="ai-error".*?The demo only has sample answers for the original text', page, re.S)
        assert SAMPLE_TAG not in page


def test_a_sample_import_is_reviewed_then_added_to_that_visitors_copy_only(visitor):
    one, two = visitor(), visitor()

    review = one.post("/demo/sample-import")

    assert review.url.path == "/import" and "Computer Club Helper" in review.text
    assert SAMPLE_TAG in review.text
    assert "September 2021 to June 2022" in review.text  # the text it came from, to check it against
    page = one.get("/career-record").text
    assert "Review it" in page and "Try a sample import" not in page and "Computer Club Helper" not in page

    accepted = one.post("/import/accept")

    assert accepted.url.path == "/career-record" and "Computer Club Helper" in accepted.text
    assert "Support Engineer" in accepted.text
    assert "Computer Club Helper" not in two.get("/career-record").text


def test_a_sample_import_can_be_discarded(visitor):
    client = visitor()
    client.post("/demo/sample-import")

    page = client.post("/import/discard")

    assert page.url.path == "/career-record"
    assert "Computer Club Helper" not in page.text and "Try a sample import" in page.text


def test_outside_the_demo_there_is_no_sample_import(core, write_record, jordan):
    write_record(jordan)
    client = TestClient(create_app(core))

    assert client.post("/demo/sample-import").status_code == 404
    assert SAMPLE_TAG not in client.get("/career-record").text


def test_starting_in_demo_mode_never_opens_the_real_data_folder_or_the_env_file(tmp_path, monkeypatch, write_record, data_dir):
    write_record({"contact": {"name": "Real Person"}, "sections": []})
    default_home = tmp_path / "home"
    monkeypatch.setenv("USERPROFILE", str(default_home))
    monkeypatch.setenv("HOME", str(default_home))
    monkeypatch.setenv(DATA_DIR_VARIABLE, str(data_dir))
    monkeypatch.setenv(DEMO_VARIABLE, "1")
    opened: list[str] = []
    watching = True

    def watch(event, args):  # an audit hook can't be removed, only told to stop
        if watching and event in ("open", "os.listdir", "os.scandir", "os.mkdir") and args and args[0] is not None:
            opened.append(str(args[0]))

    pages = []

    def visit(app, **options):
        client = TestClient(app)
        pages.extend([client.get("/"), client.get("/career-record"), client.get(RESUME), client.get(f"{RESUME}/docx")])
        pages.append(client.post(f"{RESUME}/match"))
        pages.append(client.post("/import", data={"text": "Python"}))
        pages.append(client.post(f"{RESUME}/highlights/hl-reports/reword"))
        pages.append(client.post("/demo/sample-import"))

    monkeypatch.setattr(uvicorn, "run", visit)
    from resumebuilder.__main__ import main

    sys.addaudithook(watch)
    try:
        main()
    finally:
        watching = False

    assert [page.status_code for page in pages] == [200, 200, 200, 200, 200, 403, 200, 200]
    assert any("jordan-avery.json" in path for path in opened)  # the hook does see files being opened
    private = [path for path in opened if str(data_dir) in path or str(default_home) in path or path == str(ENV_FILE)]
    assert private == []
    assert "Real Person" not in "".join(page.text for page in pages)


@pytest.fixture
def started(tmp_path, monkeypatch):
    """Starts the app with these settings; gives the server settings it chose, without serving."""
    for name in ("RENDER", "PORT", "WEB_CONCURRENCY", "FORWARDED_ALLOW_IPS", DEMO_VARIABLE):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(DATA_DIR_VARIABLE, str(tmp_path / "data"))

    def start(**env) -> uvicorn.Config:
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        chosen = []
        monkeypatch.setattr(uvicorn, "run", lambda app, **options: chosen.append(uvicorn.Config(app, **options)))
        from resumebuilder.__main__ import main

        main()
        [config] = chosen
        return config

    return start


ON_RENDER = {"RENDER": "true", DEMO_VARIABLE: "1"}


@pytest.mark.parametrize("env", [{}, {DEMO_VARIABLE: "1"}, {DEMO_VARIABLE: "1", "PORT": "9000"}, {"RENDER": "true"}])
def test_the_app_listens_only_on_this_computer_unless_it_is_the_demo_on_render(started, env):
    config = started(**env)

    assert (config.host, config.port) == ("127.0.0.1", 8000)


@pytest.mark.parametrize(("env", "port"), [({}, 10000), ({"PORT": "12345"}, 12345)])
def test_on_render_the_demo_listens_where_render_expects(started, env, port):
    config = started(**ON_RENDER, **env)

    assert (config.host, config.port) == ("0.0.0.0", port)


def test_on_render_the_demo_is_one_process_whatever_the_host_suggests(started):
    # The copies are known only to one process. uvicorn takes WEB_CONCURRENCY, which Render sets, as a default.
    assert started(**ON_RENDER, WEB_CONCURRENCY="4").workers == 1


def test_on_render_the_cookie_is_secure_though_render_passes_requests_on_over_http(started):
    config = started(**ON_RENDER)
    config.load()

    # The middleware uvicorn wraps the app in reads the header, from a proxy at any address.
    reply = TestClient(config.loaded_app, client=("10.1.2.3", 5000)).get("/", headers={"X-Forwarded-Proto": "https"})

    assert "secure" in reply.headers["set-cookie"].lower()
