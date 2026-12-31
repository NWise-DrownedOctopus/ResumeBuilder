"""The demo's stand-in for Claude: prepared answers for the original sample data, and nothing for anything else.

An answer is given only while everything it relies on still reads as it does in the sample data, so a visitor
never sees a suggestion that doesn't fit what they've written. Nothing here calls Claude.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .ai import AIUnavailable
from .career_record import CareerRecord
from .resume import position_details

SAMPLE_DIR = Path(__file__).parent / "sample"
SAMPLE_CAREER_RECORD = SAMPLE_DIR / "jordan-avery.json"
SAMPLE_RESUME = SAMPLE_DIR / "tidewater-junior-data-engineer.json"
ANSWERS = SAMPLE_DIR / "answers.json"

ONLY_ORIGINAL = "The demo only has sample answers for the original text."


@lru_cache
def prepared_answers() -> dict:
    """The answers file: "match" and "import" hold replies shaped as the AI protocol describes, "import" with the
    text it was extracted from, and "rewordings" a wording for each Highlight, by ID."""
    return _read(ANSWERS)


def sample_import_text() -> str:
    """The resume text the sample import extracts its draft from."""
    return prepared_answers()["import"]["text"]


class SampleAI:
    """An AI (see ai.AI) that only knows the sample data."""

    def __init__(self) -> None:
        self._answers = prepared_answers()
        self._job_posting = _read(SAMPLE_RESUME)["job_posting"]
        self._record = CareerRecord.model_validate(_read(SAMPLE_CAREER_RECORD))

    def match(self, job_posting: str, career_record: CareerRecord) -> Any:
        """The prepared suggestions, unless the Job Posting or any item they name has changed. Changes to other
        items don't matter: the suggestions still fit."""
        answer = self._answers["match"]
        suggested = {item["id"] for items in answer.values() for item in items}
        _require(self._is_original_posting(job_posting) and suggested <= self.unchanged(career_record))
        return answer

    def unchanged(self, career_record: CareerRecord) -> set[str]:
        """The IDs of the sample's Positions, Highlights and Skills that career_record still has as they were."""
        now = _items(career_record)
        return {item_id for item_id, original in _items(self._record).items() if now.get(item_id) == original}

    def reword(self, job_posting: str, highlight_text: str, position_title: str, organization: str) -> Any:
        asked = (_same(highlight_text), position_title, organization)
        highlight_id = next(
            (
                highlight.id
                for section in self._record.sections
                for position in section.positions
                for highlight in position.highlights
                if (_same(highlight.text), position.title, position.organization) == asked
            ),
            None,
        )
        _require(self._is_original_posting(job_posting) and highlight_id is not None)
        return {"text": self._answers["rewordings"][highlight_id]}

    def extract_career_record(self, text: str) -> Any:
        sample = self._answers["import"]
        _require(_same(text) == _same(sample["text"]))
        return sample["reply"]

    def interview_turn(self, conversation: list[dict], career_record: CareerRecord, target: dict | None = None) -> Any:
        raise AIUnavailable("The Career Interview is off in the demo.")

    def _is_original_posting(self, job_posting: str) -> bool:
        return _same(job_posting) == _same(self._job_posting)


def _require(original: bool) -> None:
    if not original:
        raise AIUnavailable(ONLY_ORIGINAL)


def _same(text: str) -> str:
    """Text for comparing, whatever its line endings and spacing: a browser changes those when it sends a form."""
    return " ".join(text.split())


def _items(record: CareerRecord) -> dict[str, Any]:
    """What a suggestion of each Position, Highlight and Skill relies on, by ID."""
    items: dict[str, Any] = {}
    for section in record.sections:
        for position in section.positions:
            items[position.id] = position_details(position)
            for highlight in position.highlights:
                items[highlight.id] = (position.id, _same(highlight.text))
    for group in record.skill_groups:
        for skill in group.skills:
            items[skill.id] = skill.name
    return items


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
