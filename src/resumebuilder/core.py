"""The application core: everything ResumeBuilder does, independent of the web pages."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

from . import change_flags, docx_output, file_text, importing, match, reword
from .steps import Step, work_out_steps
from . import interview as interviewing
from pydantic import BaseModel, ValidationError

from .ai import AI, AIUnavailable
from .change_flags import ChangeFlag
from .formatting import counted, position_name
from .ids import Ids
from .interview import Interview, InterviewTarget, Message, validate_interview
from .career_record import (
    CareerRecord,
    Contact,
    Highlight,
    Position,
    Section,
    Skill,
    SkillGroup,
    all_ids,
    date_problem,
    sort_newest_first,
    empty_career_record,
    validate_career_record,
)
from .validation import field_problems
from .resume import (
    PositionSource,
    Resume,
    ResumeHighlight,
    ResumePosition,
    ResumeSection,
    ResumeSkill,
    ResumeSkillGroup,
    position_details,
    validate_resume,
)

CAREER_RECORD_FILE = "career-record.json"
IMPORT_DRAFT_FILE = "import-draft.json"
INTERVIEW_FILE = "interview.json"
RESUMES_FOLDER = "resumes"
_RESUME_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
T = TypeVar("T")


class CoreError(Exception):
    """Something the user asked for can't be done; the message says why, in plain language."""


class InvalidDraft(CoreError):
    """Import's extraction isn't a valid Career Record. problems lists every reason, naming each item.

    text is the text the extraction was made from, for the user to correct and import again.
    """

    def __init__(self, message: str, problems: list[str], text: str):
        super().__init__(message)
        self.problems = problems
        self.text = text


class InvalidEdit(CoreError):
    """An edit to the Career Record was refused, and nothing was saved.

    problems maps each field that was wrong to what's wrong with it, in plain language. A field is named by
    its path in the item edited, such as "name" or "links.1.url" (the second link's URL).
    """

    def __init__(self, problems: dict[str, str]):
        super().__init__("Nothing was saved: fix the problems shown, then save again.")
        self.problems = problems


@dataclass
class CareerRecordResult:
    """A loaded Career Record, or the plain-language problems that stopped it loading."""

    record: CareerRecord | None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.record is not None


@dataclass
class ResumeResult:
    """A loaded Resume, or the plain-language problems that stopped it loading."""

    id: str
    resume: Resume | None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.resume is not None

    @property
    def can_open(self) -> bool:
        """Whether the Resume has a page: its file name is a usable ID, even if its contents have problems."""
        return bool(_RESUME_ID.match(self.id))


@dataclass
class Length:
    """How long a Resume is, in words, against the target set for it: a rough guide to fitting the page."""

    words: int
    target: int


@dataclass(frozen=True)
class PositionFields:
    """A Position's details as its edit form gives them, before they are checked: text as typed, an end left
    blank for "still going", and a link as its label and URL (both blank for no link)."""

    title: str = ""
    organization: str = ""
    start: str = ""
    end: str = ""
    tech_stack: str = ""
    link_label: str = ""
    link_url: str = ""

    @classmethod
    def of(cls, position: Position) -> PositionFields:
        """A saved Position's details, as its edit form shows them."""
        return cls(
            title=position.title, organization=position.organization, start=position.start, end=position.end or "",
            tech_stack=position.tech_stack, link_label=position.link.label if position.link else "",
            link_url=position.link.url if position.link else "",
        )


@dataclass
class Deletion:
    """What deleting a Career Record item means, for the confirmation that asks first.

    what: the item, such as 'the Position "Support Engineer, Northwind Logistics"'. goes_with_it: what is
    deleted along with it, as a sentence, or "". resumes: the Resumes that include it, or anything in it.
    """

    what: str
    goes_with_it: str
    resumes: list[ResumeResult]


@dataclass
class GeneratedDocx:
    filename: str
    content: bytes


