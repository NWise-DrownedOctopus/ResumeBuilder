"""Import: turning the AI's extraction from a resume's text into a draft Career Record.

The AI extracts content only; this module gives every item its ID, so IDs are always unique and
never depend on the AI. The draft is then validated like any Career Record.
"""

from __future__ import annotations

from typing import Any

from .career_record import CareerRecord, Position, Section, no_link_without_a_url
from .ids import Ids
from .interview import ProposedContact, ProposedPosition, ProposedSkillGroup, ProposedSkills

_CONTACT_FIELDS = ("name", "email", "phone", "location")


class MalformedReply(Exception):
    """The AI's reply isn't in the shape Import asked for."""


def build_draft(raw: Any, sections: list[Section], ids: Ids) -> dict:
    """The draft Career Record, as JSON data, from the AI's reply.

    sections are the Career Record's existing (empty) Sections: extracted Positions go into the one
    with the same name, and any other Section is added after them. New IDs come from ids, which knows
    the IDs already in use. Values aren't checked here; the
    caller validates the result, so a missing date or title is reported like any Career Record problem.
    """
    if not isinstance(raw, dict):
        raise MalformedReply()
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


def add_draft(record: CareerRecord, draft: CareerRecord, ids: Ids) -> None:
    """Add to record what the draft has and it doesn't, leaving everything already there as it is.

    Items are added as the Career Interview adds them, and get new IDs: record may have changed since the draft
    got its own. A Position already in the Section, by title, organization and start, isn't added again.
    """
    contact = {
        field: "" if getattr(record.contact, field).strip() else getattr(draft.contact, field)
        for field in _CONTACT_FIELDS
    }
    ProposedContact(**contact, links=draft.contact.links).save_into(record, ids)
    if not record.summary.strip():
        record.summary = draft.summary

    def key(section: Section, position: Position) -> tuple:
        return section.name.casefold(), position.title, position.organization, position.start

    present = {key(section, p) for section in record.sections for p in section.positions}
    for section in draft.sections:
        for p in section.positions:
            if key(section, p) not in present:
                ProposedPosition(
                    section=section.name, organization=p.organization, title=p.title, start=p.start, end=p.end,
                    tech_stack=p.tech_stack, link=p.link, highlights=[h.text for h in p.highlights],
                ).save_into(record, ids)
    groups = [ProposedSkillGroup(name=g.name, skills=[s.name for s in g.skills]) for g in draft.skill_groups if g.skills]
    if groups:
        ProposedSkills(skill_groups=groups).save_into(record, ids)


def _position(raw: dict, ids: Ids) -> dict:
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
        "tech_stack": _text(raw.get("tech_stack", "")),
        **_position_link(raw.get("link")),
        "highlights": [
            {"id": ids.new(f"{position_id.removeprefix('pos-')}-{n}", "hl-"), "text": _text(text)}
            for n, text in enumerate(_list(raw.get("highlights", [])), start=1)
        ],
    }


def _position_link(raw: Any) -> dict:
    """A Position's link, as {"link": ...}; nothing when the AI gave none, or one without a url to open."""
    raw = no_link_without_a_url(raw)
    if raw is None:
        return {}
    link = _object(raw)
    return {"link": {"label": _text(link.get("label", "")), "url": _text(link.get("url"))}}


def _skill_group(raw: dict, ids: Ids) -> dict:
    name = _text(raw.get("name"))
    return {
        "id": ids.new(name, "group-"),
        "name": name,
        "skills": [{"id": ids.new(_text(s), "skill-"), "name": _text(s)} for s in _list(raw.get("skills", []))],
    }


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
