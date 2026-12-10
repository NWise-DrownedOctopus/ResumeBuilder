"""The web layer: translates HTTP into application-core calls and renders the results."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .core import ResumeBuilder

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _year_month(value: str | None) -> str:
    if value is None:
        return "Present"
    year, _, month = value.partition("-")
    return f"{_MONTHS[int(month) - 1]} {year}" if month else year


def create_app(core: ResumeBuilder) -> FastAPI:
    app = FastAPI(title="ResumeBuilder")
    templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
    templates.env.filters["year_month"] = _year_month

    @app.get("/", response_class=HTMLResponse)
    def career_record_page(request: Request):
        result = core.load_career_record()
        return templates.TemplateResponse(
            request,
            "career_record.html",
            {"result": result, "path": core.career_record_path},
        )

    return app
