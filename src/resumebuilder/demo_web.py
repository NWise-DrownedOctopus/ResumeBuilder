"""The demo's web layer: the same app, with each request given the copy that belongs to its visitor.

A copy is made the first time a request needs one, so static files, health checks and unknown addresses
make none.
"""

from __future__ import annotations

from contextvars import ContextVar

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .demo import VisitorCopies, VisitorCopy
from .sample_ai import sample_import_text
from .web import RESUMES_URL, create_app, go_to, sent_by_htmx

COOKIE = "resumebuilder_demo"
REPO_URL = "https://github.com/NWise-DrownedOctopus/ResumeBuilder"
MAX_REQUEST_BYTES = 100_000
"""Room for a long Job Posting many times over, since the demo takes no files."""

# The parts of the app the demo refuses, by the start of their addresses, and why.
REFUSED = {
    "/import": "The demo doesn't take resumes, so that nobody hands over their own. Try the sample import on the "
    "Career Record page instead.",
    "/interview": "The Career Interview is off in the demo: it needs a live AI to talk to.",
}
# What it allows of those: reviewing the sample import. Matched exactly, so no other spelling slips through.
ALLOWED = {("GET", "/import"), ("POST", "/import/accept"), ("POST", "/import/discard")}
NO_INDEX = {"X-Robots-Tag": "noindex"}
TOO_LARGE = "That was too large for the demo, so nothing was saved. Try something shorter."


class CopyGone(Exception):
    """The visitor's copy was deleted, so what they asked for can't be done to it. They have a fresh one."""


class Visit:
    """One request's visitor: the copy their cookie names, or a fresh one, made only if it's needed."""

    def __init__(self, copies: VisitorCopies, cookie: str | None):
        self._copies = copies
        self._cookie = cookie
        self._copy: VisitorCopy | None = None

    @property
    def core(self):
        if self._copy is None:
            self._copy = self._copies.find(self._cookie) if self._cookie else None
            if self._copy is None:
                self._copy = self._copies.create(replaces_expired=bool(self._cookie))
                if self._cookie:
                    raise CopyGone
        return self._copy.core

    def start_over(self) -> None:
        if self._cookie:
            self._copies.delete(self._cookie)
        self._copy = self._copies.create()

    @property
    def new_cookie(self) -> str | None:
        """The ID to give the visitor's browser, if it doesn't have it already."""
        return self._copy.id if self._copy and self._copy.id != self._cookie else None

    def pop_fresh_copy_note(self) -> bool:
        """Whether to tell the visitor their copy is a fresh one; true once."""
        if self._copy is None or not self._copy.replaces_expired:
            return False
        self._copy.replaces_expired = False
        return True


_visit: ContextVar[Visit] = ContextVar("visit")


class _VisitorsCore:
    """Stands in for the application core the web layer is given: each use goes to the current visitor's."""

    def __getattr__(self, name: str):
        return getattr(_visit.get().core, name)


class DemoPages:
    """What the templates need in demo mode: for the shared layout's banner, and the sample import's review."""

    repo_url = REPO_URL

    @property
    def sample_import_text(self) -> str:
        return sample_import_text()

    def pop_fresh_copy_note(self) -> bool:
        return _visit.get().pop_fresh_copy_note()


def create_demo_app(copies: VisitorCopies) -> FastAPI:
    app = create_app(_VisitorsCore(), demo=DemoPages())

    @app.get("/healthz", response_class=PlainTextResponse)
    def health() -> str:
        # The host asks regularly, so expired copies go even when nobody is visiting.
        copies.delete_expired()
        return "ok"

    @app.post("/demo/start-over")
    def start_over(request: Request):
        _visit.get().start_over()
        return go_to(request, RESUMES_URL)

    @app.post("/demo/sample-import")
    def try_sample_import(request: Request):
        # The text is the demo's own: nothing the visitor sends is imported.
        _visit.get().core.import_text(sample_import_text())
        return go_to(request, "/import")

    @app.exception_handler(CopyGone)
    def copy_gone(request: Request, exc: CopyGone):
        # The address may be of something only the old copy had, so start from the Resumes list.
        return go_to(request, RESUMES_URL)

    @app.exception_handler(Exception)
    def crashed(request: Request, exc: Exception):
        # Sent from outside the middleware, so it needs its own header. The error is still logged.
        return PlainTextResponse("Internal Server Error", status_code=500, headers=NO_INDEX)

    app.add_middleware(_DemoMiddleware, copies=copies, templates=app.state.templates)
    return app


