"""Start ResumeBuilder locally: python -m resumebuilder"""

import sys

import uvicorn

from .ai import ClaudeAI
from .config import TEMPLATE_PATH, ConfigError, data_dir
from .core import ResumeBuilder
from .web import create_app

HOST, PORT = "127.0.0.1", 8000


def main() -> None:
    try:
        folder = data_dir()
    except ConfigError as exc:
        sys.exit(str(exc))
    print(f"ResumeBuilder data folder: {folder}")
    print(f"Open http://{HOST}:{PORT} in your browser. Press Ctrl+C to stop.")
    uvicorn.run(create_app(ResumeBuilder(folder, TEMPLATE_PATH, ai=ClaudeAI())), host=HOST, port=PORT)


if __name__ == "__main__":
    main()
