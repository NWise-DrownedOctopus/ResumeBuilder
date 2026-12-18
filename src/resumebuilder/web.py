"""The web layer: translates HTTP into application-core calls and renders the results."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from .core import CoreError, InvalidDraft, InvalidEdit, ResumeBuilder
from .career_record import CareerRecord, sort_newest_first
from .formatting import page_date_range, position_name
from .hyperlinks import web_address

PACKAGE_DIR = Path(__file__).parent

# The two areas' pages. The home page is the Resumes list.
CAREER_RECORD_URL, RESUMES_URL = "/career-record", "/"


def create_app(core: ResumeBuilder) -> FastAPI:
    app = FastAPI(title="ResumeBuilder")
    # The stylesheet, htmx and the bundled fonts, with their licences: pages load nothing from elsewhere.
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")
    templates.env.globals["static_url"] = _static_url
    templates.env.filters["dates"] = lambda position: page_date_range(position.start, position.end)
    templates.env.filters["position_name"] = position_name
    templates.env.filters["web_address"] = web_address
    templates.env.filters["newest_first"] = _newest_first
    templates.env.globals["form_state"] = _form_state

    def career_record_page(
        request: Request,
        error: str | None = None,
        status_code: int = 200,
        import_text: str = "",
        import_problems: list[str] | None = None,
    ):
        """import_text and import_problems: a failed Import's pasted text, kept for another try, and why."""
        return templates.TemplateResponse(
            request,
            "career_record.html",
            {
                "result": core.load_career_record(),
                "path": core.career_record_path,
                "has_draft": core.import_draft_path.exists(),
                "interview_in_progress": core.interview_path.exists(),
                "error": error,
                "import_text": import_text,
                "import_problems": import_problems or [],
            },
            status_code=status_code,
        )

    def resumes_page(request: Request, error: str | None = None, status_code: int = 200):
        return templates.TemplateResponse(
            request,
            "resumes.html",
            {"resumes": core.list_resumes(), "flag_counts": core.open_change_flag_counts(), "error": error},
            status_code=status_code,
        )

    def resume_page(request: Request, resume_id: str, error: str | None = None, status_code: int = 200):
        return templates.TemplateResponse(
            request,
            "resume.html",
            {**_resume_context(core, resume_id), "error": error},
            status_code=status_code,
        )

    def picker(request: Request, resume_id: str, error: str | None = None):
        return partial(request, "_picker.html", resume_id, error)

    def partial(request: Request, template: str, resume_id: str, error: str | None = None):
        return templates.TemplateResponse(request, template, {**_resume_context(core, resume_id), "error": error})

    @app.get(RESUMES_URL, response_class=HTMLResponse)
    def home(request: Request):
        # A first-time user starts by building the Career Record every Resume is drawn from.
        if core.is_first_time():
            return RedirectResponse(CAREER_RECORD_URL, status_code=303)
        return resumes_page(request)

    @app.get(CAREER_RECORD_URL, response_class=HTMLResponse)
    def show_career_record(request: Request):
        return career_record_page(request)

    # --- Editing the Career Record in place (see templates/_edit_in_place.html) ---

    def found_record_item(record: CareerRecord, key: str) -> RecordItem:
        item = _find_record_item(record, key)
        if item is None:
            raise HTTPException(status_code=404)
        return item

    def record_item(
        request: Request,
        key: str,
        editing: bool = False,
        values: dict | None = None,
        problems: dict[str, str] | None = None,
        error: str | None = None,
        open_item: str = "",
    ):
        """One editable Career Record item, read-only or as its edit form.

        values: what the form shows; by default the item as saved. open_item: the key of the form already
        open, if any; it comes back read-only as an out-of-band swap, so only one form is ever open.
        """
        record = editable_record(key)
        if not isinstance(record, CareerRecord):
            return record
        item = found_record_item(record, key)
        context = {"record": record, "editable": True, "editing": editing, "problems": problems or {},
                   "error": error, "focus_edit": not editing, **item.context}
        if editing:
            context["values"] = values if values is not None else item.values(record)
        html = templates.get_template(item.template).render(context)
        return HTMLResponse(html + closed_item(record, key, open_item))

    def closed_item(record: CareerRecord, key: str, open_item: str) -> str:
        """The item whose form (or delete confirmation) was open, read-only, to swap out of band; or nothing."""
        other = _find_record_item(record, open_item) if open_item and open_item != key else None
        if other is None:
            return ""
        return templates.get_template(other.template).render(
            {"record": record, "editable": True, "oob": True, **other.context}
        )

    def editable_record(key: str) -> CareerRecord | HTMLResponse:
        """The Career Record, or, if its file has problems, the banner to show in place of the item."""
        result = core.load_career_record()
        if result.ok:
            return result.record
        return HTMLResponse(
            f'<p class="banner" id="{key}" role="alert">Your Career Record has problems, so it can\'t be '
            "edited. Reload the page to see them.</p>"
        )

    def redrawn(request: Request, element_id: str, focus: str = "", reopen: OpenForm | None = None):
        """Redraw a whole part of the Career Record page in place of the item, after an edit that moves items
        around (Positions re-sort, move between Sections, or go). focus: the key of the item whose Edit button
        takes the keyboard focus. reopen: a form open in that part, drawn open again as the user left it."""
        record = editable_record(element_id)
        if not isinstance(record, CareerRecord):
            return record
        html = templates.get_template(REDRAWN_PARTS[element_id]).render(
            {"record": record, "editable": True, "focus": focus, "reopen": reopen}
        )
        return HTMLResponse(html, headers={"HX-Retarget": f"#{element_id}", "HX-Reswap": "outerHTML"})

    def save_record_item(request: Request, key: str, values: dict, edit: Callable[[], str | None]):
        """Make one edit; show the item read-only, or its form again with the problems and the input kept.

        edit may return the key of the item to show afterwards, when that isn't key (a newly added item). An
        item that redraws a part of the page shows that part instead, with the item's Edit button focused.
        """
        record = editable_record(key)
        if not isinstance(record, CareerRecord):
            return record
        item = found_record_item(record, key)
        try:
            shown = edit() or key
        except InvalidEdit as exc:
            return record_item(request, key, editing=True, values=values, problems=exc.problems, error=str(exc))
        except CoreError as exc:
            return record_item(request, key, editing=True, values=values, error=str(exc))
        if item.redraws:
            return redrawn(request, item.redraws, focus=shown)
        return record_item(request, shown)

    @app.get(CAREER_RECORD_URL + "/{key}", response_class=HTMLResponse)
    def show_record_item(request: Request, key: str):
        """An item read-only, as saved: what Cancel shows."""
        return record_item(request, key)

    @app.get(CAREER_RECORD_URL + "/{key}/edit", response_class=HTMLResponse)
    def edit_record_item(request: Request, key: str, open_item: str = ""):
        return record_item(request, key, editing=True, open_item=open_item)

    def delete_confirmation(request: Request, key: str, error: str | None = None, open_item: str = ""):
        """Asks in place before deleting an item, naming the Resumes that include it (or anything in it)."""
        record = editable_record(key)
        if not isinstance(record, CareerRecord):
            return record
        item = found_record_item(record, key)
        if item.deletable is None:
            raise HTTPException(status_code=404)
        html = templates.get_template("_record_delete.html").render({
            "key": key,
            "url": f"{CAREER_RECORD_URL}/{key}",
            "deletable": item.deletable,
            "resumes": core.resumes_including(item.deletable.item_id),
            "error": error,
        })
        return HTMLResponse(html + closed_item(record, key, open_item))

    @app.get(CAREER_RECORD_URL + "/{key}/delete", response_class=HTMLResponse)
    def confirm_delete_record_item(request: Request, key: str, open_item: str = ""):
        return delete_confirmation(request, key, open_item=open_item)

    @app.post(CAREER_RECORD_URL + "/{key}/delete", response_class=HTMLResponse)
    def delete_record_item(request: Request, key: str):
        record = editable_record(key)
        if not isinstance(record, CareerRecord):
            return record
        item = found_record_item(record, key)
        if item.deletable is None:
            raise HTTPException(status_code=404)
        try:
            item.deletable.delete(core)
        except CoreError as exc:
            return delete_confirmation(request, key, error=str(exc))
        return redrawn(request, item.redraws) if item.redraws else HTMLResponse("")

    @app.post(CAREER_RECORD_URL + "/{key}/move", response_class=HTMLResponse)
    def move_record_item(
        request: Request, key: str, by: int = Form(...), open_item: str = Form(""), confirming: str = Form(""),
        typed: dict = Depends(_open_form),
    ):
        """Move an item up (by=-1) or down (by=1) among its siblings, then redraw the part of the page it is in,
        with the focus kept on the button pressed (focus is the item's key ~ "/up" or "/down").

        A move button sends the open form, if any (open_item and its fields as typed): if it is in the part
        redrawn, it is drawn open again with what was typed. An open delete confirmation is just closed.
        """
        record = editable_record(key)
        if not isinstance(record, CareerRecord):
            return record
        item = found_record_item(record, key)
        if item.move is None:
            raise HTTPException(status_code=404)
        other = _find_record_item(record, open_item) if open_item and not confirming else None
        reopen = None
        if other is not None and other.redraws == item.redraws:
            reopen = OpenForm(open_item, {name: typed[name] for name in other.values(record)})
        item.move(core, by)
        return redrawn(request, item.redraws, focus=f"{key}/{'up' if by < 0 else 'down'}", reopen=reopen)

    def save_name(request: Request, key: str, name: str, edit: Callable[[], str | None]):
        return save_record_item(request, key, {"name": name}, edit)

    @app.post(CAREER_RECORD_URL + "/section-name-{section_id}", response_class=HTMLResponse)
    def rename_section(request: Request, section_id: str, name: str = Form("")):
        return save_name(request, f"section-name-{section_id}", name, lambda: core.rename_section(section_id, name))

    @app.post(CAREER_RECORD_URL + "/new-section", response_class=HTMLResponse)
    def add_section(request: Request, name: str = Form("")):
        return save_name(request, "new-section", name, lambda: "section-name-" + core.add_section(name))

    @app.post(CAREER_RECORD_URL + "/group-{group_id}", response_class=HTMLResponse)
    def rename_skill_group(request: Request, group_id: str, name: str = Form("")):
        return save_name(request, f"group-{group_id}", name, lambda: core.rename_skill_group(group_id, name))

    @app.post(CAREER_RECORD_URL + "/new-group", response_class=HTMLResponse)
    def add_skill_group(request: Request, name: str = Form("")):
        return save_name(request, "new-group", name, lambda: "group-" + core.add_skill_group(name))

    @app.post(CAREER_RECORD_URL + "/skill-{skill_id}", response_class=HTMLResponse)
    def rename_skill(request: Request, skill_id: str, name: str = Form("")):
        return save_name(request, f"skill-{skill_id}", name, lambda: core.rename_skill(skill_id, name))

    @app.post(CAREER_RECORD_URL + "/new-skill-{group_id}", response_class=HTMLResponse)
    def add_skill(request: Request, group_id: str, name: str = Form("")):
        return save_name(request, f"new-skill-{group_id}", name, lambda: "skill-" + core.add_skill(group_id, name))

    @app.post(f"{CAREER_RECORD_URL}/contact", response_class=HTMLResponse)
    def save_contact(
        request: Request,
        name: str = Form(""),
        email: str = Form(""),
        phone: str = Form(""),
        location: str = Form(""),
        link_label: list[str] = Form([]),
        link_url: list[str] = Form([]),
    ):
        links = list(zip(link_label, link_url))
        values = {"name": name, "email": email, "phone": phone, "location": location, "links": links}
        return save_record_item(request, "contact", values, lambda: core.edit_contact(**values))

    @app.post(f"{CAREER_RECORD_URL}/summary", response_class=HTMLResponse)
    def save_summary_default(request: Request, summary: str = Form("")):
        return save_record_item(request, "summary", {"summary": summary}, lambda: core.edit_summary(summary))

    @app.post(CAREER_RECORD_URL + "/position-{position_id}", response_class=HTMLResponse)
    def save_position(request: Request, position_id: str, details: dict = Depends(_position_form)):
        def edit():
            core.edit_position(position_id, **details)

        return save_record_item(request, f"position-{position_id}", details, edit)

    @app.post(CAREER_RECORD_URL + "/new-position-{to_section}", response_class=HTMLResponse)
    def add_position(request: Request, to_section: str, details: dict = Depends(_position_form)):
        details = {name: value for name, value in details.items() if name != "section_id"}
        return save_record_item(
            request, f"new-position-{to_section}", details,
            lambda: "position-" + core.add_position(to_section, **details),
        )

    @app.post(CAREER_RECORD_URL + "/highlight-{highlight_id}", response_class=HTMLResponse)
    def save_highlight(request: Request, highlight_id: str, text: str = Form("")):
        return save_record_item(request, f"highlight-{highlight_id}", {"text": text},
                                lambda: core.edit_highlight(highlight_id, text))

    @app.post(CAREER_RECORD_URL + "/new-highlight-{position_id}", response_class=HTMLResponse)
    def add_highlight(request: Request, position_id: str, text: str = Form("")):
        return save_record_item(request, f"new-highlight-{position_id}", {"text": text},
                                lambda: "highlight-" + core.add_highlight(position_id, text))

    @app.post("/import")
    def import_text(request: Request, text: str = Form("")):
        # On failure, keep the pasted text, so the user can correct it and import again.
        try:
            core.import_text(text)
        except InvalidDraft as exc:
            return career_record_page(
                request, error=str(exc), status_code=_refused(request), import_text=text, import_problems=exc.problems
            )
        except CoreError as exc:
            return career_record_page(request, error=str(exc), status_code=_refused(request), import_text=text)
        return _go_to(request, "/import")

    @app.post("/import/file")
    def import_file(request: Request, file: UploadFile | None = File(None)):
        # Plain def, like the other routes, so the slow AI call runs off the event loop. The file is passed
        # on as bytes and never saved; only a large one is spooled to a temporary file, which is deleted after.
        filename, data = "", b""
        if file is not None:
            filename, data = file.filename or "", file.file.read()
        try:
            core.import_file(filename, data)
        except InvalidDraft as exc:
            # The file's text goes in the paste box, so the user can add what's missing and import it.
            return career_record_page(
                request, error=str(exc), status_code=_refused(request), import_text=exc.text,
                import_problems=exc.problems,
            )
        except CoreError as exc:
            return career_record_page(request, error=str(exc), status_code=_refused(request))
        return _go_to(request, "/import")

    @app.get("/import", response_class=HTMLResponse)
    def show_import_draft(request: Request):
        return import_draft_page(request)

    def import_draft_page(request: Request, error: str | None = None, status_code: int = 200):
        try:
            draft = core.load_import_draft()
        except CoreError as exc:
            draft, error, status_code = None, str(exc), 400
        if draft is None and error is None:
            return RedirectResponse(CAREER_RECORD_URL, status_code=303)
        return templates.TemplateResponse(
            request, "import_draft.html", {"record": draft, "error": error}, status_code=status_code
        )

    @app.post("/import/accept")
    def accept_import(request: Request):
        try:
            core.accept_import()
        except CoreError as exc:
            return import_draft_page(request, error=str(exc), status_code=400)
        return RedirectResponse(CAREER_RECORD_URL, status_code=303)

    @app.post("/import/discard")
    def discard_import():
        core.discard_import()
        return RedirectResponse(CAREER_RECORD_URL, status_code=303)

    def interview_page(request: Request, error: str | None = None, status_code: int = 200, answer: str = ""):
        """answer: what the user typed, kept for another try when it wasn't taken."""
        try:
            interview = core.load_interview()
        except CoreError as exc:
            interview, error, status_code = None, str(exc), 400
        if interview is None and error is None:
            return RedirectResponse(CAREER_RECORD_URL, status_code=303)
        return templates.TemplateResponse(
            request,
            "interview.html",
            {"interview": interview, "error": error, "answer": answer},
            status_code=status_code,
        )

    def interview_step(request: Request, step, answer: str = ""):
        """Take one step of the Career Interview, then show it; on failure, show why on the interview page."""
        try:
            step()
        except CoreError as exc:
            if core.interview_path.exists():
                return interview_page(request, error=str(exc), status_code=400, answer=answer)
            return career_record_page(request, error=str(exc), status_code=400)
        return RedirectResponse("/interview", status_code=303)

    @app.get("/interview", response_class=HTMLResponse)
    def show_interview(request: Request):
        return interview_page(request)

    @app.post("/interview/start")
    def start_interview(
        request: Request, section: str = Form(""), new_section: str = Form(""), new_position: str = Form("")
    ):
        """With no Section chosen, the interview covers the whole Career Record; a new Section's name wins."""
        aim = new_section.strip() or section.strip() or None
        return interview_step(request, lambda: core.start_interview(section=aim, new_position=bool(new_position)))

    @app.post("/interview/answer")
    def answer_interview(request: Request, text: str = Form("")):
        # An answer the AI failed to reply to is already in the conversation; one that was refused stays in the box.
        try:
            core.answer_interview(text)
        except CoreError as exc:
            try:
                interview = core.load_interview()
            except CoreError:
                interview = None
            saved = interview is not None and interview.last_answer == text.strip()
            return interview_page(request, error=str(exc), status_code=400, answer="" if saved else text)
        return RedirectResponse("/interview", status_code=303)

    @app.post("/interview/approve")
    def approve_proposal(request: Request):
        return interview_step(request, core.approve_proposal)

    @app.post("/interview/reject")
    def reject_proposal(request: Request, what_to_change: str = Form("")):
        return interview_step(request, lambda: core.reject_proposal(what_to_change))

    @app.post("/interview/retry")
    def retry_interview(request: Request):
        return interview_step(request, core.retry_interview)

    @app.post("/interview/end")
    def end_interview():
        core.end_interview()
        return RedirectResponse(CAREER_RECORD_URL, status_code=303)

    @app.post("/resumes")
    def create_resume(request: Request, name: str = Form(""), job_posting: str = Form("")):
        try:
            resume_id = core.create_resume(name, job_posting)
        except CoreError as exc:
            return resumes_page(request, error=str(exc), status_code=400)
        return RedirectResponse(f"/resumes/{resume_id}", status_code=303)

    @app.post("/resumes/{resume_id}/duplicate")
    def duplicate_resume(request: Request, resume_id: str):
        try:
            copy_id = core.duplicate_resume(resume_id)
        except CoreError as exc:
            return resumes_page(request, error=str(exc), status_code=400)
        return RedirectResponse(f"/resumes/{copy_id}", status_code=303)

    @app.post("/resumes/{resume_id}/delete")
    def delete_resume(request: Request, resume_id: str, confirmed: str = Form("")):
        listed = next((r for r in core.list_resumes() if r.id == resume_id), None)
        if listed is not None and confirmed != "yes":
            return templates.TemplateResponse(request, "confirm_delete.html", {"r": listed})
        try:
            core.delete_resume(resume_id)
        except CoreError as exc:
            return resumes_page(request, error=str(exc), status_code=404)
        return RedirectResponse(RESUMES_URL, status_code=303)

    @app.get("/resumes/{resume_id}", response_class=HTMLResponse)
    def show_resume(request: Request, resume_id: str):
        try:
            return resume_page(request, resume_id)
        except CoreError as exc:
            return resumes_page(request, error=str(exc), status_code=404)

    @app.post("/resumes/{resume_id}/positions/{item_id}", response_class=HTMLResponse)
    def tick_position(request: Request, resume_id: str, item_id: str, included: bool = Form(...)):
        return _tick(request, resume_id, lambda: core.set_position_included(resume_id, item_id, included))

    @app.post("/resumes/{resume_id}/highlights/{item_id}", response_class=HTMLResponse)
    def tick_highlight(request: Request, resume_id: str, item_id: str, included: bool = Form(...)):
        return _tick(request, resume_id, lambda: core.set_highlight_included(resume_id, item_id, included))

    @app.post("/resumes/{resume_id}/skills/{item_id}", response_class=HTMLResponse)
    def tick_skill(request: Request, resume_id: str, item_id: str, included: bool = Form(...)):
        return _tick(request, resume_id, lambda: core.set_skill_included(resume_id, item_id, included))

    def _tick(request: Request, resume_id: str, change):
        try:
            change()
        except CoreError as exc:
            return picker(request, resume_id, error=str(exc))
        return _changed(picker(request, resume_id))

    @app.get("/resumes/{resume_id}/order", response_class=HTMLResponse)
    def show_order(request: Request, resume_id: str):
        return partial(request, "_order.html", resume_id)

    @app.post("/resumes/{resume_id}/sections/{item_id}/move", response_class=HTMLResponse)
    def move_section(request: Request, resume_id: str, item_id: str, by: int = Form(...)):
        return _reorder(request, resume_id, lambda: core.move_section(resume_id, item_id, by))

    @app.post("/resumes/{resume_id}/highlights/{item_id}/move", response_class=HTMLResponse)
    def move_highlight(request: Request, resume_id: str, item_id: str, by: int = Form(...)):
        return _reorder(request, resume_id, lambda: core.move_highlight(resume_id, item_id, by))

    def _reorder(request: Request, resume_id: str, change):
        try:
            change()
        except CoreError as exc:
            return partial(request, "_order.html", resume_id, error=str(exc))
        return _notify(partial(request, "_order.html", resume_id), "order-changed")

    @app.get("/resumes/{resume_id}/wording", response_class=HTMLResponse)
    def show_wording(request: Request, resume_id: str):
        return partial(request, "_wording.html", resume_id)

    @app.post("/resumes/{resume_id}/highlights/{item_id}/wording", response_class=HTMLResponse)
    def reword_highlight(request: Request, resume_id: str, item_id: str, text: str = Form("")):
        return _wording(request, resume_id, item_id, lambda: core.reword_highlight(resume_id, item_id, text))

    @app.post("/resumes/{resume_id}/highlights/{item_id}/save-back", response_class=HTMLResponse)
    def save_highlight_back(request: Request, resume_id: str, item_id: str, text: str | None = Form(None)):
        """Save back the wording on screen, which may have been typed just now and not yet saved on its own."""

        def change():
            if text is not None:
                core.reword_highlight(resume_id, item_id, text)
            core.save_highlight_back(resume_id, item_id)

        # The Career Record's text changes too, so the ticks showing it refresh.
        return _wording(request, resume_id, item_id, change, also="items-changed")

    @app.post("/resumes/{resume_id}/highlights/{item_id}/revert", response_class=HTMLResponse)
    def revert_highlight(request: Request, resume_id: str, item_id: str):
        return _wording(request, resume_id, item_id, lambda: core.revert_highlight(resume_id, item_id))

    @app.post("/resumes/{resume_id}/highlights/{item_id}/reword", response_class=HTMLResponse)
    def suggest_rewording(request: Request, resume_id: str, item_id: str):
        return _wording(request, resume_id, item_id, lambda: core.suggest_rewording(resume_id, item_id), reworded=False)

    @app.post("/resumes/{resume_id}/highlights/{item_id}/reword/accept", response_class=HTMLResponse)
    def accept_rewording(request: Request, resume_id: str, item_id: str, text: str | None = Form(None)):
        """Accept the suggestion as shown, which the user may have edited."""
        return _wording(request, resume_id, item_id, lambda: core.accept_rewording(resume_id, item_id, text))

    @app.post("/resumes/{resume_id}/highlights/{item_id}/reword/reject", response_class=HTMLResponse)
    def reject_rewording(request: Request, resume_id: str, item_id: str):
        return _wording(request, resume_id, item_id, lambda: core.reject_rewording(resume_id, item_id), reworded=False)

    def _wording(request: Request, resume_id: str, item_id: str, change, also: str | None = None, reworded=True):
        """Re-render just the one Highlight, so text being typed into the others is left alone.

        reworded: the change may have altered the Highlight's wording, so the other panels refresh. If not,
        only Reword's waiting suggestion changed.
        """
        try:
            change()
        except CoreError as exc:
            return wording_item(request, resume_id, item_id, error=str(exc))
        if not reworded:
            return _notify(wording_item(request, resume_id, item_id), "suggestions-changed")
        events = "wording-changed" + (f", {also}" if also else "")
        return _notify(wording_item(request, resume_id, item_id, saved=True), events)

    def wording_item(request: Request, resume_id: str, item_id: str, error: str | None = None, saved: bool = False):
        context = _resume_context(core, resume_id)
        resume = context["result"].resume
        item = resume.find_highlight(item_id) if resume else None
        if item is None:
            # The Highlight is no longer on this Resume (or the Resume has problems): redraw the whole panel.
            message = templates.env.get_template("_ai.html").module.ai_error(error) if error else ""
            return _notify(
                HTMLResponse(f'<li class="wording-item" id="wording-{_escape(item_id)}">{message}</li>'), "resume-changed"
            )
        return templates.TemplateResponse(
            request, "_wording_item.html", {**context, "item": item, "error": error, "saved": saved}
        )

    @app.get("/resumes/{resume_id}/picker", response_class=HTMLResponse)
    def show_picker(request: Request, resume_id: str):
        return picker(request, resume_id)

    @app.get("/resumes/{resume_id}/changes", response_class=HTMLResponse)
    def show_changes(request: Request, resume_id: str):
        return partial(request, "_change_flags.html", resume_id)

    @app.post("/resumes/{resume_id}/changes/{item_id}/accept", response_class=HTMLResponse)
    def accept_change(request: Request, resume_id: str, item_id: str, discard_rewording: bool = Form(False)):
        try:
            core.accept_change(resume_id, item_id, discard_rewording)
        except CoreError as exc:
            return partial(request, "_change_flags.html", resume_id, error=str(exc))
        return _changed(partial(request, "_change_flags.html", resume_id), items_too=True)

    @app.get("/resumes/{resume_id}/match", response_class=HTMLResponse)
    def show_match(request: Request, resume_id: str):
        return partial(request, "_match.html", resume_id)

    @app.post("/resumes/{resume_id}/match", response_class=HTMLResponse)
    def run_match(request: Request, resume_id: str):
        try:
            core.match(resume_id)
        except CoreError as exc:
            return partial(request, "_match.html", resume_id, error=str(exc))
        return _notify(partial(request, "_match.html", resume_id), "suggestions-changed")

    @app.post("/resumes/{resume_id}/suggestions/{item_id}/accept", response_class=HTMLResponse)
    def accept_suggestion(request: Request, resume_id: str, item_id: str):
        return _decide(request, resume_id, lambda: core.accept_suggestion(resume_id, item_id), accepted=True)

    @app.post("/resumes/{resume_id}/suggestions/{item_id}/reject", response_class=HTMLResponse)
    def reject_suggestion(request: Request, resume_id: str, item_id: str):
        return _decide(request, resume_id, lambda: core.reject_suggestion(resume_id, item_id), accepted=False)

    @app.post("/resumes/{resume_id}/match/accept-all", response_class=HTMLResponse)
    def accept_all_suggestions(request: Request, resume_id: str):
        return _decide(request, resume_id, lambda: core.accept_all_suggestions(resume_id), accepted=True)

    @app.post("/resumes/{resume_id}/match/reject-all", response_class=HTMLResponse)
    def reject_all_suggestions(request: Request, resume_id: str):
        return _decide(request, resume_id, lambda: core.reject_all_suggestions(resume_id), accepted=False)

    def _decide(request: Request, resume_id: str, change, accepted: bool):
        try:
            change()
        except CoreError as exc:
            return partial(request, "_match.html", resume_id, error=str(exc))
        response = partial(request, "_match.html", resume_id)
        # Accepting ticks items, so every panel and the ticks refresh; rejecting changes only what waits.
        return _changed(response, items_too=True) if accepted else _notify(response, "suggestions-changed")

    @app.get("/resumes/{resume_id}/steps", response_class=HTMLResponse)
    def show_step_statuses(request: Request, resume_id: str):
        """Every step's status line, swapped out of band into the rail and the steps."""
        return partial(request, "_step_statuses.html", resume_id)

    @app.get("/resumes/{resume_id}/preview", response_class=HTMLResponse)
    def show_preview(request: Request, resume_id: str):
        return partial(request, "_preview.html", resume_id)

    @app.get("/resumes/{resume_id}/word-count", response_class=HTMLResponse)
    def show_word_count(request: Request, resume_id: str):
        return partial(request, "_word_count.html", resume_id)

    @app.post("/resumes/{resume_id}/word-target", response_class=HTMLResponse)
    def save_word_target(request: Request, resume_id: str, word_target: str = Form("")):
        try:
            core.set_word_target(resume_id, int(word_target.strip()))
        except ValueError:
            return partial(request, "_length.html", resume_id, error="The word target must be a whole number.")
        except CoreError as exc:
            return partial(request, "_length.html", resume_id, error=str(exc))
        return _notify(partial(request, "_length.html", resume_id), "word-target-changed")

    @app.post("/resumes/{resume_id}/summary", response_class=HTMLResponse)
    def save_summary(resume_id: str, summary: str = Form("")):
        try:
            core.set_summary(resume_id, summary)
        except CoreError as exc:
            return HTMLResponse(f'<span class="error">{_escape(str(exc))}</span>')
        return _changed(HTMLResponse('<span class="muted">Saved</span>'))

    @app.post("/resumes/{resume_id}/job-posting", response_class=HTMLResponse)
    def save_job_posting(resume_id: str, job_posting: str = Form("")):
        try:
            core.set_job_posting(resume_id, job_posting)
        except CoreError as exc:
            return HTMLResponse(f'<span class="error">{_escape(str(exc))}</span>')
        # Whether Match can run depends on the Job Posting, and a new one drops the old suggestions.
        return _notify(HTMLResponse('<span class="muted">Saved</span>'), "job-posting-changed")

    @app.get("/resumes/{resume_id}/docx")
    def download_docx(request: Request, resume_id: str):
        try:
            generated = core.generate_docx(resume_id)
        except CoreError as exc:
            try:
                return resume_page(request, resume_id, error=str(exc), status_code=400)
            except CoreError:
                return resumes_page(request, error=str(exc), status_code=400)
        return Response(
            generated.content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(generated.filename)}"},
        )

    return app