class ResumeBuilder:
    def __init__(
        self, data_dir: Path, template_path: Path | None = None, ai: AI | None = None, import_adds: bool = False
    ):
        """import_adds: let Import add to a Career Record that already has content, as the demo's sample import
        does. Otherwise it only fills an empty one."""
        self.data_dir = Path(data_dir)
        self.template_path = template_path
        self.ai = ai
        self.import_adds = import_adds

    @property
    def career_record_path(self) -> Path:
        return self.data_dir / CAREER_RECORD_FILE

    @property
    def resumes_dir(self) -> Path:
        return self.data_dir / RESUMES_FOLDER

    @property
    def import_draft_path(self) -> Path:
        return self.data_dir / IMPORT_DRAFT_FILE

    @property
    def interview_path(self) -> Path:
        return self.data_dir / INTERVIEW_FILE

    # --- Career Record ---------------------------------------------------------

    def load_career_record(self) -> CareerRecordResult:
        """Load and validate the Career Record, creating an empty one on first run.

        An existing file is never modified, even when it is invalid.
        """
        if not self.career_record_path.exists():
            self.data_dir.mkdir(parents=True, exist_ok=True)
            record = empty_career_record()
            _write_json_atomic(self.career_record_path, record.model_dump(mode="json"))
            return CareerRecordResult(record)

        raw, problem = _read_json(self.career_record_path)
        if problem:
            return CareerRecordResult(None, [problem])
        record, problems = validate_career_record(raw)
        return CareerRecordResult(record, problems)

    def is_first_time(self) -> bool:
        """Whether nothing has been started yet: an empty Career Record, no Import draft, no Career Interview.

        A Career Record with problems is not empty: it is someone's file that needs fixing.
        """
        result = self.load_career_record()
        return (
            result.ok
            and result.record.is_empty()
            and not self.import_draft_path.exists()
            and not self.interview_path.exists()
        )

    def _career_record(self) -> CareerRecord:
        result = self.load_career_record()
        if not result.ok:
            raise CoreError("Your Career Record has problems. Fix them first; they're listed on the Career Record page.")
        return result.record

    # --- Editing the Career Record ----------------------------------------------

    def edit_contact(
        self,
        name: str = "",
        email: str = "",
        phone: str = "",
        location: str = "",
        links: list[tuple[str, str]] = (),
    ) -> None:
        """Replace the Contact details. links are (label, URL) pairs; a pair with neither is left out."""
        contact = _valid_edit(Contact, {
            "name": name.strip(),
            "email": email.strip(),
            "phone": phone.strip(),
            "location": location.strip(),
            "links": [{"label": label.strip(), "url": url.strip()} for label, url in links],
        }, blank_rows=("links",))

        def change(record: CareerRecord) -> None:
            record.contact = contact

        self._edit_career_record(change)

    def edit_summary(self, summary: str) -> None:
        """Replace the default Summary, which new Resumes start from. Existing Resumes keep their own."""

        def change(record: CareerRecord) -> None:
            record.summary = summary.strip()

        self._edit_career_record(change)

    def add_position(self, section_id: str, fields: PositionFields) -> str:
        """Add a Position, with no Highlights yet, to a Section. An end left blank means "present". Returns its ID."""
        details = _position_edit(fields)

        def change(record: CareerRecord) -> str:
            section = _find_career_section(record, section_id)
            new_id = self._ids_in_use(record).new(details["organization"] or details["title"], "pos-")
            section.positions.append(Position(id=new_id, **details))
            return new_id

        return self._edit_career_record(change)

    def edit_position(self, position_id: str, fields: PositionFields, section_id: str | None = None) -> None:
        """Replace a Position's details, keeping its ID and Highlights; with section_id, also move it there.

        Resumes that include it keep their frozen copy and show it as changed.
        """
        details = _position_edit(fields)

        def change(record: CareerRecord) -> None:
            section, position = _find_career_position(record, position_id)
            for name, value in details.items():
                setattr(position, name, value)
            if section_id is not None:
                _move_position(record, section, position, section_id)

        self._edit_career_record(change)

    def move_position(self, position_id: str, section_id: str) -> None:
        """File a Position under another Section, with its Highlights. Resumes keep it where they have it."""

        def change(record: CareerRecord) -> None:
            section, position = _find_career_position(record, position_id)
            _move_position(record, section, position, section_id)

        self._edit_career_record(change)

    def delete_position(self, position_id: str) -> None:
        """Delete a Position and its Highlights. Resumes that include it keep their copy and show it as deleted.

        Ask first (deletion), so the user knows what the deletion affects.
        """

        def change(record: CareerRecord) -> None:
            section, position = _find_career_position(record, position_id)
            section.positions.remove(position)

        self._edit_career_record(change)

    def add_highlight(self, position_id: str, text: str) -> str:
        """Add a Highlight at the end of a Position's Highlights. Returns its ID."""
        highlight = _highlight_edit(text)

        def change(record: CareerRecord) -> str:
            _, position = _find_career_position(record, position_id)
            stem = position.id.removeprefix("pos-")
            new_id = self._ids_in_use(record).new(f"{stem}-{len(position.highlights) + 1}", "hl-")
            position.highlights.append(Highlight(id=new_id, text=highlight.text))
            return new_id

        return self._edit_career_record(change)

    def edit_highlight(self, highlight_id: str, text: str) -> None:
        """Replace a Highlight's text, keeping its ID and place. Resumes that include it show it as changed."""
        highlight = _highlight_edit(text)

        def change(record: CareerRecord) -> None:
            _find_career_highlight(record, highlight_id)[1].text = highlight.text

        self._edit_career_record(change)

    def delete_highlight(self, highlight_id: str) -> None:
        """Delete a Highlight. Resumes that include it keep their copy and show it as deleted.

        Ask first (deletion), so the user knows what the deletion affects.
        """

        def change(record: CareerRecord) -> None:
            position, highlight = _find_career_highlight(record, highlight_id)
            position.highlights.remove(highlight)

        self._edit_career_record(change)

    def move_career_highlight(self, highlight_id: str, by: int) -> None:
        """Move a Highlight up (by < 0) or down within its Position, stopping at either end.

        Existing Resumes keep their own order (their Order step); only Highlights they include later land by
        the new order.
        """

        def change(record: CareerRecord) -> None:
            position, _ = _find_career_highlight(record, highlight_id)
            _move(position.highlights, highlight_id, by)

        self._edit_career_record(change)

    def add_section(self, name: str) -> str:
        """Add a Section, with no Positions yet, after the others. Returns its ID."""
        name = _valid_name(Section, name)

        def change(record: CareerRecord) -> str:
            _require_unused_section_name(record, name)
            new_id = self._ids_in_use(record).new(name, "")
            record.sections.append(Section(id=new_id, name=name))
            return new_id

        return self._edit_career_record(change)

    def rename_section(self, section_id: str, name: str) -> None:
        """Rename a Section, keeping its ID. Resumes that include it keep their copy and show it as changed."""
        name = _valid_name(Section, name)

        def change(record: CareerRecord) -> None:
            section = _find_career_section(record, section_id)
            _require_unused_section_name(record, name, section_id)
            section.name = name

        self._edit_career_record(change)

    def delete_section(self, section_id: str) -> None:
        """Delete a Section with its Positions and their Highlights. Resumes that include any of them keep their
        copy and show the Section as deleted. Ask first (deletion): it names the Resumes that include it."""

        def change(record: CareerRecord) -> None:
            record.sections.remove(_find_career_section(record, section_id))

        self._edit_career_record(change)

    def move_career_section(self, section_id: str, by: int) -> None:
        """Move a Section up (by < 0) or down the Career Record, stopping at either end.

        Only where newly included items land in a Resume follows; existing Resumes keep their own order.
        """

        def change(record: CareerRecord) -> None:
            _find_career_section(record, section_id)
            _move(record.sections, section_id, by)

        self._edit_career_record(change)

    def add_skill_group(self, name: str) -> str:
        """Add a Skill Group, with no Skills yet, after the others. Returns its ID."""
        name = _valid_name(SkillGroup, name)

        def change(record: CareerRecord) -> str:
            new_id = self._ids_in_use(record).new(name, "group-")
            record.skill_groups.append(SkillGroup(id=new_id, name=name))
            return new_id

        return self._edit_career_record(change)

    def rename_skill_group(self, group_id: str, name: str) -> None:
        """Rename a Skill Group, keeping its ID. Resumes that include it show it as changed."""
        name = _valid_name(SkillGroup, name)

        def change(record: CareerRecord) -> None:
            _find_career_skill_group(record, group_id).name = name

        self._edit_career_record(change)

    def delete_skill_group(self, group_id: str) -> None:
        """Delete a Skill Group with its Skills. Resumes that include any of them keep their copy and show the
        group as deleted. Ask first (deletion): it names the Resumes that include it."""

        def change(record: CareerRecord) -> None:
            record.skill_groups.remove(_find_career_skill_group(record, group_id))

        self._edit_career_record(change)

    def move_skill_group(self, group_id: str, by: int) -> None:
        """Move a Skill Group up (by < 0) or down, stopping at either end. Existing Resumes keep their order."""

        def change(record: CareerRecord) -> None:
            _find_career_skill_group(record, group_id)
            _move(record.skill_groups, group_id, by)

        self._edit_career_record(change)

    def add_skill(self, group_id: str, name: str) -> str:
        """Add a Skill at the end of a Skill Group. Returns its ID."""
        name = _valid_name(Skill, name)

        def change(record: CareerRecord) -> str:
            group = _find_career_skill_group(record, group_id)
            new_id = self._ids_in_use(record).new(name, "skill-")
            group.skills.append(Skill(id=new_id, name=name))
            return new_id

        return self._edit_career_record(change)

    def rename_skill(self, skill_id: str, name: str) -> None:
        """Rename a Skill, keeping its ID. Resumes that include it show it as changed."""
        name = _valid_name(Skill, name)

        def change(record: CareerRecord) -> None:
            _, skill = _find_career_skill(record, skill_id)
            skill.name = name

        self._edit_career_record(change)

    def delete_skill(self, skill_id: str) -> None:
        """Delete a Skill. Resumes that include it keep their copy and show it as deleted."""

        def change(record: CareerRecord) -> None:
            group, skill = _find_career_skill(record, skill_id)
            group.skills.remove(skill)

        self._edit_career_record(change)

    def move_skill(self, skill_id: str, by: int) -> None:
        """Move a Skill up (by < 0) or down within its Skill Group, stopping at either end. Existing Resumes keep
        their order."""

        def change(record: CareerRecord) -> None:
            group, _ = _find_career_skill(record, skill_id)
            _move(group.skills, skill_id, by)

        self._edit_career_record(change)

    def resumes_including(self, item_id: str) -> list[ResumeResult]:
        """The Resumes that include a Career Record item of any kind, or anything inside it, by name.

        For a delete confirmation: a Section counts as included wherever one of its Positions or Highlights
        is, and a Skill Group wherever one of its Skills is. Resumes whose files have problems aren't counted.
        """
        item = _find_career_item(self._career_record(), item_id)
        affected = set(_ids_in(item.model_dump(mode="json")))
        return [r for r in self.list_resumes() if r.ok and affected & {i.id for i in _items_of(r.resume)}]

    def deletion(self, item_id: str) -> Deletion:
        """What deleting a Career Record item of any kind would delete, and which Resumes include it, to ask first."""
        item = _find_career_item(self._career_record(), item_id)
        return Deletion(_what(item), _goes_with_it(item), self.resumes_including(item_id))

    def _edit_career_record(self, change: Callable[[CareerRecord], T]) -> T:
        """Apply one edit to the Career Record, then validate and save the whole of it. Returns what the edit
        returns, such as a new item's ID.

        Every editing operation goes through here. If the Career Record has problems, or would have after the
        edit, the edit is refused and the file is left exactly as it was. Positions are saved newest first in
        each Section, as a Resume shows them: they have no order of their own.
        """
        record = self._career_record()
        result = change(record)
        for section in record.sections:
            sort_newest_first(section.positions)
        saved, problems = validate_career_record(record.model_dump(mode="json"))
        if problems:
            raise CoreError("Nothing was saved, because your Career Record would have problems: " + "; ".join(problems))
        _write_json_atomic(self.career_record_path, saved.model_dump(mode="json"))
        return result

    # --- Import ----------------------------------------------------------------

    def import_text(self, text: str) -> CareerRecord:
        """Ask the AI to extract a draft Career Record from a resume's text, replacing any earlier draft.

        The Career Record isn't changed: the draft waits for the user to accept or discard it. If the AI
        can't be reached, replies with something unusable, or extracts something that isn't a valid
        Career Record, no draft is saved.
        """
        text = text.strip()
        if not text:
            raise CoreError("Paste the text of your resume or CV first.")
        record = self._record_import_may_fill()
        if self.ai is None:
            raise CoreError("The AI isn't set up, so Import is unavailable.")
        try:
            raw = self.ai.extract_career_record(text)
        except AIUnavailable as exc:
            raise CoreError(f"Import didn't run: {exc} Nothing was changed.") from None
        try:
            draft_data = importing.build_draft(raw, record.sections, self._ids_in_use(record))
        except importing.MalformedReply:
            raise CoreError(
                "The AI's reply couldn't be understood, so Import didn't run. Nothing was changed; try again."
            ) from None
        draft, problems = validate_career_record(draft_data)
        if problems:
            raise InvalidDraft(
                "The AI's extraction isn't a complete Career Record, so it wasn't kept. Nothing was changed. "
                "Add what's missing to the text and import again:",
                problems,
                text,
            )
        _write_json_atomic(self.import_draft_path, draft.model_dump(mode="json"))
        return draft

    def import_file(self, filename: str, data: bytes) -> CareerRecord:
        """Import from a .docx or PDF file: its text is extracted locally, then imported like pasted text.

        The file itself is never saved; only its text is passed on. If the extraction isn't a valid Career
        Record, InvalidDraft carries the file's text, for the user to correct and import as pasted text.
        """
        if not filename:
            raise CoreError("Choose a .docx or PDF file to import first.")
        self._record_import_may_fill()
        try:
            text = file_text.extract_text(filename, data)
        except file_text.Unsupported:
            raise CoreError(
                f"{filename} isn't a file Import can read: only .docx and PDF files are supported. "
                "Save it as one of those, or paste its text instead."
            ) from None
        except file_text.Unreadable as exc:
            raise CoreError(
                f"{filename} couldn't be read as a {exc.kind} file, so Import didn't run. Nothing was changed. "
                "Check that it opens, or paste its text instead."
            ) from None
        if not text:
            raise CoreError(
                f"{filename} has no text Import can read: a scanned resume is a picture of text, not text. "
                "Nothing was changed; paste the resume's text instead."
            )
        try:
            return self.import_text(text)
        except InvalidDraft as exc:
            raise InvalidDraft(
                "The AI's extraction isn't a complete Career Record, so it wasn't kept. Nothing was changed. "
                f"The text read from {filename} is in the box below: add what's missing and import it:",
                exc.problems,
                text,
            ) from None

    def load_import_draft(self) -> CareerRecord | None:
        """The Import draft waiting to be accepted or discarded, if there is one."""
        if not self.import_draft_path.exists():
            return None
        raw, problem = _read_json(self.import_draft_path)
        draft, problems = validate_career_record(raw) if problem is None else (None, [problem])
        if problems:
            raise CoreError("The Import draft has problems; discard it and import again: " + "; ".join(problems))
        return draft

    def accept_import(self) -> None:
        """Make the Import draft the Career Record. Refused if the Career Record has gained content since, unless
        Import may add to it: then what the draft has and the Career Record doesn't is added."""
        draft = self.load_import_draft()
        if draft is None:
            raise CoreError("There is no Import draft to accept; import your resume's text first.")
        if self.import_adds:
            self._edit_career_record(lambda record: importing.add_draft(record, draft, self._ids_in_use(record)))
        else:
            self._record_import_may_fill()
            _write_json_atomic(self.career_record_path, draft.model_dump(mode="json"))
        self.import_draft_path.unlink()

    def discard_import(self) -> None:
        """Throw away the Import draft, if there is one. The Career Record is untouched."""
        self.import_draft_path.unlink(missing_ok=True)

    def _record_import_may_fill(self) -> CareerRecord:
        """The Career Record, refusing unless it is empty: Import only fills an empty one, unless it may add."""
        record = self._career_record()
        if not record.is_empty() and not self.import_adds:
            raise CoreError(
                "Import only fills an empty Career Record, and yours already has content. Importing now could "
                "duplicate or contradict what's there; add to it by editing the file instead."
            )
        return record

    # --- Career Interview ------------------------------------------------------

    def load_interview(self) -> Interview | None:
        """The Career Interview in progress, if there is one."""
        if not self.interview_path.exists():
            return None
        raw, problem = _read_json(self.interview_path)
        interview, problems = validate_interview(raw) if problem is None else (None, [problem])
        if problems:
            raise CoreError(
                "The saved Career Interview has problems; end it and start again (everything you approved is "
                "kept in your Career Record): " + "; ".join(problems)
            )
        return interview

    def start_interview(self, section: str | None = None, new_position: bool = False) -> Interview:
        """Start a Career Interview, or carry on with the one in progress. The interviewer asks first.

        With no section, it covers the whole Career Record. Given a section, it only adds Positions to that
        Section (made if the Career Record has no Section of that name); with new_position, just one.
        """
        if self.ai is None:
            raise CoreError("The AI isn't set up, so the Career Interview is unavailable.")
        target = self._interview_target(section, new_position)
        interview = self.load_interview()
        if interview is None:
            interview = Interview(target=target)
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self._save_interview(interview)
        elif interview.target != target:
            raise CoreError(
                "A Career Interview is already in progress; carry on with it, or end it first to start one with a "
                "different aim (everything you approved stays in your Career Record)."
            )
        if interview.awaiting_interviewer:
            return self._interviewer_turn(interview)
        return interview

    def answer_interview(self, text: str) -> Interview:
        """Give the interviewer the user's answer, and get its next message."""
        text = text.strip()
        if not text:
            raise CoreError("Type your answer first.")
        interview = self._interview()
        if interview.closed:
            raise CoreError("This Career Interview has saved its new Position; end it, and start another to add more.")
        if interview.proposal is not None:
            raise CoreError("Approve or reject the draft first; to change it, reject it and say what to change.")
        if interview.awaiting_interviewer:
            raise CoreError("The interviewer hasn't replied to your last step yet; ask it again first.")
        interview.messages.append(Message(speaker="user", text=text))
        self._save_interview(interview)
        return self._interviewer_turn(interview)

    def approve_proposal(self) -> Interview:
        """Save the interviewer's draft to the Career Record straight away, then carry on the interview."""
        interview = self._interview()
        proposal = interview.proposal
        if proposal is None:
            raise CoreError("There is no draft waiting for approval.")
        record = self._career_record()
        proposal.save_into(record, self._ids_in_use(record))
        saved, problems = validate_career_record(record.model_dump(mode="json"))
        if problems:
            raise CoreError("The draft couldn't be saved to your Career Record: " + "; ".join(problems))
        _write_json_atomic(self.career_record_path, saved.model_dump(mode="json"))
        interview.proposal = None
        interview.messages.append(Message(speaker="note", text=f"Approved and saved to the Career Record: {proposal.label}."))
        if interview.for_one_position:
            interview.finished = True  # its one Position is saved: nothing is left to ask
        self._save_interview(interview)
        return interview if interview.closed else self._interviewer_turn(interview)

    def reject_proposal(self, what_to_change: str = "") -> Interview:
        """Throw away the interviewer's draft, telling it what to change if the user said, and carry on."""
        interview = self._interview()
        if interview.proposal is None:
            raise CoreError("There is no draft waiting for approval.")
        interview.messages.append(Message(speaker="note", text=f"Rejected, not saved: {interview.proposal.label}."))
        interview.proposal = None
        if what_to_change.strip():
            interview.messages.append(Message(speaker="user", text=what_to_change.strip()))
        self._save_interview(interview)
        return self._interviewer_turn(interview)

    def retry_interview(self) -> Interview:
        """Ask the interviewer again for the reply an AI failure left missing."""
        interview = self._interview()
        if not interview.awaiting_interviewer:
            return interview
        return self._interviewer_turn(interview)

    def end_interview(self) -> None:
        """End the Career Interview. Everything approved is already in the Career Record and stays there."""
        self.interview_path.unlink(missing_ok=True)

    def _interview_target(self, section: str | None, new_position: bool) -> InterviewTarget | None:
        if section is None or not section.strip():
            if new_position:
                raise CoreError("Choose the Section the new Position goes in.")
            return None
        name = section.strip()
        existing = next((s.name for s in self._career_record().sections if s.name.casefold() == name.casefold()), None)
        return InterviewTarget(kind="position" if new_position else "section", section=existing or name)

    def _interview(self) -> Interview:
        interview = self.load_interview()
        if interview is None:
            raise CoreError("There is no Career Interview in progress; start one from the Career Record page.")
        return interview

    def _interviewer_turn(self, interview: Interview) -> Interview:
        """Ask the AI for the interviewer's next message, and save it. On failure, the interview is unchanged."""
        record = self._career_record()
        if self.ai is None:
            raise CoreError("The AI isn't set up, so the Career Interview is unavailable.")
        conversation = [entry.model_dump() for entry in interview.messages]
        try:
            target = interview.target.model_dump() if interview.target else None
            raw = self.ai.interview_turn(conversation, record, target)
        except AIUnavailable as exc:
            raise CoreError(f"The Career Interview couldn't go on: {exc} Nothing you said or approved was lost.") from None
        try:
            turn = interviewing.parse_turn(raw)
        except interviewing.MalformedReply:
            raise CoreError(
                "The AI's reply couldn't be understood. Nothing you said or approved was lost; try again."
            ) from None
        if interview.target and turn.proposal and not interview.target.allows(turn.proposal):
            raise CoreError(
                f"The interviewer drafted {turn.proposal.label}, but this Career Interview only adds Positions to "
                f"{interview.target.section}. Nothing you said or approved was lost; try again."
            )
        interview.messages.append(Message(speaker="interviewer", text=turn.message))
        interview.proposal = turn.proposal
        interview.finished = turn.finished and not interview.for_one_position  # that finishes once its Position is saved
        self._save_interview(interview)
        return interview

    def _save_interview(self, interview: Interview) -> None:
        # A whole-record interview is saved without a target, in the shape older versions load.
        _write_json_atomic(
            self.interview_path,
            interview.model_dump(mode="json", exclude={"target"} if interview.target is None else None),
        )

    def _ids_in_use(self, record: CareerRecord) -> Ids:
        """IDs for new Career Record items, avoiding those of its items and of items saved Resumes remember.

        A Resume keeps the ID of an item deleted from the Career Record, to flag it as deleted; a new item
        reusing that ID would pass for the deleted one.
        """
        ids = Ids(all_ids(record))
        for path in self._resume_files().values():
            raw, problem = _read_json(path)
            if problem is None:
                ids.used.update(_ids_in(raw))
        return ids

    # --- Resumes ---------------------------------------------------------------

    def list_resumes(self) -> list[ResumeResult]:
        """Every Resume file in the data folder: valid ones by name, then any with problems."""
        results = []
        for path in self._resume_files().values():
            if _RESUME_ID.match(path.stem):
                results.append(self.load_resume(path.stem))
            else:
                problem = (
                    f"{path.name} can't be opened because of its file name: rename it using only "
                    "lowercase letters, digits and hyphens, such as acme-data-engineer.json"
                )
                results.append(ResumeResult(path.stem, None, [problem]))
        return sorted(results, key=lambda r: (not r.ok, r.resume.name.lower() if r.ok else r.id.lower()))

    def load_resume(self, resume_id: str) -> ResumeResult:
        path = self._resume_path(resume_id)
        if not path.exists():
            raise CoreError(f'There is no Resume "{resume_id}".')
        raw, problem = _read_json(path)
        if problem:
            return ResumeResult(resume_id, None, [problem])
        resume, problems = validate_resume(raw)
        return ResumeResult(resume_id, resume, problems)

    def create_resume(self, name: str, job_posting: str | None = None) -> str:
        """Create a Resume, starting from the Career Record's default Summary. Returns its ID."""
        name = name.strip()
        if not name:
            raise CoreError("Give the Resume a name.")
        record = self._career_record()
        resume = Resume(name=name, job_posting=(job_posting or "").strip() or None, summary=record.summary)
        resume_id = self._new_resume_id(name)
        self.resumes_dir.mkdir(parents=True, exist_ok=True)
        self._save_resume(resume_id, resume)
        return resume_id

    def duplicate_resume(self, resume_id: str) -> str:
        """Copy a Resume, Job Posting and all, into a new independent file. Returns the copy's ID."""
        copy = self._resume(resume_id).model_copy(deep=True)
        copy.name = f"{copy.name} (copy)"
        copy_id = self._new_resume_id(copy.name)
        self._save_resume(copy_id, copy)
        return copy_id

    def delete_resume(self, resume_id: str) -> None:
        """Delete a Resume's file. Works even when the file has problems, including an unusable file name.

        Only a file actually listed in the Resumes folder can be deleted, so an ID can never reach outside it.
        """
        existing = self._resume_files()
        if resume_id not in existing:
            raise CoreError(f'There is no Resume "{resume_id}".')
        existing[resume_id].unlink()

    def set_summary(self, resume_id: str, summary: str) -> None:
        resume = self._resume(resume_id)
        resume.summary = summary.strip()
        self._save_resume(resume_id, resume)

    def set_job_posting(self, resume_id: str, job_posting: str) -> None:
        resume = self._resume(resume_id)
        job_posting = job_posting.strip() or None
        if job_posting != resume.job_posting:
            # Match's reasons and Reword's wordings were aimed at the old Job Posting.
            resume.match_suggestions = []
            for _, item in resume.highlights():
                item.suggested_text = None
        resume.job_posting = job_posting
        self._save_resume(resume_id, resume)

    def set_position_included(self, resume_id: str, position_id: str, included: bool) -> None:
        """Tick or untick a Position. Ticking includes all of its Highlights; untick the ones you don't want."""
        record, resume = self._career_record(), self._resume(resume_id)
        _find_career_position(record, position_id)
        existing = resume.find_position(position_id)
        if included and existing is None:
            _add_position(resume, record, position_id, with_highlights=True)
        elif not included and existing is not None:
            for resume_section in resume.sections:
                resume_section.positions = [p for p in resume_section.positions if p.id != position_id]
            resume.sections = [s for s in resume.sections if s.positions]
        else:
            return
        self._save_resume(resume_id, resume)

    def set_highlight_included(self, resume_id: str, highlight_id: str, included: bool) -> None:
        record, resume = self._career_record(), self._resume(resume_id)
        position, highlight = _find_career_highlight(record, highlight_id)
        resume_position = resume.find_position(position.id)
        if resume_position is None:
            raise CoreError(f'Tick the Position "{position_name(position, " at ")}" before its Highlights.')
        already = any(h.id == highlight_id for h in resume_position.highlights)
        if included and not already:
            _add_highlight(resume, record, highlight_id)
        elif not included and already:
            resume_position.highlights = [h for h in resume_position.highlights if h.id != highlight_id]
        else:
            return
        self._save_resume(resume_id, resume)

    def set_skill_included(self, resume_id: str, skill_id: str, included: bool) -> None:
        record, resume = self._career_record(), self._resume(resume_id)
        group, skill = _find_career_skill(record, skill_id)
        resume_group = next((g for g in resume.skill_groups if g.id == group.id), None)
        already = resume_group is not None and any(s.id == skill_id for s in resume_group.skills)
        if included and not already:
            _add_skill(resume, record, skill_id)
        elif not included and already:
            resume_group.skills = [s for s in resume_group.skills if s.id != skill_id]
            resume.skill_groups = [g for g in resume.skill_groups if g.skills]
        else:
            return
        self._save_resume(resume_id, resume)

    def set_word_target(self, resume_id: str, target: int) -> None:
        if target < 1:
            raise CoreError("The word target must be at least 1.")
        resume = self._resume(resume_id)
        resume.word_target = target
        self._save_resume(resume_id, resume)

    def length(self, resume_id: str) -> Length:
        resume = self._resume(resume_id)
        return Length(words=resume.word_count(), target=resume.word_target)

    def steps(self, resume_id: str) -> list[Step]:
        """The Resume page's seven steps in order, each with its status line.

        A Career Record with problems doesn't stop this: only the lines that need it say so.
        """
        resume, career = self._resume(resume_id), self.load_career_record()
        return work_out_steps(resume, career.record, self._why_ai_unavailable(resume, "Match"))

    def move_section(self, resume_id: str, section_id: str, by: int) -> None:
        """Move a Section up (negative) or down (positive) on this Resume only."""
        resume = self._resume(resume_id)
        if not any(s.id == section_id for s in resume.sections):
            raise CoreError(f'This Resume has no Section with ID "{section_id}".')
        _move(resume.sections, section_id, by)
        self._save_resume(resume_id, resume)

    def move_highlight(self, resume_id: str, highlight_id: str, by: int) -> None:
        """Move a Highlight up (negative) or down (positive) within its Position, on this Resume only."""
        resume = self._resume(resume_id)
        position = next(
            (p for s in resume.sections for p in s.positions if any(h.id == highlight_id for h in p.highlights)),
            None,
        )
        if position is None:
            raise CoreError(f'This Resume has no Highlight with ID "{highlight_id}".')
        _move(position.highlights, highlight_id, by)
        self._save_resume(resume_id, resume)

    def reword_highlight(self, resume_id: str, highlight_id: str, text: str) -> None:
        """Change a Highlight's wording on this Resume only; the Career Record and other Resumes keep theirs."""
        text = text.strip()
        if not text:
            raise CoreError("A Highlight can't be empty. To leave it off this Resume, untick it instead.")
        resume = self._resume(resume_id)
        _set_wording(_resume_highlight(resume, highlight_id), text)
        self._save_resume(resume_id, resume)

    def save_highlight_back(self, resume_id: str, highlight_id: str) -> None:
        """Make this Resume's wording of a Highlight the Career Record's, replacing the original's text.

        This Resume's copy is then current. Other Resumes keep their own copies and are flagged as changed.
        Any newer Career Record wording of the Highlight is replaced too: the user chose this wording.
        """
        record, resume = self._career_record(), self._resume(resume_id)
        item = _resume_highlight(resume, highlight_id)
        original = _original_highlight(record, highlight_id, "there is nothing to save it back to")
        # Change just this text in the data as written, so the rest of a hand-edited file keeps its content
        # (no defaults filled in or fields reordered); only its layout is rewritten.
        raw, _ = _read_json(self.career_record_path)
        for section in raw["sections"]:
            for position in section.get("positions", []):
                for highlight in position.get("highlights", []):
                    if highlight["id"] == original.id:
                        highlight["text"] = item.text
        _write_json_atomic(self.career_record_path, raw)
        item.source_text = item.text
        self._save_resume(resume_id, resume)

    def revert_highlight(self, resume_id: str, highlight_id: str) -> None:
        """Drop this Resume's wording of a Highlight and take the Career Record's current text."""
        record, resume = self._career_record(), self._resume(resume_id)
        item = _resume_highlight(resume, highlight_id)
        original = _original_highlight(record, highlight_id, "there is no wording to go back to")
        _set_wording(item, original.text)
        item.source_text = original.text
        self._save_resume(resume_id, resume)

    def change_flags(self, resume_id: str) -> list[ChangeFlag]:
        """Included items whose Career Record original changed or was deleted since they were copied."""
        return change_flags.find_changes(self._resume(resume_id), self._career_record())

    def open_change_flag_counts(self) -> dict[str, int]:
        """How many change flags wait for review on each Resume that loads, by Resume ID.

        Empty while the Career Record has problems, since nothing can be compared with it.
        """
        career = self.load_career_record()
        if not career.ok:
            return {}
        return {
            r.id: len(change_flags.find_changes(r.resume, career.record)) for r in self.list_resumes() if r.ok
        }

    def accept_change(self, resume_id: str, item_id: str, discard_rewording: bool = False) -> None:
        """Take the Career Record's wording for a flagged item; for a deleted original, remove the item.

        A copy reworded for this Resume is only overwritten when discard_rewording is set.
        """
        record, resume = self._career_record(), self._resume(resume_id)
        try:
            change_flags.accept_change(resume, record, item_id, discard_rewording)
        except change_flags.NotFlagged:
            raise CoreError(f'"{item_id}" has no change to accept on this Resume.') from None
        except change_flags.WouldDiscardRewording:
            raise CoreError(
                f'"{item_id}" was reworded for this Resume. Accepting the Career Record\'s wording '
                "discards that rewording; confirm to go ahead."
            ) from None
        self._save_resume(resume_id, resume)

    # --- Match -----------------------------------------------------------------

    def match(self, resume_id: str) -> list[match.Suggestion]:
        """Ask the AI which Career Record items suit the Job Posting, replacing earlier suggestions.

        Nothing is ticked: the suggestions wait for the user to accept or reject them. If the AI can't
        be reached or replies with something unusable, nothing is saved.
        """
        record, resume = self._career_record(), self._resume(resume_id)
        why_not = self._why_ai_unavailable(resume, "Match")
        if why_not:
            raise CoreError(why_not)
        try:
            raw = self.ai.match(resume.job_posting, record)
        except AIUnavailable as exc:
            raise CoreError(f"Match didn't run: {exc} Nothing was changed.") from None
        try:
            resume.match_suggestions = match.parse_reply(raw, record, resume)
        except match.MalformedReply:
            raise CoreError(
                "The AI's reply couldn't be understood, so Match didn't run. Nothing was changed; try again."
            ) from None
        self._save_resume(resume_id, resume)
        return match.pending(resume, record)

    def why_match_unavailable(self, resume_id: str) -> str | None:
        """Why Match can't run on this Resume, or None when it can."""
        return self._why_ai_unavailable(self._resume(resume_id), "Match")

    def why_reword_unavailable(self, resume_id: str) -> str | None:
        """Why Reword can't run on this Resume's Highlights, or None when it can."""
        return self._why_ai_unavailable(self._resume(resume_id), "Reword")

    def _why_ai_unavailable(self, resume: Resume, feature: str) -> str | None:
        """Why an AI feature that works from the Job Posting (Match or Reword) can't run, or None when it can."""
        if not resume.job_posting:
            return f"{feature} needs a Job Posting: paste one into this Resume first."
        if self.ai is None:
            return f"The AI isn't set up, so {feature} is unavailable."
        return None

    def match_suggestions(self, resume_id: str) -> list[match.Suggestion]:
        """The Match suggestions still waiting on this Resume."""
        return match.pending(self._resume(resume_id), self._career_record())

    def accept_suggestion(self, resume_id: str, item_id: str) -> None:
        """Add a suggested item to the Resume. A Position comes without Highlights, except those accepted;
        accepting a Highlight brings its Position too."""
        self._decide_suggestions(resume_id, item_id, accept=True)

    def reject_suggestion(self, resume_id: str, item_id: str) -> None:
        """Drop a suggestion without adding anything. Rejecting a Position drops its Highlights' suggestions too."""
        self._decide_suggestions(resume_id, item_id, accept=False)

    def accept_all_suggestions(self, resume_id: str) -> None:
        self._decide_suggestions(resume_id, None, accept=True)

    def reject_all_suggestions(self, resume_id: str) -> None:
        self._decide_suggestions(resume_id, None, accept=False)

    def _decide_suggestions(self, resume_id: str, item_id: str | None, accept: bool) -> None:
        """Accept or reject one waiting suggestion (by item ID) or, with no ID, all of them."""
        record, resume = self._career_record(), self._resume(resume_id)
        waiting = match.pending(resume, record)
        chosen = [s for s in waiting if item_id is None or s.id == item_id]
        if item_id is not None and not chosen:
            raise CoreError(f'This Resume has no Match suggestion for "{item_id}".')
        if accept:
            for suggestion in chosen:
                _accept(resume, record, suggestion)
        decided = {(s.kind, s.id) for s in chosen}
        if not accept:
            rejected_positions = {s.id for s in chosen if s.kind == "position"}
            decided |= {
                (s.kind, s.id)
                for s in waiting
                if s.kind == "highlight" and _find_career_highlight(record, s.id)[0].id in rejected_positions
            }
        resume.match_suggestions = [s for s in resume.match_suggestions if (s.kind, s.id) not in decided]
        self._save_resume(resume_id, resume)

    # --- Reword ----------------------------------------------------------------

    def suggest_rewording(self, resume_id: str, highlight_id: str) -> reword.Suggestion:
        """Ask the AI to reword an included Highlight in the Job Posting's language, replacing any earlier
        suggestion for it.

        The wording isn't changed: the suggestion waits for the user to accept, edit or reject it. If the
        AI can't be reached or replies with something unusable, nothing is saved.
        """
        resume = self._resume(resume_id)
        position, item = _resume_position_and_highlight(resume, highlight_id)
        why_not = self._why_ai_unavailable(resume, "Reword")
        if why_not:
            raise CoreError(why_not)
        try:
            raw = self.ai.reword(resume.job_posting, item.text, position.title, position.organization)
        except AIUnavailable as exc:
            raise CoreError(f"Reword didn't run: {exc} Nothing was changed.") from None
        try:
            item.suggested_text = reword.parse_reply(raw)
        except reword.MalformedReply:
            raise CoreError(
                "The AI's reply couldn't be understood, so Reword didn't run. Nothing was changed; try again."
            ) from None
        self._save_resume(resume_id, resume)
        return _reword_suggestion(item)

    def accept_rewording(self, resume_id: str, highlight_id: str, edited: str | None = None) -> None:
        """Make Reword's suggestion, or the user's edit of it, this Resume's wording of the Highlight.

        The Career Record keeps its own wording; save back to change it.
        """
        resume = self._resume(resume_id)
        item = _resume_highlight(resume, highlight_id)
        if item.suggested_text is None:
            raise CoreError("This Highlight has no Reword suggestion to accept.")
        text = item.suggested_text if edited is None else edited.strip()
        if not text:
            raise CoreError("A Highlight can't be empty. To leave it off this Resume, untick it instead.")
        item.text, item.suggested_text = text, None
        self._save_resume(resume_id, resume)

    def reject_rewording(self, resume_id: str, highlight_id: str) -> None:
        """Drop Reword's suggestion for a Highlight, keeping its wording as it is."""
        resume = self._resume(resume_id)
        _resume_highlight(resume, highlight_id).suggested_text = None
        self._save_resume(resume_id, resume)

    def rewording_suggestion(self, resume_id: str, highlight_id: str) -> reword.Suggestion | None:
        """The Reword suggestion waiting for an included Highlight, if there is one."""
        return _reword_suggestion(_resume_highlight(self._resume(resume_id), highlight_id))

    def rewording_suggestions(self, resume_id: str) -> dict[str, reword.Suggestion]:
        """Every Reword suggestion waiting on this Resume, by Highlight ID."""
        return {
            item.id: _reword_suggestion(item)
            for _, item in self._resume(resume_id).highlights()
            if item.suggested_text is not None
        }

    def check_template(self) -> list[str]:
        """Every problem with the Resume template, in plain language; empty when it is ready to use."""
        if self.template_path is None:
            return ["No Resume template is configured."]
        return docx_output.check(self.template_path)

    def document_content(self, resume_id: str) -> dict:
        """What the .docx is filled with, and the Preview drawn from, so the two can't drift apart.

        Contact details always come from the Career Record. The shape is the template contract in
        docs/template-placeholders.md.
        """
        record, resume = self._career_record(), self._resume(resume_id)
        return docx_output.build_context(resume, record.contact)

    def generate_docx(self, resume_id: str) -> GeneratedDocx:
        """Fill the template with the Resume's document content."""
        content = self.document_content(resume_id)
        name = self._resume(resume_id).name
        if self.template_path is None:
            raise CoreError("No Resume template is configured.")
        try:
            docx = docx_output.render(self.template_path, content)
        except docx_output.TemplateProblem as exc:
            raise CoreError(str(exc)) from exc
        return GeneratedDocx(filename=f"{_safe_filename(name)}.docx", content=docx)

    # --- Helpers ---------------------------------------------------------------

    def _resume_files(self) -> dict[str, Path]:
        """Every Resume file in the Resumes folder, by file name without .json. Folders are skipped."""
        if not self.resumes_dir.exists():
            return {}
        return {path.stem: path for path in self.resumes_dir.glob("*.json") if path.is_file()}

    def _resume_path(self, resume_id: str) -> Path:
        if not _RESUME_ID.match(resume_id):
            raise CoreError(f'There is no Resume "{resume_id}".')
        return self.resumes_dir / f"{resume_id}.json"

    def _resume(self, resume_id: str) -> Resume:
        result = self.load_resume(resume_id)
        if not result.ok:
            raise CoreError(f'The Resume "{resume_id}" has problems: ' + "; ".join(result.problems))
        return result.resume

    def _save_resume(self, resume_id: str, resume: Resume) -> None:
        _write_json_atomic(self._resume_path(resume_id), resume.model_dump(mode="json"))

    def _new_resume_id(self, name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "resume"
        candidate, n = base, 2
        while (self.resumes_dir / f"{candidate}.json").exists():
            candidate, n = f"{base}-{n}", n + 1
        return candidate


def _accept(resume: Resume, record: CareerRecord, suggestion: match.Suggestion) -> None:
    if suggestion.kind == "position":
        if resume.find_position(suggestion.id) is None:
            _add_position(resume, record, suggestion.id, with_highlights=False)
    elif suggestion.kind == "highlight":
        position, _ = _find_career_highlight(record, suggestion.id)
        if resume.find_position(position.id) is None:
            _add_position(resume, record, position.id, with_highlights=False)
        if resume.find_highlight(suggestion.id) is None:
            _add_highlight(resume, record, suggestion.id)
    else:
        _add_skill(resume, record, suggestion.id)


def _add_position(resume: Resume, record: CareerRecord, position_id: str, with_highlights: bool) -> None:
    """Put a Position that isn't on the Resume onto it, with all of its Highlights or none."""
    section, position = _find_career_position(record, position_id)
    resume_section = next((s for s in resume.sections if s.id == section.id), None)
    if resume_section is None:
        resume_section = ResumeSection(id=section.id, name=section.name, source_name=section.name)
        _insert_in_career_order(resume.sections, resume_section, record)
    resume_section.positions.append(
        ResumePosition(
            id=position.id,
            **position_details(position),
            source=PositionSource(**position_details(position)),
            highlights=[_copy_highlight(h) for h in position.highlights] if with_highlights else [],
        )
    )
    resume_section.sort_positions()


def _add_highlight(resume: Resume, record: CareerRecord, highlight_id: str) -> None:
    """Put a Highlight that isn't on the Resume under its Position, which must already be there."""
    position, highlight = _find_career_highlight(record, highlight_id)
    # A Highlight the Career Record has moved to this Position brings its existing copy, rewording and all.
    copy = _take_highlight_from_other_positions(resume, highlight_id) or _copy_highlight(highlight)
    _insert_in_career_order(resume.find_position(position.id).highlights, copy, record)


def _add_skill(resume: Resume, record: CareerRecord, skill_id: str) -> None:
    """Put a Skill that isn't on the Resume into its Skill Group there."""
    group, skill = _find_career_skill(record, skill_id)
    resume_group = next((g for g in resume.skill_groups if g.id == group.id), None)
    if resume_group is None:
        resume_group = ResumeSkillGroup(id=group.id, name=group.name, source_name=group.name)
        _insert_in_career_order(resume.skill_groups, resume_group, record)
    _insert_in_career_order(
        resume_group.skills, ResumeSkill(id=skill.id, name=skill.name, source_name=skill.name), record
    )


def _copy_highlight(highlight) -> ResumeHighlight:
    return ResumeHighlight(id=highlight.id, text=highlight.text, source_text=highlight.text)


def _take_highlight_from_other_positions(resume: Resume, highlight_id: str) -> ResumeHighlight | None:
    for section in resume.sections:
        for position in section.positions:
            for item in position.highlights:
                if item.id == highlight_id:
                    position.highlights.remove(item)
                    return item
    return None


def _resume_highlight(resume: Resume, highlight_id: str) -> ResumeHighlight:
    item = resume.find_highlight(highlight_id)
    if item is None:
        raise CoreError(f'This Resume has no Highlight with ID "{highlight_id}".')
    return item


def _resume_position_and_highlight(resume: Resume, highlight_id: str) -> tuple[ResumePosition, ResumeHighlight]:
    found = next(((p, item) for p, item in resume.highlights() if item.id == highlight_id), None)
    if found is None:
        raise CoreError(f'This Resume has no Highlight with ID "{highlight_id}".')
    return found


def _set_wording(item: ResumeHighlight, text: str) -> None:
    """Change a Highlight's wording on the Resume. A Reword suggestion was made for the old wording, so
    it goes too."""
    if text != item.text:
        item.text, item.suggested_text = text, None


def _reword_suggestion(item: ResumeHighlight) -> reword.Suggestion | None:
    if item.suggested_text is None:
        return None
    return reword.Suggestion(highlight_id=item.id, current_text=item.text, suggested_text=item.suggested_text)


def _original_highlight(record: CareerRecord, highlight_id: str, consequence: str) -> Highlight:
    """The Career Record original of a Highlight on a Resume, which may have been deleted since it was copied.

    consequence finishes the message explaining why a deleted original stops what was asked.
    """
    try:
        return _find_career_highlight(record, highlight_id)[1]
    except CoreError:
        raise CoreError(f"This Highlight has been deleted from your Career Record, so {consequence}.") from None


def _position_edit(fields: PositionFields) -> dict:
    """A Position's details from its edit form, checked, or InvalidEdit naming each bad field.

    A link with neither a label nor a URL is no link; an end left blank means the Position is still running.
    """
    link = {"label": fields.link_label.strip(), "url": fields.link_url.strip()}
    data = {
        "id": "new",  # checked as a whole Position; the ID is the caller's
        "title": fields.title.strip(),
        "organization": fields.organization.strip(),
        "start": fields.start.strip(),
        "end": fields.end.strip() or None,
        "tech_stack": fields.tech_stack.strip(),
        "link": link if any(link.values()) else None,
    }
    position = _valid_edit(Position, data)
    details = position_details(position)
    problem = date_problem(position)
    if problem:
        raise InvalidEdit({"end": problem})
    return details


def _highlight_edit(text: str) -> Highlight:
    """A Highlight from its edit form, checked, or InvalidEdit naming the bad field (text)."""
    return _valid_edit(Highlight, {"id": "new", "text": text.strip()})  # the ID is the caller's


def _valid_name(model: type[BaseModel], name: str) -> str:
    """A Section's, Skill Group's or Skill's name from its form, checked, or InvalidEdit naming the field."""
    return _valid_edit(model, {"id": "new", "name": name.strip()}).name  # the ID is the caller's


def _require_unused_section_name(record: CareerRecord, name: str, section_id: str | None = None) -> None:
    """Refuse a name another Section has (case aside): the Career Interview finds Sections by name."""
    for section in record.sections:
        if section.id != section_id and section.name.casefold() == name.casefold():
            raise InvalidEdit({"name": f'There is already a Section called "{section.name}".'})


def _items_of(tree: CareerRecord | Resume):
    """Every item of a Career Record, or everything a Resume includes, of every kind, each before the items
    inside it. The two have the same shape: Sections, Positions and Highlights, then Skill Groups and Skills."""
    for section in tree.sections:
        yield section
        for position in section.positions:
            yield position
            yield from position.highlights
    for group in tree.skill_groups:
        yield group
        yield from group.skills


def _find_career_item(record: CareerRecord, item_id: str):
    item = next((found for found in _items_of(record) if found.id == item_id), None)
    if item is None:
        raise CoreError(f'There is no item with ID "{item_id}" in your Career Record.')
    return item


def _what(item) -> str:
    """A Career Record item as a delete confirmation names it: its kind and its name or text."""
    if isinstance(item, Position):
        return f'the Position "{position_name(item)}"'
    if isinstance(item, Highlight):
        return f'the Highlight "{item.text}"'
    kind = {Section: "Section", SkillGroup: "Skill Group", Skill: "Skill"}[type(item)]
    return f'the {kind} "{item.name}"'


def _goes_with_it(item) -> str:
    """What deleting a Career Record item deletes along with it, as a sentence; "" if nothing."""
    if isinstance(item, Section) and item.positions:
        highlights = sum(len(p.highlights) for p in item.positions)
        their = "its" if len(item.positions) == 1 else "their"
        also = f" and {their} {counted(highlights, 'Highlight')}" if highlights else ""
        return f"Its {counted(len(item.positions), 'Position')}{also} will be deleted with it."
    inside = {Position: ("highlights", "Highlight"), SkillGroup: ("skills", "Skill")}.get(type(item))
    if inside and getattr(item, inside[0]):
        return f"Its {counted(len(getattr(item, inside[0])), inside[1])} will be deleted with it."
    return ""


def _move_position(record: CareerRecord, section: Section, position: Position, section_id: str) -> None:
    """Move a Position from its Section to another; moving it to its own Section changes nothing."""
    target = _find_career_section(record, section_id)
    if target is not section:
        section.positions.remove(position)
        target.positions.append(position)


def _find_career_section(record: CareerRecord, section_id: str) -> Section:
    return _found(record.find_section(section_id), "Section", section_id)


def _find_career_position(record: CareerRecord, position_id: str) -> tuple[Section, Position]:
    return _found(record.find_position(position_id), "Position", position_id)


def _find_career_highlight(record: CareerRecord, highlight_id: str) -> tuple[Position, Highlight]:
    return _found(record.find_highlight(highlight_id), "Highlight", highlight_id)


def _find_career_skill_group(record: CareerRecord, group_id: str) -> SkillGroup:
    return _found(record.find_skill_group(group_id), "Skill Group", group_id)


def _find_career_skill(record: CareerRecord, skill_id: str) -> tuple[SkillGroup, Skill]:
    return _found(record.find_skill(skill_id), "Skill", skill_id)


def _found(found: T | None, kind: str, item_id: str) -> T:
    if found is None:
        raise CoreError(f'There is no {kind} with ID "{item_id}" in your Career Record.')
    return found


def _career_rank(record: CareerRecord) -> dict[str, int]:
    """Each item's place among its siblings in the Career Record."""
    rank: dict[str, int] = {}
    for i, section in enumerate(record.sections):
        rank[section.id] = i
        for position in section.positions:
            for k, highlight in enumerate(position.highlights):
                rank[highlight.id] = k
    for i, group in enumerate(record.skill_groups):
        rank[group.id] = i
        for j, skill in enumerate(group.skills):
            rank[skill.id] = j
    return rank


def _insert_in_career_order(items: list, new_item, record: CareerRecord) -> None:
    """Add an item where the Career Record puts it, without disturbing the order already chosen.

    The new item goes just after the last item that comes before it in the Career Record, or first
    if there is none. Items the Career Record no longer has are ignored.
    """
    rank = _career_rank(record)
    new_rank = rank[new_item.id]
    earlier = [i for i, item in enumerate(items) if item.id in rank and rank[item.id] < new_rank]
    items.insert(earlier[-1] + 1 if earlier else 0, new_item)


def _ids_in(raw: Any):
    """Every "id" value anywhere in parsed JSON, whether or not it is valid."""
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key == "id" and isinstance(value, str):
                yield value
            else:
                yield from _ids_in(value)
    elif isinstance(raw, list):
        for value in raw:
            yield from _ids_in(value)


def _move(items: list, item_id: str, by: int) -> None:
    """Move the item with this ID (which must be in the list) by some places, stopping at either end."""
    index = next(i for i, item in enumerate(items) if item.id == item_id)
    target = max(0, min(len(items) - 1, index + by))
    items.insert(target, items.pop(index))


def _valid_edit(model: type[BaseModel], data: dict, blank_rows: tuple[str, ...] = ()):
    """Build one Career Record item from an edit form's values, or raise InvalidEdit naming each bad field.

    blank_rows names the lists in data whose rows the form may leave blank (such as a spare row for a new
    link): a row with every value empty is left out. Problems still name rows by their place in the form.
    """
    data, form_rows = dict(data), {}
    for name in blank_rows:
        kept = [(n, row) for n, row in enumerate(data[name]) if any(row.values())]
        data[name] = [row for _, row in kept]
        form_rows[name] = [n for n, _ in kept]
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        problems = {}
        for loc, problem in field_problems(exc):
            if len(loc) > 1 and loc[0] in form_rows:
                loc = (loc[0], form_rows[loc[0]][loc[1]], *loc[2:])
            problems.setdefault(".".join(str(part) for part in loc), problem)
        raise InvalidEdit(problems) from None


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    return cleaned or "Resume"


def _read_json(path: Path) -> tuple[Any, str | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None, f"{path.name} isn't saved as UTF-8 text; re-save it as UTF-8"
    except OSError as exc:
        return None, f"{path.name} can't be read: {exc.strerror or exc}"
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"{path.name} isn't valid JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}"


def _write_json_atomic(path: Path, data: Any) -> None:
    """Write JSON so that a crash part-way never leaves a half-written file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