class _DemoMiddleware:
    """Refuses what the demo doesn't allow, then runs the request as its visitor's. Asks for no indexing throughout."""

    def __init__(self, app: ASGIApp, copies: VisitorCopies, templates):
        self._app = app
        self._copies = copies
        self._templates = templates

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        send = _asking_not_to_index(send)
        if scope["method"] == "HEAD":
            # Uptime checks and link previews: say the demo is up without making a copy. FastAPI's own answer to
            # HEAD varies by version, and newer ones run the whole page.
            await Response()(scope, receive, send)
            return
        visit = Visit(self._copies, HTTPConnection(scope).cookies.get(COOKIE))
        _visit.set(visit)

        for start, reason in REFUSED.items():
            if scope["path"].startswith(start) and (scope["method"], scope["path"]) not in ALLOWED:
                await self._refusal(scope, 403, reason)(scope, receive, send)
                return
        body = await _read_body(receive)
        if body is None:
            await self._refusal(scope, 413, TOO_LARGE)(scope, receive, send)
            return

        async def send_with_cookie(message: Message) -> None:
            if message["type"] == "http.response.start" and visit.new_cookie:
                MutableHeaders(scope=message).append("Set-Cookie", _set_cookie(visit.new_cookie, scope["scheme"]))
            await send(message)

        await self._app(scope, _replay(body, receive), send_with_cookie)

    def _refusal(self, scope: Scope, status_code: int, reason: str):
        request = Request(scope)
        if sent_by_htmx(request):
            # Shown in the banner, leaving the page, and what was typed into it, alone.
            headers = {"HX-Retarget": "#demo-notice", "HX-Reswap": "innerHTML show:window:top"}
            return HTMLResponse(f'<p class="banner">{reason}</p>', status_code=status_code, headers=headers)
        area = "resumes" if scope["path"].startswith("/resumes") else "career-record"
        return self._templates.TemplateResponse(
            request, "demo_refused.html", {"reason": reason, "area": area}, status_code=status_code
        )


def _asking_not_to_index(send: Send) -> Send:
    """A send that asks search engines not to list the response, so an invented resume doesn't turn up in searches."""

    async def send_with_header(message: Message) -> None:
        if message["type"] == "http.response.start":
            MutableHeaders(scope=message).update(NO_INDEX)
        await send(message)

    return send_with_header


async def _read_body(receive: Receive) -> bytes | None:
    """The request's whole body, or None as soon as it proves too large, whatever length it claimed."""
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return bytes(body)  # the visitor went away; the app finds that out for itself
        body += message.get("body", b"")
        if len(body) > MAX_REQUEST_BYTES:
            return None
        if not message.get("more_body", False):
            return bytes(body)


def _replay(body: bytes, receive: Receive) -> Receive:
    """A receive that hands over a body already read, then carries on with the original."""
    waiting = [{"type": "http.request", "body": body, "more_body": False}]

    async def replay() -> Message:
        return waiting.pop() if waiting else await receive()

    return replay


def _set_cookie(copy_id: str, scheme: str) -> str:
    # No expiry of its own, so a visitor who comes back late is recognised, and told why their changes are gone.
    secure = "; Secure" if scheme == "https" else ""
    return f"{COOKIE}={copy_id}; HttpOnly; Path=/; SameSite=Lax{secure}"