@dataclass(frozen=True)
class OpenForm:
    """An item's edit form, open on the page, as the user left it: its key and the values typed into it."""

    key: str
    values: dict


@pass_context
def _form_state(context, key: str) -> tuple[bool, dict | None, bool]:
    """For an item template: whether the item with this key is drawn as its form, the form's values, and whether
    its first field takes the focus. A form open again after a redraw (reopen) keeps what was typed, and leaves
    the focus where it is."""
    reopen = context.get("reopen")
    if reopen is not None and reopen.key == key:
        return True, reopen.values, False
    return bool(context.get("editing")), context.get("values"), True


@dataclass(frozen=True)
class Deletable:
    """How to delete an editable item, and how its delete confirmation names it.

    item_id: its Career Record ID, to ask which Resumes include it. what: what it is, such as 'the Position
    "Support Engineer, Northwind Logistics"'. goes_with_it: what is deleted along with it, as a sentence, if
    anything. delete: deletes it through the application core.
    """

    item_id: str
    what: str
    delete: Callable[[ResumeBuilder], None]
    goes_with_it: str = ""


@dataclass(frozen=True)
class RecordItem:
    """An editable Career Record item: its template (read-only or editing), its saved values for the form, and
    anything else its template needs (context).

    redraws: the id of the part of the page redrawn after a save or delete, when the edit can move items
    around (see REDRAWN_PARTS); otherwise only the item is redrawn. deletable: how to delete it, if it can be.
    move: moves it up (by < 0) or down among its siblings, if it can be moved; it needs redraws.
    """

    template: str
    values: Callable[[CareerRecord], dict]
    context: dict = field(default_factory=dict)
    redraws: str = ""
    deletable: Deletable | None = None
    move: Callable[[ResumeBuilder, int], None] | None = None


