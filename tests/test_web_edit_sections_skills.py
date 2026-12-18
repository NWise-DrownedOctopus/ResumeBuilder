"""Smoke tests for editing Sections, Skill Groups and Skills in place: forms open, save and cancel; moves redraw;
deleting a Section or Skill Group asks first, saying what goes with it."""

import pytest
from fastapi.testclient import TestClient

from resumebuilder.web import create_app


@pytest.fixture
def client(core, write_record, jordan):
    write_record(jordan)
    return TestClient(create_app(core))


EXPERIENCE = "/career-record/section-name-experience"
LANGUAGES = "/career-record/group-sg-languages"
SQL = "/career-record/skill-sk-sql"


def test_sections_skill_groups_and_skills_each_offer_edit_delete_and_moves(client):
    page = client.get("/career-record").text

    for url in (EXPERIENCE, LANGUAGES, SQL):
        assert f'hx-get="{url}/edit"' in page and f'hx-get="{url}/delete"' in page
    assert f'hx-post="{EXPERIENCE}/move"' in page and f'hx-post="{SQL}/move"' in page
    for add in ("new-section", "new-group", "new-skill-sg-languages"):
        assert f'hx-get="/career-record/{add}/edit"' in page


def test_the_first_item_cannot_move_up_and_the_last_cannot_move_down(client):
    page = client.get("/career-record").text

    assert 'aria-label="Move Experience up" disabled' in page
    assert 'aria-label="Move Experience down">' in page
    assert 'aria-label="Move Projects down" disabled' in page


def test_renaming_a_section_opens_its_form_and_saves_in_place(client, core):
    form = client.get(f"{EXPERIENCE}/edit").text
    assert f'hx-post="{EXPERIENCE}"' in form and 'name="name" value="Experience"' in form
    assert f'hx-get="{EXPERIENCE}"' in form  # Cancel

    saved = client.post(EXPERIENCE, data={"name": "Work Experience"})

    assert saved.headers["HX-Retarget"] == "#record-sections"
    assert "Work Experience" in saved.text and "<form" not in saved.text
    assert core.load_career_record().record.sections[0].name == "Work Experience"


def test_cancel_puts_the_section_name_back_as_it_was(client):
    cancelled = client.get(EXPERIENCE).text

    assert "Experience" in cancelled and "<form" not in cancelled


def test_an_empty_name_shows_its_problem_beside_the_field(client, core):
    before = core.career_record_path.read_bytes()

    refused = client.post(SQL, data={"name": ""})

    assert "HX-Retarget" not in refused.headers
    assert 'id="skill-sk-sql-name-problem"' in refused.text
    assert core.career_record_path.read_bytes() == before


def test_a_name_another_section_has_is_refused_with_the_input_kept(client):
    refused = client.post(EXPERIENCE, data={"name": "projects"})

    assert 'value="projects"' in refused.text and "There is already a Section called" in refused.text


def test_adding_a_section_a_skill_group_and_a_skill(client, core):
    section = client.post("/career-record/new-section", data={"name": "Volunteering"})
    assert section.headers["HX-Retarget"] == "#record-sections" and "Volunteering" in section.text

    group = client.post("/career-record/new-group", data={"name": "Tools"})
    assert group.headers["HX-Retarget"] == "#record-skills" and "Tools" in group.text
    [_, tools] = core.load_career_record().record.skill_groups

    skill = client.post(f"/career-record/new-skill-{tools.id}", data={"name": "Git"})
    assert skill.headers["HX-Retarget"] == "#record-skills" and "Git" in skill.text
    assert [s.name for s in core.load_career_record().record.skill_groups[1].skills] == ["Git"]


def test_moving_redraws_the_part_with_the_new_order(client, core):
    moved = client.post(f"{SQL}/move", data={"by": "-1"})

    assert moved.headers["HX-Retarget"] == "#record-skills"
    assert moved.text.index(">SQL<") < moved.text.index(">Python<")
    # SQL is first now, so the focus moves from the disabled Move up to Move down.
    assert 'aria-label="Move SQL down" autofocus' in moved.text
    assert [s.id for s in core.load_career_record().record.skill_groups[0].skills] == ["sk-sql", "sk-python"]


def test_deleting_a_section_says_its_positions_go_too_and_names_the_resumes(client, core):
    acme = core.create_resume("Acme Data Engineer")
    core.set_position_included(acme, "pos-northwind", True)

    confirmation = client.get(f"{EXPERIENCE}/delete").text

    assert 'the Section &#34;Experience&#34;' in confirmation
    assert "Its 1 Position and its 2 Highlights will be deleted with it." in confirmation
    assert f'href="/resumes/{acme}"' in confirmation and "Acme Data Engineer" in confirmation

    deleted = client.post(f"{EXPERIENCE}/delete")

    assert deleted.headers["HX-Retarget"] == "#record-sections" and "Northwind" not in deleted.text
    assert [f.status for f in core.change_flags(acme)] == ["deleted"]


def test_deleting_a_skill_group_says_its_skills_go_too(client, core):
    confirmation = client.get(f"{LANGUAGES}/delete").text

    assert 'the Skill Group &#34;Languages&#34;' in confirmation
    assert "Its 2 Skills will be deleted with it." in confirmation and "No Resume includes it" in confirmation

    deleted = client.post(f"{LANGUAGES}/delete")

    assert deleted.headers["HX-Retarget"] == "#record-skills"
    assert core.load_career_record().record.skill_groups == []


def test_deleting_a_skill_asks_first(client, core):
    assert 'the Skill &#34;SQL&#34;' in client.get(f"{SQL}/delete").text

    client.post(f"{SQL}/delete")

    assert [s.id for s in core.load_career_record().record.skill_groups[0].skills] == ["sk-python"]


def test_unknown_items_are_not_found(client):
    for url in ("/career-record/section-name-volunteering/edit", "/career-record/group-sg-tools/edit",
                "/career-record/skill-sk-go/edit", "/career-record/new-skill-sg-tools/edit"):
        assert client.get(url).status_code == 404
    assert client.post("/career-record/summary/move", data={"by": "1"}).status_code == 404


def test_a_move_keeps_an_open_add_form_open_with_what_was_typed(client):
    moved = client.post(f"{SQL}/move", data={"by": "-1", "open_item": "new-skill-sg-languages", "name": "Go"}).text

    form = moved[moved.index('id="new-skill-sg-languages"'):]
    form = form[:form.index("</form>")]
    assert 'hx-post="/career-record/new-skill-sg-languages"' in form and 'value="Go"' in form
    assert "autofocus" not in form
