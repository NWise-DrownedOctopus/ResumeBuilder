"""Filling the Word template with a Resume.

The placeholder contract every template must satisfy is documented in docs/template-placeholders.md.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from docxtpl import DocxTemplate
from jinja2 import TemplateError

from .career_record import Contact
from .formatting import date_range
from .resume import Resume

REQUIRED_PLACEHOLDERS = frozenset({"contact", "summary", "sections", "skill_groups"})

_TAG = re.compile(r"\{[{%].*?[%}]\}")
_CURLY_QUOTES = "\u201c\u201d\u2018\u2019"


class TemplateProblem(Exception):
    pass


def build_context(resume: Resume, contact: Contact) -> dict[str, Any]:
    return {
        "contact": {
            "name": contact.name,
            "email": contact.email,
            "phone": contact.phone,
            "location": contact.location,
            "links": [{"label": link.label or link.url, "url": link.url} for link in contact.links],
        },
        "contact_line": " · ".join(v for v in [contact.email, contact.phone, contact.location] if v),
        "summary": resume.summary,
        "sections": [
            {
                "id": section.id,
                "name": section.name,
                "positions": [
                    {
                        "title": position.title,
                        "organization": position.organization,
                        "dates": date_range(position.start, position.end),
                        "highlights": [h.text for h in position.highlights],
                    }
                    for position in section.positions
                ],
            }
            for section in resume.sections
            if section.positions
        ],
        "skill_groups": [
            {"name": group.name, "skills": ", ".join(skill.name for skill in group.skills)}
            for group in resume.skill_groups
            if group.skills
        ],
    }


def check(template_path: Path) -> list[str]:
    """Every problem with the template, in plain language; empty when it is ready to fill."""
    if not template_path.exists():
        return [_missing_template(template_path)]
    body = DocxTemplate(template_path).get_docx().element.body
    # Curly quotes stop the placeholders parsing at all, so report them alone rather than as a syntax error.
    problems = _curly_quote_problems(body)
    if not problems:
        try:
            _open(template_path)
        except TemplateProblem as exc:
            problems.append(str(exc))
    return problems + _layout_problems(body)


def render(template_path: Path, context: dict[str, Any]) -> bytes:
    template = _open(template_path)
    try:
        template.render(context, autoescape=True)
    except TemplateError as exc:
        raise TemplateProblem(f"The Resume template has a placeholder error: {exc}") from exc
    out = io.BytesIO()
    template.save(out)
    return out.getvalue()


def _open(template_path: Path) -> DocxTemplate:
    """The template, once it is known to exist, parse and use every required placeholder."""
    if not template_path.exists():
        raise TemplateProblem(_missing_template(template_path))
    try:
        template = DocxTemplate(template_path)
        missing = sorted(REQUIRED_PLACEHOLDERS - template.get_undeclared_template_variables())
    except TemplateError as exc:
        raise TemplateProblem(f"The Resume template has a placeholder error: {exc}") from exc
    if missing:
        raise TemplateProblem(
            "The Resume template is missing these placeholders: "
            + ", ".join(missing)
            + ". See docs/template-placeholders.md."
        )
    return template


def _missing_template(template_path: Path) -> str:
    return f"The Resume template is missing: expected it at {template_path}"


def _curly_quote_problems(body) -> list[str]:
    tags = [
        tag
        for paragraph in body.xpath(".//w:p")
        for tag in _TAG.findall("".join(paragraph.xpath(".//w:t/text()")))
        if any(quote in tag for quote in _CURLY_QUOTES)
    ]
    return [
        "A placeholder in the Resume template contains curly quotes, which Google Docs types by default: "
        f"{tag}. Retype them as straight quotes (\" or '), after turning off "
        "Tools > Preferences > Use smart quotes in Google Docs."
        for tag in tags
    ]


def _layout_problems(body) -> list[str]:
    """Breaks of the design rules: single column, standard bullets, no tables, text boxes or images."""
    problems = []
    if body.xpath(".//w:tbl"):
        problems.append(
            "The Resume template contains a table. Applicant tracking systems can misread tables, "
            "so lay the Resume out with paragraphs and tab stops instead."
        )
    if body.xpath(".//w:txbxContent"):
        problems.append(
            "The Resume template contains a text box. Applicant tracking systems often skip text in text boxes, "
            "so put that text in ordinary paragraphs."
        )
    if body.xpath(".//w:drawing[not(.//w:txbxContent)] | .//*[local-name()='imagedata']"):
        problems.append(
            "The Resume template contains an image or icon. Applicant tracking systems can't read images, "
            'so use text instead, for example "Email:" rather than an envelope icon.'
        )
    if body.xpath(".//w:sectPr/w:cols[@w:num > 1]"):
        problems.append(
            "The Resume template is laid out in more than one column. Applicant tracking systems can read "
            "columns in the wrong order, so use a single column."
        )
    return problems