def _contact_values(record: CareerRecord) -> dict:
    contact = record.contact
    return {
        "name": contact.name, "email": contact.email, "phone": contact.phone, "location": contact.location,
        # The saved links, then an empty row for adding one.
        "links": [(link.label, link.url) for link in contact.links] + [("", "")],
    }


# Items there is one of, by key: their element id on the page. An item's URL is /career-record/<key>.
RECORD_ITEMS = {
    "contact": RecordItem("_record_contact.html", _contact_values),
    "summary": RecordItem("_record_summary.html", lambda record: {"summary": record.summary}),
    "new-section": RecordItem("_record_add_section.html", lambda record: {"name": ""}, redraws="record-sections"),
    "new-group": RecordItem("_record_add_skill_group.html", lambda record: {"name": ""}, redraws="record-skills"),
}

# Parts of the Career Record page redrawn whole after some edits, by element id: their templates. Each is
# rendered with record, editable and focus (the key of the item whose Edit button takes the focus).
REDRAWN_PARTS = {"record-sections": "_record_sections.html", "record-skills": "_record_skills.html"}


def _position_item(record: CareerRecord, position_id: str) -> RecordItem | None:
    found = next(((s, p) for s in record.sections for p in s.positions if p.id == position_id), None)
    if found is None:
        return None
    section, position = found
    count = len(position.highlights)
    return RecordItem(
        "_record_position.html",
        lambda record: {**_position_values(position), "section_id": section.id},
        context={"position": position},
        redraws="record-sections",
        deletable=Deletable(
            position.id,
            f'the Position "{position_name(position)}"',
            lambda core: core.delete_position(position.id),
            goes_with_it=f"Its {count} Highlight{'' if count == 1 else 's'} will be deleted with it." if count else "",
        ),
    )


