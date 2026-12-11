"""Career Interview: the saved conversation, and checking the AI's turns in it.

The interview is saved after every step, so it can be left and resumed. The AI writes the interviewer's
messages and drafts items for the Career Record; a draft waits as the interview's proposal until the user
approves it (and it is saved to the Career Record) or rejects it.
"""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from .career_record import CareerRecord, Highlight, Link, Position, Section, Skill, SkillGroup, month_range
from .ids import Ids
from .validation import NonEmpty, Strict, YearMonth, explain_errors


class Entry(Strict):
    """One step of the conversation. A note records what happened to a draft, for the AI and the user."""

    speaker: Literal["interviewer", "user", "note"]
    text: NonEmpty


class ProposedPosition(Strict):
    """A Position drafted from the user's answers, filed under the Section named."""

    kind: Literal["position"] = "position"
    section: NonEmpty
    organization: NonEmpty
    title: NonEmpty
    start: YearMonth
    end: YearMonth | None = None  # None means "present"
    highlights: list[NonEmpty] = Field(default_factory=list)

    @field_validator("end", mode="before")
    @classmethod
    def _present(cls, value: Any) -> Any:
        return None if isinstance(value, str) and value.strip().casefold() == "present" else value

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> ProposedPosition:
        if self.end is not None and month_range(self.end)[1] < month_range(self.start)[0]:
            raise ValueError(f"end date {self.end} is before start date {self.start}")
        return self

    @property
    def label(self) -> str:
        return f"Position {self.title}, {self.organization} ({self.section})"

    def save_into(self, record: CareerRecord) -> None:
        ids = Ids(_all_ids(record))
        section = next((s for s in record.sections if s.name.casefold() == self.section.casefold()), None)
        if section is None:
            section = Section(id=ids.new(self.section, ""), name=self.section)
            record.sections.append(section)
        position_id = ids.new(self.organization, "pos-")
        stem = position_id.removeprefix("pos-")
        section.positions.append(
            Position(
                id=position_id,
                organization=self.organization,
                title=self.title,
                start=self.start,
                end=self.end,
                highlights=[
                    Highlight(id=ids.new(f"{stem}-{n}", "hl-"), text=text)
                    for n, text in enumerate(self.highlights, start=1)
                ],
            )
        )


class ProposedContact(Strict):
    """Contact details drafted from the user's answers; they replace the Career Record's."""

    kind: Literal["contact"] = "contact"
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[Link] = Field(default_factory=list)

    label: ClassVar[str] = "contact details"

    def save_into(self, record: CareerRecord) -> None:
        record.contact = record.contact.model_validate(self.model_dump(exclude={"kind"}))


class ProposedSummary(Strict):
    """A default Summary drafted from the user's answers; it replaces the Career Record's."""

    kind: Literal["summary"] = "summary"
    summary: NonEmpty

    label: ClassVar[str] = "Summary"

    def save_into(self, record: CareerRecord) -> None:
        record.summary = self.summary


class ProposedSkillGroup(Strict):
    name: NonEmpty
    skills: list[NonEmpty] = Field(min_length=1)


class ProposedSkills(Strict):
    """Skills drafted from the user's answers. They join the Skill Groups of the same name; repeats are skipped."""

    kind: Literal["skills"] = "skills"
    skill_groups: list[ProposedSkillGroup] = Field(min_length=1)

    label: ClassVar[str] = "Skills"

    def save_into(self, record: CareerRecord) -> None:
        ids = Ids(_all_ids(record))
        for proposed in self.skill_groups:
            group = next((g for g in record.skill_groups if g.name.casefold() == proposed.name.casefold()), None)
            if group is None:
                group = SkillGroup(id=ids.new(proposed.name, "group-"), name=proposed.name)
                record.skill_groups.append(group)
            for name in proposed.skills:
                if all(skill.name.casefold() != name.casefold() for skill in group.skills):
                    group.skills.append(Skill(id=ids.new(name, "skill-"), name=name))


Proposal = Annotated[
    ProposedPosition | ProposedContact | ProposedSummary | ProposedSkills, Field(discriminator="kind")
]


class Interview(Strict):
    schema_version: Literal[1] = 1
    entries: list[Entry] = Field(default_factory=list)
    proposal: Proposal | None = None
    finished: bool = False

    @property
    def awaiting_interviewer(self) -> bool:
        """Whether it's the interviewer's turn: an AI failure left the user's last step unanswered."""
        return not self.entries or self.entries[-1].speaker != "interviewer"


class MalformedReply(Exception):
    """The AI's turn isn't in the shape the Career Interview asked for."""


class _Turn(Strict):
    message: NonEmpty
    proposal: Proposal | None = None
    finished: bool = False


def parse_turn(raw: Any) -> _Turn:
    try:
        return _Turn.model_validate(raw)
    except ValidationError:
        raise MalformedReply() from None


def validate_interview(raw: Any) -> tuple[Interview | None, list[str]]:
    try:
        return Interview.model_validate(raw), []
    except ValidationError as exc:
        return None, explain_errors(raw, exc, root="Career Interview")


def _all_ids(record: CareerRecord):
    for section in record.sections:
        yield section.id
        for position in section.positions:
            yield position.id
            yield from (h.id for h in position.highlights)
    for group in record.skill_groups:
        yield group.id
        yield from (s.id for s in group.skills)
