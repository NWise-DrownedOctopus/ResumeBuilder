"""Import: turning the AI's extraction from a resume's text into a draft Career Record.

The AI extracts content only; this module gives every item its ID, so IDs are always unique and
never depend on the AI. The draft is then validated like any Career Record.
"""

from __future__ import annotations

import re
from typing import Any

from .career_record import Section

_CONTACT_FIELDS = ("name", "email", "phone", "location")


class MalformedReply(Exception):
    """The AI's reply isn't in the shape Import asked for."""


def build_draft(raw: Any, sections: list[Section]) -> dict:
    """The draft Career Record, as JSON data, from the AI's reply.

    sections are the Career Record's existing (empty) Sections: extracted Positions go into the one
    with the same name, and any other Section is added after them. Values aren't checked here; the
    caller validates the result, so a missing date or title is reported like any Career Record problem.
    """
    if not isinstance(raw, dict):
        raise MalformedReply()
    ids = _Ids()
    contact = _object(raw.get("contact", {}))
    links = _list(contact.get("links", []))
    draft_sections = [{"id": ids.take(s.id), "name": s.name, "positions": []} for s in sections]

    for extracted in _list(raw.get("sections", [])):
        extracted = _object(extracted)
        name = _text(extracted.get("name"))
        section = next((s for s in draft_sections if s["name"].casefold() == name.casefold()), None)
        if section is None:
            section = {"id": ids.new(name, ""), "name": name, "positions": []}
            draft_sections.append(section)
        for position in _list(extracted.get("positions", [])):
            section["positions"].append(_position(_object(position), ids))

    return {
        "schema_version": 1,
        "contact": {
            **{f: _text(contact.get(f, "")) for f in _CONTACT_FIELDS},
            "links": [
                {"label": _text(link.get("label", "")), "url": _text(link.get("url"))}
                for link in map(_object, links)
            ],
        },
        "summary": _text(raw.get("summary", "")),
        "sections": draft_sections,
        "skill_groups": [_skill_group(_object(group), ids) for group in _list(raw.get("skill_groups", []))],
    }


def _position(raw: dict, ids: _Ids) -> dict:
    organization, title = _text(raw.get("organization")), _text(raw.get("title"))
    position_id = ids.new(organization or title, "pos-")
    end = _text(raw.get("end", ""))
    return {
        "id": position_id,
        "organization": organization,
        "title": title,
        "start": _text(raw.get("start")),
        # Only "present" means ongoing: a missing end date is left for validation to report.
        "end": None if end.casefold() == "present" else end,
        "highlights": [
            {"id": ids.new(f"{position_id.removeprefix('pos-')}-{n}", "hl-"), "text": _text(text)}
            for n, text in enumerate(_list(raw.get("highlights", [])), start=1)
        ],
    }


def _skill_group(raw: dict, ids: _Ids) -> dict:
    name = _text(raw.get("name"))
    return {
        "id": ids.new(name, "group-"),
        "name": name,
        "skills": [{"id": ids.new(_text(s), "skill-"), "name": _text(s)} for s in _list(raw.get("skills", []))],
    }


class _Ids:
    """Hands out IDs that are unique across the whole draft, as the Career Record requires."""

    def __init__(self) -> None:
        self.used: set[str] = set()

    def take(self, item_id: str) -> str:
        self.used.add(item_id)
        return item_id

    def new(self, name: str, prefix: str) -> str:
        base = prefix + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "item")
        candidate, n = base, 2
        while candidate in self.used:
            candidate, n = f"{base}-{n}", n + 1
        return self.take(candidate)


def _object(value: Any) -> dict:
    if not isinstance(value, dict):
        raise MalformedReply()
    return value


def _list(value: Any) -> list:
    if not isinstance(value, list):
        raise MalformedReply()
    return value


def _text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise MalformedReply()
    return value.strip()