def _new_position_item(record: CareerRecord, section_id: str) -> RecordItem | None:
    section = next((s for s in record.sections if s.id == section_id), None)
    if section is None:
        return None
    blank = {"title": "", "organization": "", "start": "", "end": "", "tech_stack": "", "link_label": "",
             "link_url": ""}
    return RecordItem("_record_add_position.html", lambda record: blank, context={"section": section},
                      redraws="record-sections")


def _highlight_item(record: CareerRecord, highlight_id: str) -> RecordItem | None:
    found = next(((p, i, h) for s in record.sections for p in s.positions for i, h in enumerate(p.highlights)
                  if h.id == highlight_id), None)
    if found is None:
        return None
    position, index, highlight = found
    return RecordItem(
        "_record_highlight.html",
        lambda record: {"text": highlight.text},
        context={"highlight": highlight, "first": index == 0, "last": index == len(position.highlights) - 1},
        redraws="record-sections",
        deletable=Deletable(highlight.id, f'the Highlight "{highlight.text}"',
                            lambda core: core.delete_highlight(highlight.id)),
        move=lambda core, by: core.move_career_highlight(highlight.id, by),
    )


def _new_highlight_item(record: CareerRecord, position_id: str) -> RecordItem | None:
    position = next((p for s in record.sections for p in s.positions if p.id == position_id), None)
    if position is None:
        return None
    return RecordItem("_record_add_highlight.html", lambda record: {"text": ""}, context={"position": position},
                      redraws="record-sections")


