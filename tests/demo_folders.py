"""Helpers for the demo's tests: a clock moved by hand, and what is on disk."""

from resumebuilder.demo import VisitorCopies


class Clock:
    """A clock the test moves by hand, in seconds."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def folders(copies: VisitorCopies) -> int:
    """How many visitors' folders exist."""
    return len(list(copies.folder.iterdir())) if copies.folder.exists() else 0
