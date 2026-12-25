"""Checks and headers applied to every request and response."""

import logging
import re

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_log = logging.getLogger(__name__)

# Any other name may be a website whose DNS was pointed at this computer
_LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?")

_CSP = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob: https://tiles.openfreemap.org",
        "connect-src 'self' https://tiles.openfreemap.org",
        "font-src 'self' https://tiles.openfreemap.org",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    )
)

# No CORS headers: other origins must not read the reports
_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": _CSP,
}


# A 2000 character report is at most 24000 bytes, even with every character escaped
_MAX_BODY = 32 * 1024


async def _read_body(receive: Receive) -> bytes | None:
    """The whole request body, or None if it is over the limit.

    Raises ConnectionError if the client leaves first.
    """
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            raise ConnectionError("client disconnected")
        body += message.get("body", b"")
        if len(body) > _MAX_BODY:
            return None
        if not message.get("more_body", False):
            return bytes(body)


def _replay(body: bytes, receive: Receive) -> Receive:
    """A receive that gives the body already read, then whatever comes next."""
    sent = False

    async def replay() -> Message:
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replay


def _is_json(scope: Scope) -> bool:
    types = Headers(scope=scope).getlist("content-type")
    return (
        len(types) == 1
        and types[0].split(";")[0].strip().lower() == "application/json"
    )


def _refusal(scope: Scope) -> JSONResponse | None:
    headers = Headers(scope=scope)
    hosts = headers.getlist("host")
    if len(hosts) != 1 or not _LOCAL_HOST.fullmatch(hosts[0].lower()):
        return JSONResponse({"detail": "host not allowed"}, status_code=400)
    # A request that may change something must come from a page this server served
    origins = [origin.lower() for origin in headers.getlist("origin")]
    if scope["method"] != "GET" and origins not in ([], [f"http://{hosts[0].lower()}"]):
        return JSONResponse({"detail": "origin not allowed"}, status_code=403)
    # A page on another site cannot send this type without asking first
    if scope["method"] == "POST" and not _is_json(scope):
        return JSONResponse({"detail": "send application/json"}, status_code=415)
    return None


class Guard:
    """Refuse outside requests, add the security headers and hide error details."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            # There are no websockets
            await send({"type": "websocket.close", "code": 1008})
            return

        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in _HEADERS.items():
                    headers[name] = value
            await send(message)

        refusal = _refusal(scope)
        if refusal is not None:
            await refusal(scope, receive, send_with_headers)
            return
        if scope["method"] == "POST":
            try:
                body = await _read_body(receive)
            except ConnectionError:
                return
            if body is None:
                too_big = JSONResponse({"detail": "body too large"}, status_code=413)
                await too_big(scope, receive, send_with_headers)
                return
            receive = _replay(body, receive)
        try:
            await self._app(scope, receive, send_with_headers)
        except Exception as error:
            # Only the type: a message or traceback can hold report text
            _log.error("request failed (%s)", type(error).__name__)
            if not started:
                response = JSONResponse({"detail": "internal error"}, status_code=500)
                await response(scope, receive, send_with_headers)
