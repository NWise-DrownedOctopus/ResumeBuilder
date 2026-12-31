"""Start ResumeBuilder locally: python -m resumebuilder"""

import sys
import tempfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from .ai import ClaudeAI
from .config import TEMPLATE_PATH, ConfigError, data_dir, demo_mode
from .core import ResumeBuilder
from .demo import VisitorCopies
from .demo_web import create_demo_app
from .web import create_app

HOST, PORT = "127.0.0.1", 8000


def main() -> None:
    try:
        if demo_mode():
            run_demo()
            return
        folder = data_dir()
    except ConfigError as exc:
        sys.exit(str(exc))
    print(f"ResumeBuilder data folder: {folder}")
    serve(create_app(ResumeBuilder(folder, TEMPLATE_PATH, ai=ClaudeAI())))


def run_demo() -> None:
    """The demo: invented sample data, never the user's data folder or API key."""
    with tempfile.TemporaryDirectory(prefix="resumebuilder-demo-", ignore_cleanup_errors=True) as folder:
        print("ResumeBuilder demo: invented sample data, deleted when the app stops.")
        serve(create_demo_app(VisitorCopies(Path(folder), TEMPLATE_PATH)))


def serve(app: FastAPI) -> None:
    print(f"Open http://{HOST}:{PORT} in your browser. Press Ctrl+C to stop.")
    uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    main()