def _section_name_item(record: CareerRecord, section_id: str) -> RecordItem | None:
    section = next((s for s in record.sections if s.id == section_id), None)
    if section is None:
        return None
    positions = len(section.positions)
    highlights = sum(len(p.highlights) for p in section.positions)
    goes_with_it = ""
    if positions:
        their = f" and {'its' if positions == 1 else 'their'} {_count(highlights, 'Highlight')}" if highlights else ""
        goes_with_it = f"Its {_count(positions, 'Position')}{their} will be deleted with it."
    return RecordItem(
        "_record_section_name.html",
        lambda record: {"name": section.name},
        context={"section": section},
        redraws="record-sections",
        deletable=Deletable(section.id, f'the Section "{section.name}"', lambda core: core.delete_section(section.id),
                            goes_with_it=goes_with_it),
        move=lambda core, by: core.move_career_section(section.id, by),
    )


def _skill_group_item(record: CareerRecord, group_id: str) -> RecordItem | None:
    group = next((g for g in record.skill_groups if g.id == group_id), None)
    if group is None:
        return None
    skills = len(group.skills)
    return RecordItem(
        "_record_skill_group.html",
        lambda record: {"name": group.name},
        context={"group": group},
        redraws="record-skills",
        deletable=Deletable(
            group.id, f'the Skill Group "{group.name}"', lambda core: core.delete_skill_group(group.id),
            goes_with_it=f"Its {_count(skills, 'Skill')} will be deleted with it." if skills else "",
        ),
        move=lambda core, by: core.move_skill_group(group.id, by),
    )


