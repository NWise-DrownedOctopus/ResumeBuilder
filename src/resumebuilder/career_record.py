"""The Career Record: its shape, and validation that reports problems in plain language."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import Field, ValidationError

from .formatting import position_name
from .validation import NonEmpty, Strict, Text, YearMonth, explain_errors, has_month

if TYPE_CHECKING:
    from .resume import ResumePosition


class Link(Strict):
    label: str = ""
    url: NonEmpty


def no_link_without_a_url(raw: Any) -> Any:
    """An AI-drafted link with no url has nothing to open, so it counts as no link (None)."""
    if isinstance(raw, dict) and not str(raw.get("url") or "").strip():
        return None
    return raw


class Contact(Strict):
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[Link] = Field(default_factory=list)


class Highlight(Strict):
    id: NonEmpty
    text: NonEmpty


def _left_out_when_empty(value) -> bool:
    return not value


# Optional details are left out of the file when empty, so a file that doesn't use them still loads in
# older versions, which reject fields they don't know.
TechStack = Annotated[Text, Field(exclude_if=_left_out_when_empty)]
"""What a Position was built with, as one line of free text such as "Python, PyGame"."""
OptionalLink = Annotated[Link | None, Field(exclude_if=_left_out_when_empty)]


class Position(Strict):
    id: NonEmpty
    organization: Text = ""  # a personal project may have none
    title: NonEmpty
    start: YearMonth
    end: YearMonth | None = None  # None means "present"
    tech_stack: TechStack = ""
    link: OptionalLink = None
    highlights: list[Highlight] = Field(default_factory=list)


class Section(Strict):
    id: NonEmpty
    name: NonEmpty
    positions: list[Position] = Field(default_factory=list)


class Skill(Strict):
    id: NonEmpty
    name: NonEmpty


class SkillGroup(Strict):
    id: NonEmpty
    name: NonEmpty
    skills: list[Skill] = Field(default_factory=list)


class CareerRecord(Strict):
    schema_version: Literal[1] = 1
    contact: Contact = Field(default_factory=Contact)
    summary: str = ""
    sections: list[Section]
    skill_groups: list[SkillGroup] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return (
            not any(section.positions for section in self.sections)
            and not self.skill_groups
            and not self.summary.strip()
            and not self.contact.name.strip()
        )

    # Finding an item by its ID: None if there is none; a Position or Skill with its parent.

    def find_section(self, section_id: str) -> Section | None:
        return next((s for s in self.sections if s.id == section_id), None)

    def find_position(self, position_id: str) -> tuple[Section, Position] | None:
        return next(((s, p) for s in self.sections for p in s.positions if p.id == position_id), None)

    def find_highlight(self, highlight_id: str) -> tuple[Position, Highlight] | None:
        return next(
            ((p, h) for s in self.sections for p in s.positions for h in p.highlights if h.id == highlight_id), None
        )

    def find_skill_group(self, group_id: str) -> SkillGroup | None:
        return next((g for g in self.skill_groups if g.id == group_id), None)

    def find_skill(self, skill_id: str) -> tuple[SkillGroup, Skill] | None:
        return next(((g, s) for g in self.skill_groups for s in g.skills if s.id == skill_id), None)


def empty_career_record() -> CareerRecord:
    return CareerRecord(
        sections=[
            Section(id="experience", name="Experience"),
            Section(id="education", name="Education"),
            Section(id="projects", name="Projects"),
        ]
    )


def validate_career_record(raw: Any) -> tuple[CareerRecord | None, list[str]]:
    """Validate parsed JSON. Returns the Career Record, or None and every problem found."""
    try:
        record = CareerRecord.model_validate(raw)
    except ValidationError as exc:
        return None, explain_errors(raw, exc, root="Career Record")
    problems = _check_ids(record) + _check_dates(record)
    return (None, problems) if problems else (record, [])


def _labelled_ids(record: CareerRecord):
    for section in record.sections:
        section_label = f'Section "{section.name}"'
        yield section.id, section_label
        for position in section.positions:
            position_label = f'{section_label} › Position "{position_name(position, " at ")}"'
            yield position.id, position_label
            for n, highlight in enumerate(position.highlights, start=1):
                yield highlight.id, f"{position_label} › Highlight {n}"
    for group in record.skill_groups:
        group_label = f'Skill Group "{group.name}"'
        yield group.id, group_label
        for skill in group.skills:
            yield skill.id, f'{group_label} › Skill "{skill.name}"'


def all_ids(record: CareerRecord):
    """Every ID the Career Record uses."""
    return (item_id for item_id, _ in _labelled_ids(record))


def _check_ids(record: CareerRecord) -> list[str]:
    first_use: dict[str, str] = {}
    problems = []
    for item_id, label in _labelled_ids(record):
        if item_id in first_use:
            problems.append(f'ID "{item_id}" is used by both {first_use[item_id]} and {label}; every ID must be unique')
        else:
            first_use[item_id] = label
    return problems


def month_range(value: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """The first and last month a date can mean: a year alone spans January to December."""
    year, _, month = value.partition("-")
    if month:
        return (int(year), int(month)), (int(year), int(month))
    return (int(year), 1), (int(year), 12)


def date_problem(position: Position) -> str | None:
    """What's wrong with a Position's dates, as a sentence naming them; None if they're fine."""
    if position.end is None:
        return None
    if has_month(position.start) != has_month(position.end):
        return (
            f"Start date {position.start} and end date {position.end} "
            "must both have a month, or both be a year only"
        )
    earliest_start, _ = month_range(position.start)
    _, latest_end = month_range(position.end)
    if latest_end < earliest_start:
        return f"End date {position.end} is before start date {position.start}"
    return None


def sort_newest_first(positions: list[Position] | list[ResumePosition]) -> None:
    """Sort Positions (of a Career Record or a Resume) newest first: still running, then latest end date, then
    latest start date. Positions that tie keep their order."""
    positions.sort(key=_recency, reverse=True)


def _recency(position) -> tuple[str, str]:
    # A year-only date spans the whole year, as in the date check: it ends in December and starts in January.
    end = "9999-12" if position.end is None else _full(position.end, "12")
    return end, _full(position.start, "01")


def _full(year_month: str, month_if_missing: str) -> str:
    return year_month if has_month(year_month) else f"{year_month}-{month_if_missing}"


def _check_dates(record: CareerRecord) -> list[str]:
    problems = []
    for section in record.sections:
        for position in section.positions:
            problem = date_problem(position)
            if problem:
                where = f'Section "{section.name}" › Position "{position_name(position, " at ")}"'
                problems.append(f"{where}: {problem[:1].lower()}{problem[1:]}")
    return problems
