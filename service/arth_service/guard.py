"""Only ArthTrace's own pages use it.

The program listens on this computer only, but a website open in the same browser can still reach that address:
by a name of its own that it points at this computer (DNS rebinding), to read what ArthTrace answers; by a form or
script on its own page that sends a change (cross-site request forgery), such as a made-up backup to restore; or by
showing ArthTrace's pages inside its own under a decoy, so a click lands on ArthTrace (clickjacking). So every
request must name this computer as its host; a change must come from ArthTrace's own address, from the screens' dev
server, or from no page at all, as a script on this computer sends it; and only ArthTrace's own pages may frame its
pages. A browser reads an answer from another site only when CORS allows it, which main.py allows the dev server
alone.
"""

from __future__ import annotations

import json

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
HOSTS = LOCAL_HOSTS  # read at each request; the service's tests add TestClient's own host (tests/conftest.py)
DEV_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")  # the screens' dev server: npm run dev in web/
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})  # these change nothing here
HEADERS = (
    (b"x-frame-options", b"SAMEORIGIN"),
    (b"content-security-policy", b"frame-ancestors 'self'"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
)
WRONG_HOST = ("ArthTrace answers only at this computer's own address, such as http://127.0.0.1:8710/, and this "
              "request came by another name. Open ArthTrace at the address its window shows.")  # fmt: skip
NOT_ITS_OWN = ("ArthTrace takes changes only from its own pages, and this one came from another website, so "
               "nothing was changed.")  # fmt: skip


def host_name(host: str) -> str:
    """The name in a Host header without its port: 127.0.0.1:8710 gives 127.0.0.1, and [::1]:8710 gives ::1."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[1:host.index("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def own_origin(origin: str, host: str) -> bool:
    """Whether a change's Origin is the address the request came to, or the screens' dev server. A sandboxed
    frame's Origin, null, is neither."""
    return origin.lower() == f"http://{host.strip().lower()}" or origin in DEV_ORIGINS


def refusal(headers: list[tuple[bytes, bytes]]) -> str | None:
    """Why a request is refused, or None when it may go on."""
    hosts = [value.decode("latin-1") for name, value in headers if name.lower() == b"host"]
    if len(hosts) != 1 or host_name(hosts[0]) not in HOSTS:
        return WRONG_HOST
    return None


def change_refusal(headers: list[tuple[bytes, bytes]], host: str) -> str | None:
    """Why a change (POST, PUT, PATCH or DELETE) is refused, or None. A browser names the page that sent it in
    Origin, and in Sec-Fetch-Site whether that page is another site's; a script on this computer sends neither."""
    found = {name.lower(): value.decode("latin-1") for name, value in headers}
    origin, site = found.get(b"origin"), found.get(b"sec-fetch-site")
    if origin is not None and not own_origin(origin, host):
        return NOT_ITS_OWN
    if origin is None and site == "cross-site":
        return NOT_ITS_OWN
    return None


class LocalOnly:
    """ASGI middleware: each request must come to this computer's address, each change from ArthTrace's own pages,
    and every answer says that only ArthTrace's own pages may frame it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = list(scope.get("headers", []))
        reason = refusal(headers)
        if reason is None and scope["method"] not in SAFE_METHODS:
            host = next(value.decode("latin-1") for name, value in headers if name.lower() == b"host")
            reason = change_refusal(headers, host)
        if reason is not None:
            await _refuse(send, reason)
            return

        async def framed(message):
            if message["type"] == "http.response.start":
                given = list(message.get("headers", []))
                present = {name.lower() for name, _ in given}
                added = [(name, value) for name, value in HEADERS if name not in present]
                message = dict(message, headers=given + added)
            await send(message)

        await self.app(scope, receive, framed)


async def _refuse(send, reason: str) -> None:
    body = json.dumps({"detail": reason}).encode("utf-8")
    head = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii")), *HEADERS]
    await send({"type": "http.response.start", "status": 403, "headers": head})
    await send({"type": "http.response.body", "body": body})
