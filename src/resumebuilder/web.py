"""The web layer: translates HTTP into application-core calls and renders the results."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from .core import CoreError, ResumeBuilder
from .formatting import year_month


def create_app(core: ResumeBuilder) -> FastAPI:
    app = FastAPI(title="ResumeBuilder")
    templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
    templates.env.filters["year_month"] = year_month

    def career_record_page(request: Request, error: str | None = None, status_code: int = 200):
        return templates.TemplateResponse(
            request,
            "career_record.html",
            {
                "result": core.load_career_record(),
                "path": core.career_record_path,
                "resumes": core.list_resumes(),
                "error": error,
            },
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

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return career_record_page(request)

    @app.post("/resumes")
    def create_resume(request: Request, name: str = Form(""), job_posting: str = Form("")):
        try:
            resume_id = core.create_resume(name, job_posting)
        except CoreError as exc:
            return career_record_page(request, error=str(exc), status_code=400)
        return RedirectResponse(f"/resumes/{resume_id}", status_code=303)

    @app.post("/resumes/{resume_id}/duplicate")
    def duplicate_resume(request: Request, resume_id: str):
        try:
            copy_id = core.duplicate_resume(resume_id)
        except CoreError as exc:
            return career_record_page(request, error=str(exc), status_code=400)
        return RedirectResponse(f"/resumes/{copy_id}", status_code=303)

    @app.post("/resumes/{resume_id}/delete")
    def delete_resume(request: Request, resume_id: str, confirmed: str = Form("")):
        listed = next((r for r in core.list_resumes() if r.id == resume_id), None)
        if listed is not None and confirmed != "yes":
            return templates.TemplateResponse(request, "confirm_delete.html", {"r": listed})
        try:
            core.delete_resume(resume_id)
        except CoreError as exc:
            return career_record_page(request, error=str(exc), status_code=404)
        return RedirectResponse("/", status_code=303)

    @app.get("/resumes/{resume_id}", response_class=HTMLResponse)
    def show_resume(request: Request, resume_id: str):
        try:
            return resume_page(request, resume_id)
        except CoreError as exc:
            return career_record_page(request, error=str(exc), status_code=404)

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
        return partial(request, "_order.html", resume_id)

    @app.get("/resumes/{resume_id}/picker", response_class=HTMLResponse)
    def show_picker(request: Request, resume_id: str):
        return picker(request, resume_id)

    @app.get("/resumes/{resume_id}/changes", response_class=HTMLResponse)
    def show_changes(request: Request, resume_id: str):
        return partial(request, "_changes.html", resume_id)

    @app.post("/resumes/{resume_id}/changes/{item_id}/accept", response_class=HTMLResponse)
    def accept_change(request: Request, resume_id: str, item_id: str, discard_rewording: bool = Form(False)):
        try:
            core.accept_change(resume_id, item_id, discard_rewording)
        except CoreError as exc:
            return partial(request, "_changes.html", resume_id, error=str(exc))
        return _changed(partial(request, "_changes.html", resume_id), items_too=True)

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
        return partial(request, "_length.html", resume_id)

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
        return HTMLResponse('<span class="muted">Saved</span>')

    @app.get("/resumes/{resume_id}/docx")
    def download_docx(request: Request, resume_id: str):
        try:
            generated = core.generate_docx(resume_id)
        except CoreError as exc:
            try:
                return resume_page(request, resume_id, error=str(exc), status_code=400)
            except CoreError:
                return career_record_page(request, error=str(exc), status_code=400)
        return Response(
            generated.content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(generated.filename)}"},
        )

    return app


def _changed(response, items_too: bool = False):
    """Tell the page the Resume's contents changed, so the panels showing them refresh.

    items_too also refreshes the ticks, for changes made other than by ticking.
    """
    response.headers["HX-Trigger"] = "resume-changed, items-changed" if items_too else "resume-changed"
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
        "flags": core.change_flags(resume_id) if result.ok and career.ok else [],
        "career": career,
        "included_positions": included_positions,
        "included_skills": included_skills,
    }


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
