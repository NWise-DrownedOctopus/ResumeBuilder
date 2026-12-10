"""The application core: everything ResumeBuilder does, independent of the web pages."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .career_record import CareerRecord, empty_career_record, validate_career_record

CAREER_RECORD_FILE = "career-record.json"


@dataclass
class CareerRecordResult:
    """A loaded Career Record, or the plain-language problems that stopped it loading."""

    record: CareerRecord | None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.record is not None


class ResumeBuilder:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    @property
    def career_record_path(self) -> Path:
        return self.data_dir / CAREER_RECORD_FILE

    def load_career_record(self) -> CareerRecordResult:
        """Load and validate the Career Record, creating an empty one on first run.

        An existing file is never modified, even when it is invalid.
        """
        if not self.career_record_path.exists():
            self.data_dir.mkdir(parents=True, exist_ok=True)
            record = empty_career_record()
            _write_json_atomic(self.career_record_path, record.model_dump(mode="json"))
            return CareerRecordResult(record)

        try:
            text = self.career_record_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return CareerRecordResult(None, [f"{CAREER_RECORD_FILE} isn't saved as UTF-8 text; re-save it as UTF-8"])
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            return CareerRecordResult(
                None,
                [f"{CAREER_RECORD_FILE} isn't valid JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}"],
            )
        record, problems = validate_career_record(raw)
        return CareerRecordResult(record, problems)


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
