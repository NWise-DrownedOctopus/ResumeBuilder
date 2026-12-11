"""Filling the Word template with a Resume.

The placeholder contract every template must satisfy is documented in docs/template-placeholders.md.
"""

from __future__ import annotations

import copy
import io
import re
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from docx.text.run import Run
from docxtpl import DocxTemplate
from jinja2 import TemplateError

from .career_record import Contact
from .formatting import date_range
from .resume import Resume

REQUIRED_PLACEHOLDERS = frozenset({"contact", "summary", "sections", "skill_groups"})
# Google Docs shows a link in this blue, underlined.
LINK_COLOR = RGBColor(0x11, 0x55, 0xCC)


class TemplateProblem(Exception):
    pass


def build_context(resume: Resume, contact: Contact) -> dict[str, Any]:
    return {
        "contact": {
            "name": contact.name,
            "email": contact.email,
            "phone": contact.phone,
            "location": contact.location,
            "links": [
                {"label": link.label or link.url, "url": link.url, "text": _without_scheme(link.url)}
                for link in contact.links
            ],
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
    _make_links_clickable(template.docx, context["contact"]["links"])
    out = io.BytesIO()
    template.save(out)
    return out.getvalue()


def _without_scheme(url: str) -> str:
    return re.sub(r"^https?://", "", url, flags=re.IGNORECASE)


def _web_address(url: str) -> str:
    """The url to open: one saved without a scheme, such as "example.com/me", is taken as a web page."""
    return url if re.match(r"^[a-z][a-z0-9+.-]*:", url, flags=re.IGNORECASE) else f"https://{url}"


def _make_links_clickable(document, links: list[dict[str, str]]) -> None:
    """Turn each contact link's text, wherever the filled-in document shows it (its full url or its text),
    into a hyperlink to its url. The link keeps the formatting of the text around it, plus the look Google
    Docs gives a link."""
    shown = {link["url"]: _web_address(link["url"]) for link in links if link["url"]}
    shown |= {link["text"]: _web_address(link["url"]) for link in links if link["text"] and link["url"]}
    if not shown:
        return
    # Longest first, so of two links where one starts with the other, the longer one wins.
    pattern = re.compile("|".join(re.escape(text) for text in sorted(shown, key=len, reverse=True)))
    parts = [document.part] + [
        rel.target_part for rel in document.part.rels.values() if rel.reltype in (RT.HEADER, RT.FOOTER)
    ]
    for part in parts:
        for run in part.element.xpath(".//w:p/w:r"):
            _link_run(part, run, pattern, shown)


def _link_run(part, run, pattern: re.Pattern, shown: dict[str, str]) -> None:
    """Split the run around the first link text it shows, wrap that text in a hyperlink, and carry on with
    the rest of the run."""
    for t in run.findall(qn("w:t")):
        match = pattern.search(t.text or "")
        if match:
            break
    else:
        return
    before, after = t.text[: match.start()], t.text[match.end() :]
    properties = run.find(qn("w:rPr"))

    def new_run(children):
        r = OxmlElement("w:r")
        if properties is not None:
            r.append(copy.deepcopy(properties))
        for child in children:
            r.append(child)
        return r

    def text(value: str):
        element = OxmlElement("w:t")
        element.text = value
        element.set(qn("xml:space"), "preserve")
        return element

    content = [child for child in run if child.tag != qn("w:rPr")]
    index = content.index(t)
    head = content[:index] + ([text(before)] if before else [])
    tail = ([text(after)] if after else []) + content[index + 1 :]

    link_run = new_run([text(match.group())])
    link_font = Run(link_run, None).font
    link_font.color.rgb = LINK_COLOR
    link_font.underline = True
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), part.relate_to(shown[match.group()], RT.HYPERLINK, is_external=True))
    hyperlink.append(link_run)

    if head:
        run.addprevious(new_run(head))
    run.addprevious(hyperlink)
    if tail:
        rest = new_run(tail)
        run.addprevious(rest)
        _link_run(part, rest, pattern, shown)
    run.getparent().remove(run)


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
    roots = [document.element.body] + [
        rel.target_part.element for rel in document.part.rels.values() if rel.reltype in (RT.HEADER, RT.FOOTER)
    ]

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
