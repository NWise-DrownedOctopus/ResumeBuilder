"""The demo's data: a private, temporary copy of the sample data for each visitor.

The sample data is entirely invented. Nothing here reads the user's data folder or their Claude API key.
"""

from __future__ import annotations

import secrets
import shutil
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .core import CAREER_RECORD_FILE, RESUMES_FOLDER, ResumeBuilder
from .sample_ai import SAMPLE_CAREER_RECORD, SAMPLE_RESUME, SampleAI

EXPIRES_AFTER = 2 * 60 * 60
"""Seconds without use before a copy is deleted."""
MOST_COPIES = 200
FOLDER_PREFIX = "copy-"


class DemoResumeBuilder(ResumeBuilder):
    """The application core on a copy of the sample data, with the sample AI."""

    def __init__(self, data_dir: Path, template_path: Path, ai: SampleAI):
        super().__init__(data_dir, template_path, ai=ai, import_adds=True)

    def _edit_career_record(self, change):
        result = super()._edit_career_record(change)
        self._drop_outdated_suggestions()
        return result

    def save_highlight_back(self, resume_id: str, highlight_id: str) -> None:
        super().save_highlight_back(resume_id, highlight_id)  # saves the Career Record without the method above
        self._drop_outdated_suggestions()

    def _drop_outdated_suggestions(self) -> None:
        """Drop waiting Match suggestions for items that have changed: their prepared reasons were written for the
        original text."""
        unchanged = self.ai.unchanged(self._career_record())
        for listed in self.list_resumes():
            if listed.ok and any(s.id not in unchanged for s in listed.resume.match_suggestions):
                listed.resume.match_suggestions = [s for s in listed.resume.match_suggestions if s.id in unchanged]
                self._save_resume(listed.id, listed.resume)


@dataclass
class VisitorCopy:
    """One visitor's copy. id is the secret their browser holds; it is unrelated to the folder's name."""

    id: str
    core: ResumeBuilder
    last_used: float
    replaces_expired: bool = False
    """Whether it stands in for a copy that was deleted, which the visitor hasn't been told yet."""


class VisitorCopies:
    """Every visitor's copy, each in its own folder under folder.

    An ID is only ever looked up among the copies that exist, never made into a path, so a made-up one
    can't reach any folder. The copies are known only to this process: a restart forgets them all.
    """

    def __init__(
        self,
        folder: Path,
        template_path: Path,
        clock: Callable[[], float] = time.monotonic,
        most: int = MOST_COPIES,
    ):
        self.folder = folder
        self._template_path = template_path
        self._ai = SampleAI()  # keeps nothing between questions, so every copy can share it
        self._clock = clock
        self._most = most
        self._copies: OrderedDict[str, VisitorCopy] = OrderedDict()  # the one unused for longest first
        self._lock = threading.Lock()  # requests run in several threads

    def create(self, replaces_expired: bool = False) -> VisitorCopy:
        """A fresh copy of the sample data. At the cap, the copy unused for longest makes way."""
        with self._lock:
            self._delete_expired()
            self._delete_strays()
            while len(self._copies) >= self._most:
                self._delete(next(iter(self._copies)))
            self.folder.mkdir(parents=True, exist_ok=True)
            data_dir = Path(tempfile.mkdtemp(dir=self.folder, prefix=FOLDER_PREFIX))
            shutil.copyfile(SAMPLE_CAREER_RECORD, data_dir / CAREER_RECORD_FILE)
            (data_dir / RESUMES_FOLDER).mkdir()
            shutil.copyfile(SAMPLE_RESUME, data_dir / RESUMES_FOLDER / SAMPLE_RESUME.name)
            core = DemoResumeBuilder(data_dir, self._template_path, self._ai)
            copy = VisitorCopy(secrets.token_hex(32), core, self._clock(), replaces_expired)
            self._copies[copy.id] = copy
            return copy

    def find(self, copy_id: str) -> VisitorCopy | None:
        """The copy with this ID, now marked as just used; None if there is none, or it has expired."""
        with self._lock:
            self._delete_expired()
            copy = self._copies.get(copy_id)
            if copy is not None:
                copy.last_used = self._clock()
                self._copies.move_to_end(copy_id)
            return copy

    def delete(self, copy_id: str) -> None:
        """Delete the copy with this ID, if there is one."""
        with self._lock:
            if copy_id in self._copies:
                self._delete(copy_id)

    def delete_expired(self) -> None:
        """Delete the copies unused for too long. Finding or creating one does this too."""
        with self._lock:
            self._delete_expired()

    def _delete_strays(self) -> None:
        """Delete folders with no copy: a request still saving as its copy was deleted can bring one back."""
        kept = {copy.core.data_dir for copy in self._copies.values()}
        for folder in self.folder.glob(f"{FOLDER_PREFIX}*"):
            if folder not in kept:
                shutil.rmtree(folder, ignore_errors=True)

    def _delete_expired(self) -> None:
        cutoff = self._clock() - EXPIRES_AFTER
        while self._copies and next(iter(self._copies.values())).last_used <= cutoff:
            self._delete(next(iter(self._copies)))

    def _delete(self, copy_id: str) -> None:
        shutil.rmtree(self._copies.pop(copy_id).core.data_dir, ignore_errors=True)