def _skill_item(record: CareerRecord, skill_id: str) -> RecordItem | None:
    found = next(((g, s) for g in record.skill_groups for s in g.skills if s.id == skill_id), None)
    if found is None:
        return None
    group, skill = found
    return RecordItem(
        "_record_skill.html",
        lambda record: {"name": skill.name},
        context={"group": group, "skill": skill},
        redraws="record-skills",
        deletable=Deletable(skill.id, f'the Skill "{skill.name}"', lambda core: core.delete_skill(skill.id)),
        move=lambda core, by: core.move_skill(skill.id, by),
    )


def _new_skill_item(record: CareerRecord, group_id: str) -> RecordItem | None:
    group = next((g for g in record.skill_groups if g.id == group_id), None)
    if group is None:
        return None
    return RecordItem("_record_add_skill.html", lambda record: {"name": ""}, context={"group": group},
                      redraws="record-skills")


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


# Items there are many of, by the start of their key; the rest of the key names the item (its ID).
RECORD_ITEM_KINDS = {
    "position-": _position_item,
    "new-position-": _new_position_item,
    "highlight-": _highlight_item,
    "new-highlight-": _new_highlight_item,
    "section-name-": _section_name_item,
    "group-": _skill_group_item,
    "skill-": _skill_item,
    "new-skill-": _new_skill_item,
}


