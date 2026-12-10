"""Smoke tests: the pages render. Behaviour is tested through the application core."""

from fastapi.testclient import TestClient

from resumebuilder.web import create_app


def test_career_record_page_shows_the_career_record(core, write_record, jordan):
    write_record(jordan)

    page = TestClient(create_app(core)).get("/")

    assert page.status_code == 200
    assert "Jordan Avery" in page.text
    assert "Support Engineer, Northwind Logistics" in page.text
    assert "Mar 2021 – Present" in page.text
    assert "Python, SQL" in page.text


def test_career_record_page_lists_problems(core, write_record):
    write_record("{ not json")

    page = TestClient(create_app(core)).get("/")

    assert page.status_code == 200
    assert "1 problem" in page.text
    assert "isn&#39;t valid JSON" in page.text


def test_first_run_page_explains_the_empty_career_record(core):
    page = TestClient(create_app(core)).get("/")

    assert page.status_code == 200
    assert "Your Career Record is empty" in page.text
