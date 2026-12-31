"""ResumeBuilder's settings: where it keeps the user's data, the Claude API key, demo mode, and the demo's host."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

DATA_DIR_VARIABLE = "RESUMEBUILDER_DATA_DIR"
DEMO_VARIABLE = "RESUMEBUILDER_DEMO"
RENDER_VARIABLE, PORT_VARIABLE = "RENDER", "PORT"  # set by Render, the demo's host
PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_PATH = PROJECT_ROOT / "templates" / "resume.docx"


class ConfigError(Exception):
    pass


def data_dir(env: Mapping[str, str] = os.environ, project_root: Path = PROJECT_ROOT) -> Path:
    """The configured data folder, defaulting to Documents\\ResumeBuilder.

    Refuses any folder inside the project: the repo is public, and personal data must never be committed.
    """
    configured = env.get(DATA_DIR_VARIABLE)
    folder = Path(configured).expanduser() if configured else Path.home() / "Documents" / "ResumeBuilder"
    folder = folder.resolve()
    if folder.is_relative_to(project_root.resolve()):
        raise ConfigError(
            f"The data folder {folder} is inside the project folder {project_root}. "
            f"Personal data must stay outside the project; set {DATA_DIR_VARIABLE} to a folder elsewhere."
        )
    return folder


def demo_mode(env: Mapping[str, str] = os.environ) -> bool:
    """Whether to serve the public demo, on invented sample data, instead of the user's own data. Off by default.

    A value that is neither on nor off is refused: taking a typo for "off" would serve the real data folder.
    """
    value = env.get(DEMO_VARIABLE, "").strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("", "0", "false", "no", "off"):
        return False
    raise ConfigError(f'{DEMO_VARIABLE} is "{value}"; set it to 1 to turn demo mode on, or 0 for off.')


def port_on_render(env: Mapping[str, str] = os.environ) -> int | None:
    """The port Render expects the app on; None when the app isn't running there.

    PORT alone doesn't count: other tools set it too, and it mustn't open the app to the network.
    """
    return int(env.get(PORT_VARIABLE, "10000")) if env.get(RENDER_VARIABLE) == "true" else None


ENV_FILE = PROJECT_ROOT / ".env"
API_KEY_VARIABLE = "ANTHROPIC_API_KEY"


def api_key(env_file: Path = ENV_FILE) -> str | None:
    """The Claude API key from the git-ignored .env file, or None if there isn't one.

    Read fresh each time, so a key added while the app runs is picked up. Never log or copy it.
    """
    try:
        lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return None
    for line in lines:
        name, sep, value = line.partition("=")
        if sep and name.strip() == API_KEY_VARIABLE:
            value = value.strip().strip("'\"").strip()
            return value or None
    return None
