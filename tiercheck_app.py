# tiercheck_app.py
"""Tier Check: an AI coach for a support ticket. Nothing a visitor types is saved or logged."""
import json
import logging
import os
import traceback
from functools import cache
from pathlib import Path

import anthropic
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from coach.desk import LONGEST, NOT_UNDERSTOOD, Desk, Refused
from coach.ledger import shared_ledger
from coach.library import load_library
from coach.limits import TICKETS_EACH, UNCOUNTED, Limits, visitor_address

HERE = Path(__file__).resolve().parent
MAX_BYTES = 16 * 1024
AI_SECONDS = 20
FAILED = "Something went wrong on our side. Try again in a minute."
TOO_BIG = "That's too much text."
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

log = logging.getLogger("tiercheck")


@cache
def connect():
    """The AI client. A failed request isn't sent again, so one ticket can't be charged twice. With no sign-in, the
    library would fail only once a ticket is sent, and not as an AI error, so that is checked here."""
    client = anthropic.Anthropic(max_retries=0, timeout=AI_SECONDS)
    if not client.auth_headers and client.credentials is None:
        log.error("there is no AI sign-in or key, so typed tickets can't be answered")
        raise anthropic.AnthropicError("no sign-in")
    return client


def _refused(message, status):
    return JSONResponse({"error": message}, status)


def _status(said):
    if said["view"] == "limit":
        return 503 if said["why"] == UNCOUNTED else 429
    return 503 if said["view"] == "unavailable" else 200


async def _read(request):
    """The request's JSON and None, or None and the reply that refuses it."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return None, _refused(NOT_UNDERSTOOD, 415)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BYTES:
            return None, _refused(TOO_BIG, 413)
    try:
        sent = json.loads(body)
    except (ValueError, RecursionError):
        sent = None
    return (sent, None) if isinstance(sent, dict) else (None, _refused(NOT_UNDERSTOOD, 400))


def make_app(ledger=None, connect=connect):
    library = load_library()
    desk = Desk(library, Limits(ledger or shared_ledger()), connect)
    behind_google = bool(os.environ.get("K_SERVICE"))
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    data = {
        "samples": [{"id": sample.id, "text": sample.text} for sample in desk.samples.values()],
        "guides": [{"id": sop.id, "title": sop.title, "steps": [vars(step) for step in sop.steps]}
                   for sop in library.sops.values()],
        "each": TICKETS_EACH}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Adds the safety headers. An unexpected error is logged by its type and place only, because its message
        could repeat what a visitor typed."""
        try:
            response = await call_next(request)
        except Exception as error:
            place = traceback.extract_tb(error.__traceback__)[-1]
            log.error("request failed: %s at %s:%s", type(error).__name__, Path(place.filename).name, place.lineno)
            response = _refused(FAILED, 500)
        response.headers.update(HEADERS)
        return response

    @app.get("/", response_class=HTMLResponse)
    async def page(request: Request):
        return templates.TemplateResponse(request, "index.html", {"data": data, "longest": LONGEST})

    def takes(path, work):
        @app.post(path)
        async def ask(request: Request):
            sent, refusal = await _read(request)
            if refusal:
                return refusal
            visitor = visitor_address(request.headers, request.client.host if request.client else "", behind_google)
            try:
                said = await run_in_threadpool(work, sent, visitor)
            except Refused as problem:
                return _refused(str(problem), 422)
            return JSONResponse(said, _status(said))

    for path, work in (("/answer", desk.answer), ("/reply", desk.reply), ("/handoff", desk.handoff)):
        takes(path, work)
    return app


app = make_app()
