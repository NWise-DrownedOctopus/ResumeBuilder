"""Editing the Career Record in place: each edit validates and saves the whole Career Record, or changes nothing."""

import io

import pytest
from docx import Document

from resumebuilder.core import CoreError, InvalidEdit


def docx_paragraphs(content: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(content)).paragraphs if p.text.strip()]


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def test_editing_contact_details_replaces_them(jordan_core):
    jordan_core.edit_contact(
        name="Jordan A. Avery",
        email="jordan@example.org",
        phone="555-0199",
        location="Shelbyville",
        links=[("Portfolio", "https://example.org/jordan"), ("GitHub", "https://github.example.com/javery")],
    )

    contact = jordan_core.load_career_record().record.contact
    assert (contact.name, contact.email, contact.phone, contact.location) == (
        "Jordan A. Avery", "jordan@example.org", "555-0199", "Shelbyville",
    )
    assert [(link.label, link.url) for link in contact.links] == [
        ("Portfolio", "https://example.org/jordan"), ("GitHub", "https://github.example.com/javery"),
    ]


def test_a_link_without_a_url_is_refused_beside_its_field_and_the_file_is_unchanged(jordan_core):
    before = jordan_core.career_record_path.read_bytes()

    with pytest.raises(InvalidEdit) as refused:
        jordan_core.edit_contact(
            name="Jordan Avery",
            links=[("", ""), ("Portfolio", "https://example.com/jordan"), ("GitHub", "  ")],
        )

    # The blank first row is a spare one, so the problem names the third row, as the form shows it.
    assert refused.value.problems == {"links.2.url": "URL must not be empty"}
    assert jordan_core.career_record_path.read_bytes() == before


def test_editing_the_default_summary_replaces_it(jordan_core):
    jordan_core.edit_summary("  Support engineer who turns repeated chores into tools.  ")

    assert jordan_core.load_career_record().record.summary == "Support engineer who turns repeated chores into tools."


def test_new_resumes_start_from_the_edited_summary_and_existing_ones_keep_their_own(jordan_core):
    existing = jordan_core.create_resume("Acme")

    jordan_core.edit_summary("Support engineer who turns repeated chores into tools.")
    new = jordan_core.create_resume("Contoso")

    assert jordan_core.load_resume(existing).resume.summary == "Support engineer who automates the boring parts."
    assert jordan_core.load_resume(new).resume.summary == "Support engineer who turns repeated chores into tools."


def test_editing_is_refused_while_the_career_record_file_has_problems(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["start"] = "March 2021"
    path = write_record(jordan)
    before = path.read_bytes()

    with pytest.raises(CoreError, match="Fix them first"):
        core.edit_summary("A new Summary")
    with pytest.raises(CoreError, match="Fix them first"):
        core.edit_contact(name="Jordan Avery")

    assert path.read_bytes() == before


def test_every_resume_picks_up_the_edited_contact_details(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    jordan_core.edit_contact(name="Jordan Avery", email="jordan@example.org", links=[("", "https://example.org/jordan")])

    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)
    assert paragraphs[:2] == ["Jordan Avery", "jordan@example.org | example.org/jordan"]
