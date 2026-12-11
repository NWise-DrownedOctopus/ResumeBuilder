"""Filling the Word template with a Resume.

The placeholder contract every template must satisfy is documented in docs/template-placeholders.md.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from docx.opc.exceptions import PackageNotFoundError
from docxtpl import DocxTemplate
from jinja2 import TemplateError

from .career_record import Contact, Link
from .formatting import docx_date_range
from .hyperlinks import make_links_clickable, text_parts, without_scheme
from .resume import Resume

REQUIRED_PLACEHOLDERS = frozenset({"contact", "summary", "sections", "skill_groups"})


class TemplateProblem(Exception):
    pass


def build_context(resume: Resume, contact: Contact) -> dict[str, Any]:
    return {
        "contact": {
            "name": contact.name,
            "email": contact.email,
            "phone": contact.phone,
            "location": contact.location,
            "links": [_link(link) for link in contact.links],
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
                        "dates": docx_date_range(position.start, position.end),
                        "tech_stack": position.tech_stack,
                        "link": _link(position.link) if position.link else None,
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


def _link(link: Link) -> dict[str, str]:
    return {"label": link.label or link.url, "url": link.url, "text": without_scheme(link.url)}


def _link_urls(context: dict[str, Any]) -> list[str]:
    """The urls of the contact links and of the included Positions' links."""
    positions = (position for section in context["sections"] for position in section["positions"])
    return [link["url"] for link in context["contact"]["links"]] + [
        position["link"]["url"] for position in positions if position["link"]
    ]


def check(template_path: Path) -> list[str]:
    """Every problem with the template, in plain language; empty when it is ready to fill."""
    if not template_path.exists():
        return [_missing_template(template_path)]
    template = DocxTemplate(template_path)
    try:
        document = template.get_docx()
    except (PackageNotFoundError, BadZipFile, KeyError, ValueError):
        return [
            f"The Resume template at {template_path} isn't a Word (.docx) file. "
            "In Google Docs, download it with File > Download > Microsoft Word (.docx)."
        ]
    return _placeholder_problems(template) + _layout_problems(document)


def render(template_path: Path, context: dict[str, Any]) -> bytes:
    if not template_path.exists():
        raise TemplateProblem(_missing_template(template_path))
    template = DocxTemplate(template_path)
    problems = _placeholder_problems(template)
    if problems:
        raise TemplateProblem(problems[0])
    try:
        template.render(context, autoescape=True)
    except TemplateError as exc:
        raise TemplateProblem(_placeholder_error(exc)) from exc
    make_links_clickable(template.docx, _link_urls(context))
    out = io.BytesIO()
    template.save(out)
    return out.getvalue()


def _missing_template(template_path: Path) -> str:
    return f"The Resume template is missing: expected it at {template_path}"


def _placeholder_error(exc: TemplateError) -> str:
    return f"The Resume template has a placeholder error: {exc}"


def _placeholder_problems(template: DocxTemplate) -> list[str]:
    try:
        missing = sorted(REQUIRED_PLACEHOLDERS - template.get_undeclared_template_variables())
    except TemplateError as exc:
        return [_placeholder_error(exc)]
    if missing:
        return [
            "The Resume template is missing these placeholders: "
            + ", ".join(missing)
            + ". See docs/template-placeholders.md."
        ]
    return []


def _layout_problems(document) -> list[str]:
    """Breaks of the design rules, in the body, page headers and footers: more than one column, or any
    table, text box or image. Bullets aren't checked; whether they are standard is for the eye to judge."""
    roots = [part.element for part in text_parts(document)]

    def found(xpath: str) -> bool:
        return any(root.xpath(xpath) for root in roots)

    problems = []
    if found(".//w:tbl"):
        problems.append(
            "The Resume template contains a table. Applicant tracking systems can misread tables, "
            "so lay the Resume out with paragraphs and tab stops instead."
        )
    if found(".//w:txbxContent"):
        problems.append(
            "The Resume template contains a text box. Applicant tracking systems often skip text in text boxes, "
            "so put that text in ordinary paragraphs."
        )
    if found(".//w:drawing[not(.//w:txbxContent)] | .//*[local-name()='imagedata']"):
        problems.append(
            "The Resume template contains an image or icon. Applicant tracking systems can't read images, "
            'so use text instead, for example "Email:" rather than an envelope icon.'
        )
    if found(".//w:sectPr/w:cols[@w:num > 1]"):
        problems.append(
            "The Resume template is laid out in more than one column. Applicant tracking systems can read "
            "columns in the wrong order, so use a single column."
        )
    return problems
