"""Career Interview: the saved conversation, and checking the AI's turns in it.

The interview is saved after every step, so it can be left and resumed. The AI writes the interviewer's
messages and drafts items for the Career Record; a draft waits as the interview's proposal until the user
approves it (and it is saved to the Career Record) or rejects it.
"""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from .career_record import (
    CareerRecord,
    Highlight,
    Link,
    OptionalLink,
    Position,
    Section,
    Skill,
    SkillGroup,
    TechStack,
    month_range,
)
from .formatting import position_name
from .ids import Ids
from .validation import NonEmpty, Strict, Text, YearMonth, explain_errors


class Message(Strict):
    """One step of the conversation. A note records what happened to a draft, for the AI and the user."""

    speaker: Literal["interviewer", "user", "note"]
    text: NonEmpty


class ProposedPosition(Strict):
    """A Position drafted from the user's answers, filed under the Section named."""

    kind: Literal["position"] = "position"
    section: NonEmpty
    organization: Text = ""  # a personal project may have none
    title: NonEmpty
    start: YearMonth
    end: YearMonth | None = None  # None means "present"
    tech_stack: TechStack = ""
    link: OptionalLink = None
    highlights: list[NonEmpty] = Field(default_factory=list)

    @field_validator("end", mode="before")
    @classmethod
    def _present(cls, value: Any) -> Any:
        return None if isinstance(value, str) and value.strip().casefold() == "present" else value

    @field_validator("link", mode="before")
    @classmethod
    def _no_link_without_a_url(cls, value: Any) -> Any:
        """The AI may give an empty link rather than none; there's nothing to open, so it's taken as none."""
        if isinstance(value, dict) and not str(value.get("url") or "").strip():
            return None
        return value

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> ProposedPosition:
        if self.end is not None and month_range(self.end)[1] < month_range(self.start)[0]:
            raise ValueError(f"end date {self.end} is before start date {self.start}")
        return self

    @property
    def label(self) -> str:
        return f"Position {position_name(self)} ({self.section})"

    def save_into(self, record: CareerRecord, ids: Ids) -> None:
        section = next((s for s in record.sections if s.name.casefold() == self.section.casefold()), None)
        if section is None:
            section = Section(id=ids.new(self.section, ""), name=self.section)
            record.sections.append(section)
        position_id = ids.new(self.organization or self.title, "pos-")
        stem = position_id.removeprefix("pos-")
        section.positions.append(
            Position(
                id=position_id,
                organization=self.organization,
                title=self.title,
                start=self.start,
                end=self.end,
                tech_stack=self.tech_stack,
                link=self.link,
                highlights=[
                    Highlight(id=ids.new(f"{stem}-{n}", "hl-"), text=text)
                    for n, text in enumerate(self.highlights, start=1)
                ],
            )
        )


class ProposedContact(Strict):
    """Contact details drafted from the user's answers.

    They fill in the Career Record's: a detail the draft leaves empty keeps its saved value, and links are
    added to those saved, so drafting one new detail never wipes the others.
    """

    kind: Literal["contact"] = "contact"
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[Link] = Field(default_factory=list)

    label: ClassVar[str] = "contact details"

    def save_into(self, record: CareerRecord, ids: Ids) -> None:
        contact = record.contact
        for field in ("name", "email", "phone", "location"):
            if value := getattr(self, field).strip():
                setattr(contact, field, value)
        saved_urls = {link.url for link in contact.links}
        contact.links += [link for link in self.links if link.url not in saved_urls]


class ProposedSummary(Strict):
    """A default Summary drafted from the user's answers; it replaces the Career Record's."""

    kind: Literal["summary"] = "summary"
    summary: NonEmpty

    label: ClassVar[str] = "Summary"

    def save_into(self, record: CareerRecord, ids: Ids) -> None:
        record.summary = self.summary


class ProposedSkillGroup(Strict):
    name: NonEmpty
    skills: list[NonEmpty] = Field(min_length=1)


class ProposedSkills(Strict):
    """Skills drafted from the user's answers. They join the Skill Groups of the same name; repeats are skipped."""

    kind: Literal["skills"] = "skills"
    skill_groups: list[ProposedSkillGroup] = Field(min_length=1)

    label: ClassVar[str] = "Skills"

    def save_into(self, record: CareerRecord, ids: Ids) -> None:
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


class InterviewTarget(Strict):
    """What a Career Interview is aimed at, when not the whole Career Record: one Section, or one new Position
    in a Section. An aimed interview only adds Positions to that Section, never changing what's there."""

    kind: Literal["section", "position"]
    section: NonEmpty

    def allows(self, proposal: Proposal) -> bool:
        return isinstance(proposal, ProposedPosition) and proposal.section.casefold() == self.section.casefold()


class Interview(Strict):
    schema_version: Literal[1] = 1
    target: InterviewTarget | None = None  # None: the whole Career Record
    messages: list[Message] = Field(default_factory=list)
    proposal: Proposal | None = None
    finished: bool = False

    @property
    def for_one_position(self) -> bool:
        return self.target is not None and self.target.kind == "position"

    @property
    def closed(self) -> bool:
        """Whether the interview has done all it can: one aimed at a new Position closes once that's saved."""
        return self.for_one_position and self.finished

    @property
    def awaiting_interviewer(self) -> bool:
        """Whether it's the interviewer's turn: an AI failure left the user's last step unanswered."""
        return not self.closed and (not self.messages or self.messages[-1].speaker != "interviewer")

    @property
    def last_answer(self) -> str | None:
        """The user's last answer, if nothing has followed it yet."""
        if self.messages and self.messages[-1].speaker == "user":
            return self.messages[-1].text
        return None


class MalformedReply(Exception):
    """The AI's turn isn't in the shape the Career Interview asked for."""


class _Reply(Strict):
    message: NonEmpty
    proposal: Proposal | None = None
    finished: bool = False


def parse_turn(raw: Any) -> _Reply:
    try:
        return _Reply.model_validate(raw)
    except ValidationError:
        raise MalformedReply() from None


def validate_interview(raw: Any) -> tuple[Interview | None, list[str]]:
    try:
        return Interview.model_validate(raw), []
    except ValidationError as exc:
        return None, explain_errors(raw, exc, root="Career Interview")

