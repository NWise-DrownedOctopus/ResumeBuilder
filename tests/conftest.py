import json
from pathlib import Path

import pytest

from demo_folders import Clock
from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import ResumeBuilder
from resumebuilder.demo import VisitorCopies

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def jordan() -> dict:
    """A valid Career Record for an invented person."""
    return json.loads((FIXTURES / "jordan-avery.json").read_text(encoding="utf-8"))


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def core(data_dir: Path) -> ResumeBuilder:
    """The application core, filling the real Resume template."""
    return ResumeBuilder(data_dir, TEMPLATE_PATH)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def copies(tmp_path: Path, clock: Clock) -> VisitorCopies:
    """The demo's copies, at most three of them, on a clock the test moves."""
    return VisitorCopies(tmp_path / "copies", TEMPLATE_PATH, clock=clock, most=3)


@pytest.fixture
def write_record(data_dir: Path):
    """Write a Career Record file (a dict as JSON, or raw text) into the data folder."""

    def write(content) -> Path:
        data_dir.mkdir(parents=True, exist_ok=True)
        path = data_dir / "career-record.json"
        text = content if isinstance(content, str) else json.dumps(content, indent=2)
        path.write_text(text, encoding="utf-8")
        return path

    return write