def _find_record_item(record: CareerRecord, key: str) -> RecordItem | None:
    """The editable item with this key, or None if the Career Record has no such item."""
    if key in RECORD_ITEMS:
        return RECORD_ITEMS[key]
    for prefix, find in RECORD_ITEM_KINDS.items():
        if key.startswith(prefix):
            return find(record, key.removeprefix(prefix))
    return None


@lru_cache
def _static_url(path: str) -> str:
    """A static file's URL, with a version from its contents, so a browser fetches it again once it changes."""
    version = hashlib.sha256((PACKAGE_DIR / "static" / path).read_bytes()).hexdigest()[:10]
    return f"/static/{path}?v={version}"


def _newest_first(positions: list) -> list:
    """Positions as the Career Record shows them, newest first, even if the file was hand-edited out of order."""
    positions = list(positions)
    sort_newest_first(positions)
    return positions


def _position_values(position) -> dict:
    return {
        "title": position.title,
        "organization": position.organization,
        "start": position.start,
        "end": position.end or "",
        "tech_stack": position.tech_stack,
        "link_label": position.link.label if position.link else "",
        "link_url": position.link.url if position.link else "",
    }


def _position_form(
    title: str = Form(""),
    organization: str = Form(""),
    start: str = Form(""),
    end: str = Form(""),
    tech_stack: str = Form(""),
    link_label: str = Form(""),
    link_url: str = Form(""),
    section_id: str = Form(""),
) -> dict:
    """A Position's edit form, as edit_position takes it (section_id: the Section chosen)."""
    return {"title": title, "organization": organization, "start": start, "end": end, "tech_stack": tech_stack,
            "link_label": link_label, "link_url": link_url, "section_id": section_id or None}


