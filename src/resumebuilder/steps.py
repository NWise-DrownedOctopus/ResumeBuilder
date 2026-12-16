"""The Resume page's seven steps, in the order a Resume is tailored, and each step's status line.

A status line says where a step stands (what's included, what's waiting, why a step is unavailable) without
pretending to know when a step is "done".
"""

from __future__ import annotations

from dataclasses import dataclass

from . import match
from .career_record import CareerRecord
from .resume import Resume

STEP_NAMES = ("Job Posting", "Match", "What to include", "Order", "Wording", "Summary", "Download")


@dataclass(frozen=True)
class Step:
    number: int
    name: str
    status: str


def work_out_steps(resume: Resume, record: CareerRecord | None, why_match_unavailable: str | None) -> list[Step]:
    """The seven steps with their status lines. record is None when the Career Record has problems."""
    lines = (
        _job_posting(resume),
        _match(resume, record, why_match_unavailable),
        _included(resume),
        _order(resume),
        _wording(resume),
        _summary(resume, record),
        _download(resume),
    )
    return [Step(number, name, line) for number, (name, line) in enumerate(zip(STEP_NAMES, lines), start=1)]


def _job_posting(resume: Resume) -> str:
    if not resume.job_posting:
        return "No Job Posting yet"
    return f"{_count(_words(resume.job_posting), 'word')} pasted"


def _match(resume: Resume, record: CareerRecord | None, why_unavailable: str | None) -> str:
    if not resume.job_posting:
        return "No Job Posting yet, so Match is unavailable"
    if why_unavailable:
        return why_unavailable.rstrip(".")
    if record is None:
        return "Your Career Record has problems, so Match is unavailable"
    waiting = len(match.pending(resume, record))
    if waiting:
        return f"{_count(waiting, 'suggestion')} waiting for you"
    return "Ready to suggest what to include from the Job Posting"


def _included(resume: Resume) -> str:
    positions = sum(len(section.positions) for section in resume.sections)
    highlights = sum(1 for _ in resume.highlights())
    skills = sum(len(group.skills) for group in resume.skill_groups)
    parts = [
        _count(n, kind) for n, kind in ((positions, "Position"), (highlights, "Highlight"), (skills, "Skill")) if n
    ]
    if not parts:
        return "Nothing included yet"
    return f"{_and(parts)} included"


def _order(resume: Resume) -> str:
    if not resume.sections:
        return "Nothing to order yet"
    return "Sections in this order: " + ", ".join(section.name for section in resume.sections)


def _wording(resume: Resume) -> str:
    items = [item for _, item in resume.highlights()]
    if not items:
        return "No Highlights included yet"
    reworded = sum(1 for item in items if item.text != item.source_text)
    line = f"{reworded} of {_count(len(items), 'Highlight')} reworded for this Resume"
    waiting = sum(1 for item in items if item.suggested_text is not None)
    if waiting:
        line += f", {_count(waiting, 'Reword suggestion')} waiting"
    return line


def _summary(resume: Resume, record: CareerRecord | None) -> str:
    if not resume.summary.strip():
        return "No Summary yet"
    words = _count(_words(resume.summary), "word")
    if record is None:
        return words
    if resume.summary == record.summary:
        return f"The Career Record's default Summary, {words}"
    return f"Written for this Resume, {words}"


def _download(resume: Resume) -> str:
    words, target = resume.word_count(), resume.word_target
    line = f"{words} of {target} words"
    if words > target:
        line += f", {words - target} over"
    return line


def _words(text: str) -> int:
    return len(text.split())


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _and(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
