"""Match: checking the AI's suggestions against the Career Record, and showing the ones still waiting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError, field_validator

from .career_record import CareerRecord
from .formatting import position_name
from .resume import MatchSuggestion, Resume

KINDS = ("position", "highlight", "skill")


class MalformedReply(Exception):
    """The AI's reply isn't in the shape Match asked for."""


@dataclass
class Suggestion:
    """A suggestion waiting on the user, with what it refers to in words."""

    kind: str
    id: str
    label: str
    reason: str


class _Item(BaseModel):
    id: str
    reason: str

    @field_validator("id", "reason")
    @classmethod
    def _stripped(cls, value: str) -> str:
        return value.strip()


class _Reply(BaseModel):
    positions: list[_Item]
    highlights: list[_Item]
    skills: list[_Item]


def parse_reply(raw: Any, record: CareerRecord, resume: Resume) -> list[MatchSuggestion]:
    """The reply's suggestions, keeping only those that add something this Career Record has.

    Suggestions naming an item the Career Record doesn't have (or not of the kind claimed), already on
    the Resume, repeated, or without a reason are discarded: the AI may only select, never add.
    """
    try:
        reply = _Reply.model_validate(raw)
    except ValidationError:
        raise MalformedReply() from None
    addable = _addable(resume, record)
    suggestions, seen = [], set()
    for kind, items in zip(KINDS, (reply.positions, reply.highlights, reply.skills)):
        for item in items:
            key = (kind, item.id)
            if key in addable and item.reason and key not in seen:
                seen.add(key)
                suggestions.append(MatchSuggestion(kind=kind, id=item.id, reason=item.reason))
    return suggestions


def pending(resume: Resume, record: CareerRecord) -> list[Suggestion]:
    """The Resume's suggestions still worth deciding: not yet on it, and still in the Career Record."""
    addable = _addable(resume, record)
    return [
        Suggestion(s.kind, s.id, addable[(s.kind, s.id)], s.reason)
        for s in resume.match_suggestions
        if (s.kind, s.id) in addable
    ]


def _addable(resume: Resume, record: CareerRecord) -> dict[tuple[str, str], str]:
    """Each (kind, ID) in the Career Record that isn't on the Resume yet, with its label."""
    on_resume = included(resume)
    return {
        (kind, item_id): label
        for kind, labels in career_labels(record).items()
        for item_id, label in labels.items()
        if (kind, item_id) not in on_resume
    }


def career_labels(record: CareerRecord) -> dict[str, dict[str, str]]:
    """Every Position, Highlight and Skill in the Career Record by ID, in words."""
    labels: dict[str, dict[str, str]] = {kind: {} for kind in KINDS}
    for section in record.sections:
        for position in section.positions:
            labels["position"][position.id] = position_name(position)
            for highlight in position.highlights:
                labels["highlight"][highlight.id] = highlight.text
    for group in record.skill_groups:
        for skill in group.skills:
            labels["skill"][skill.id] = skill.name
    return labels


def included(resume: Resume) -> set[tuple[str, str]]:
    found = set()
    for section in resume.sections:
        for position in section.positions:
            found.add(("position", position.id))
            found.update(("highlight", h.id) for h in position.highlights)
    found.update(("skill", s.id) for g in resume.skill_groups for s in g.skills)
    return found
