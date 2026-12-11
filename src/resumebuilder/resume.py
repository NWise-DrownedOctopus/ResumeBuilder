"""The Resume: a tailored selection from the Career Record, holding a frozen copy of everything it includes.

Every included item keeps the Career Record original's ID and the original's wording at the time it
was copied ("source"), so later edits to either side can be detected rather than applied silently.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from .career_record import OptionalLink, TechStack
from .validation import NonEmpty, Strict, Text, YearMonth, explain_errors, has_month

DEFAULT_WORD_TARGET = 550
"""Just under one page of the Word template, which held 567-617 words when filled and rendered in
LibreOffice. Only a guide, since the app can't count pages."""


class ResumeHighlight(Strict):
    id: NonEmpty
    text: NonEmpty
    source_text: str
    # Left out of the file when there is none, so hand-edited Resumes aren't cluttered with it.
    suggested_text: NonEmpty | None = Field(default=None, exclude_if=lambda value: value is None)
    """Reword's suggested wording, waiting for the user to accept, edit or reject it."""


class PositionSource(Strict):
    organization: str
    title: str
    start: str
    end: str | None
    tech_stack: TechStack = ""
    link: OptionalLink = None


def position_details(position) -> dict:
    """What a Resume copies of a Position, and compares to flag changes: everything but its ID and Highlights."""
    return {
        "organization": position.organization,
        "title": position.title,
        "start": position.start,
        "end": position.end,
        "tech_stack": position.tech_stack,
        "link": position.link.model_copy() if position.link else None,
    }


class ResumePosition(Strict):
    id: NonEmpty
    organization: Text = ""
    title: NonEmpty
    start: YearMonth
    end: YearMonth | None
    tech_stack: TechStack = ""
    link: OptionalLink = None
    source: PositionSource
    highlights: list[ResumeHighlight] = Field(default_factory=list)


class ResumeSection(Strict):
    id: NonEmpty
    name: NonEmpty
    source_name: str
    positions: list[ResumePosition] = Field(default_factory=list)

    @model_validator(mode="after")
    def _positions_newest_first(self) -> ResumeSection:
        self.sort_positions()
        return self

    def sort_positions(self) -> None:
        """Positions always run newest first: still running, then latest end date, then latest start date."""
        self.positions.sort(key=_recency, reverse=True)


def _recency(position: ResumePosition) -> tuple[str, str]:
    # A year-only date spans the whole year, as in the Career Record's date check:
    # it ends in December and starts in January.
    end = "9999-12" if position.end is None else _full(position.end, "12")
    return end, _full(position.start, "01")


def _full(year_month: str, month_if_missing: str) -> str:
    return year_month if has_month(year_month) else f"{year_month}-{month_if_missing}"


class ResumeSkill(Strict):
    id: NonEmpty
    name: NonEmpty
    source_name: str


class ResumeSkillGroup(Strict):
    id: NonEmpty
    name: NonEmpty
    source_name: str
    skills: list[ResumeSkill] = Field(default_factory=list)


class MatchSuggestion(Strict):
    """One item Match suggested adding, waiting for the user to accept or reject it."""

    kind: Literal["position", "highlight", "skill"]
    id: NonEmpty
    reason: NonEmpty


class Resume(Strict):
    schema_version: Literal[1] = 1
    name: NonEmpty
    job_posting: str | None = None
    summary: str = ""
    word_target: int = Field(default=DEFAULT_WORD_TARGET, gt=0)
    sections: list[ResumeSection] = Field(default_factory=list)
    skill_groups: list[ResumeSkillGroup] = Field(default_factory=list)
    match_suggestions: list[MatchSuggestion] = Field(default_factory=list)

    def find_position(self, position_id: str) -> ResumePosition | None:
        for section in self.sections:
            for position in section.positions:
                if position.id == position_id:
                    return position
        return None

    def highlights(self) -> Iterator[tuple[ResumePosition, ResumeHighlight]]:
        """Every included Highlight, with the Position it sits under."""
        for section in self.sections:
            for position in section.positions:
                for item in position.highlights:
                    yield position, item

    def find_highlight(self, highlight_id: str) -> ResumeHighlight | None:
        return next((item for _, item in self.highlights() if item.id == highlight_id), None)

    def word_count(self) -> int:
        """Words in everything this Resume puts on the page, apart from contact details, dates and links."""
        texts = [self.summary]
        for section in self.sections:
            texts.append(section.name)
            for position in section.positions:
                texts += [position.title, position.organization, position.tech_stack]
                texts += [h.text for h in position.highlights]
        for group in self.skill_groups:
            texts += [group.name, *(s.name for s in group.skills)]
        return sum(len(text.split()) for text in texts)


def validate_resume(raw: Any) -> tuple[Resume | None, list[str]]:
    try:
        return Resume.model_validate(raw), []
    except ValidationError as exc:
        return None, explain_errors(raw, exc, root="Resume")
