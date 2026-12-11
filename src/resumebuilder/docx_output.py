"""Filling the Word template with a Resume.

The placeholder contract every template must satisfy is documented in docs/template-placeholders.md.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from docxtpl import DocxTemplate
from jinja2 import TemplateError

from .career_record import Contact
from .formatting import date_range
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


def render(template_path: Path, context: dict[str, Any]) -> bytes:
    if not template_path.exists():
        raise TemplateProblem(f"The Resume template is missing: expected it at {template_path}")
    try:
        template = DocxTemplate(template_path)
        missing = sorted(REQUIRED_PLACEHOLDERS - template.get_undeclared_template_variables())
        if missing:
            raise TemplateProblem(
                "The Resume template is missing these placeholders: "
                + ", ".join(missing)
                + ". See docs/template-placeholders.md."
            )
        template.render(context, autoescape=True)
    except TemplateError as exc:
        raise TemplateProblem(f"The Resume template has a placeholder error: {exc}") from exc
    out = io.BytesIO()
    template.save(out)
    return out.getvalue()