def _sent_by_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def _refused(request: Request) -> int:
    """The status of a whole page shown again with what was wrong, after a form post. htmx swaps in only a
    successful reply, so a form posted through htmx (Import's, for its wait) gets 200; a plain post gets 400."""
    return 200 if _sent_by_htmx(request) else 400


def _go_to(request: Request, url: str) -> Response:
    """After a form post that worked, go to url: htmx follows HX-Redirect with a full page load."""
    if _sent_by_htmx(request):
        return Response(headers={"HX-Redirect": url})
    return RedirectResponse(url, status_code=303)


def _open_form(
    name: str = Form(""),
    text: str = Form(""),
    title: str = Form(""),
    organization: str = Form(""),
    start: str = Form(""),
    end: str = Form(""),
    tech_stack: str = Form(""),
    link_label: str = Form(""),
    link_url: str = Form(""),
    section_id: str = Form(""),
) -> dict:
    """The fields of whichever form is open in a redrawn part of the Career Record page, as typed."""
    return {"name": name, "text": text, "title": title, "organization": organization, "start": start, "end": end,
            "tech_stack": tech_stack, "link_label": link_label, "link_url": link_url, "section_id": section_id}


def _changed(response, items_too: bool = False):
    """Tell the page the Resume's contents changed, so the panels showing them refresh.

    items_too also refreshes the ticks, for changes made other than by ticking.
    """
    return _notify(response, "resume-changed, items-changed" if items_too else "resume-changed")


def _notify(response, events: str):
    """Fire page events, so the panels listening for them refresh.

    resume-changed: what the Resume includes changed (every panel). items-changed: the ticks need redrawing.
    order-changed: Highlights moved (the Wording panel). wording-changed: a Highlight was reworded (every
    panel but Wording, whose item has already re-rendered itself). job-posting-changed: the Job Posting was
    saved (the Match panel, since Match needs one and a new one drops the old suggestions).
    suggestions-changed: Match or Reword suggestions arrived or were rejected, so only what waits changed.
    word-target-changed: the word target was saved. The step status lines refresh on every one of these.
    """
    response.headers["HX-Trigger"] = events
    return response


def _resume_context(core: ResumeBuilder, resume_id: str) -> dict:
    """Everything the Resume page needs: the Resume, and the Career Record to tick from."""
    result = core.load_resume(resume_id)
    career = core.load_career_record()
    resume = result.resume
    included_positions: dict[str, set[str]] = {}
    included_skills: set[str] = set()
    if resume is not None:
        for section in resume.sections:
            for position in section.positions:
                included_positions[position.id] = {h.id for h in position.highlights}
        included_skills = {s.id for g in resume.skill_groups for s in g.skills}
    return {
        "resume_id": resume_id,
        "result": result,
        "length": core.length(resume_id) if result.ok else None,
        "steps": core.steps(resume_id) if result.ok else [],
        # What the .docx is filled with, for the Preview: the same content, so the two can't drift apart.
        "document": core.document_content(resume_id) if result.ok and career.ok else None,
        "flags": core.change_flags(resume_id) if result.ok and career.ok else [],
        "career": career,
        "why_match_unavailable": core.why_match_unavailable(resume_id) if result.ok else None,
        "why_reword_unavailable": core.why_reword_unavailable(resume_id) if result.ok else None,
        "reword_suggestions": core.rewording_suggestions(resume_id) if result.ok else {},
        "suggestions": core.match_suggestions(resume_id) if result.ok and career.ok else [],
        "included_positions": included_positions,
        "included_skills": included_skills,
        # Each Highlight's Career Record wording today, to compare with the Resume's copies.
        "career_highlight_texts": (
            {h.id: h.text for s in career.record.sections for p in s.positions for h in p.highlights}
            if career.ok
            else {}
        ),
    }


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

