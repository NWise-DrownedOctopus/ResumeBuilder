"""Start ResumeBuilder, locally or as the demo on Render: python -m resumebuilder"""

import sys
import tempfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from .ai import ClaudeAI
from .config import TEMPLATE_PATH, ConfigError, data_dir, demo_mode, port_on_render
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
        app = create_demo_app(VisitorCopies(Path(folder), TEMPLATE_PATH))
        port = port_on_render()
        if port is None:
            serve(app)
        else:
            serve_on_render(app, port)


def serve(app: FastAPI) -> None:
    """Serve to this computer only."""
    print(f"Open http://{HOST}:{PORT} in your browser. Press Ctrl+C to stop.")
    uvicorn.run(app, host=HOST, port=PORT)


def serve_on_render(app: FastAPI, port: int) -> None:
    """Serve to the internet, through Render's proxy. Only ever the demo.

    The proxy takes HTTPS and passes requests on over HTTP, so its word for the original scheme is trusted: the
    cookie is marked Secure by it. One worker, whatever WEB_CONCURRENCY says, as only one process knows the copies.
    """
    uvicorn.run(app, host="0.0.0.0", port=port, workers=1, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
