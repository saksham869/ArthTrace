"""ArthTrace on one computer, as one program: the service's API under /api and the screens at /, built as plain files
(ARTH_EXPORT=1 npm run build in web/ writes them to web/out). A CA firm runs it on its own machine and works in a
browser; it listens on this computer only, and every case stays in its data folder.

    arthtrace [--data FOLDER] [--screens FOLDER] [--port N] [--no-browser]
"""

from __future__ import annotations

import argparse
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .guard import LocalOnly
from .main import create_app
from .store import data_dir

HOST = "127.0.0.1"  # this computer only: nothing on the network reaches it
PORT = 8710  # a port few programs use; when it is busy, the next free one is taken
SCREENS_ENV = "ARTH_SCREENS"
BESIDE = Path(__file__).resolve().parents[2] / "web" / "out"  # the screens built in this repository
# A run's or a case's page before its id moved into the query: /runs/<id> is now /runs/?id=<id>
_OLD_ADDRESS = re.compile(r"/(runs|cases)/([0-9a-f]{16})/?")


class ScreensMissing(Exception):
    """The screens are not built where the program looked for them."""


def screens_folder(given: Path | None = None) -> Path:
    """The built screens: the folder given, else ARTH_SCREENS, else web/out in this repository."""
    named = given or (Path(os.environ[SCREENS_ENV]) if os.environ.get(SCREENS_ENV) else None)
    folder = named or BESIDE
    if not (folder / "index.html").is_file():
        raise ScreensMissing(
            f"the screens are not built in {folder}: build them with ARTH_EXPORT=1 npm run build in web/, "
            "or give the folder they are in with --screens"
        )
    return folder.resolve()


def create_desktop_app(data: Path | None = None, screens: Path | None = None) -> FastAPI:
    """The service under /api and the screens at /, on one address, so the screens call the API as /api/..."""
    folder = screens_folder(screens)
    app = FastAPI(title="ArthTrace", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def old_addresses(request: Request, call_next):
        found = _OLD_ADDRESS.fullmatch(request.url.path)
        if found:
            return RedirectResponse(f"/{found[1]}/?id={found[2]}", status_code=307)
        return await call_next(request)

    app.mount("/api", create_app(data))
    app.mount("/", StaticFiles(directory=folder, html=True), name="screens")
    app.add_middleware(LocalOnly)  # the screens too: only this computer's address, and no other site's frame
    return app


def free_port(preferred: int) -> int:
    """The preferred port if nothing on this computer holds it, else the next free one of the 20 after it."""
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((HOST, port))
            except OSError:
                continue
            return port
    raise OSError(f"ports {preferred} to {preferred + 19} are all in use on this computer: give another with --port")


def open_when_ready(url: str, port: int, wait: float = 60.0) -> bool:
    """Opens the screens in the browser once the program answers, so the first page is never an error."""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=1):
                return webbrowser.open(url)
        except OSError:
            time.sleep(0.25)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="arthtrace", description="ArthTrace on this computer: the screens and the service as one program."
    )
    kept = "where cases and runs are kept (default: ARTH_DATA, else ~/arth-private/service)"
    parser.add_argument("--data", type=Path, help=kept)
    built = "where the built screens are (default: ARTH_SCREENS, else web/out)"
    parser.add_argument("--screens", type=Path, help=built)
    listens = f"the port on this computer (default {PORT}, or the next free one)"
    parser.add_argument("--port", type=int, default=PORT, help=listens)
    parser.add_argument("--no-browser", action="store_true", help="start without opening the browser")
    args = parser.parse_args(argv)
    try:
        data = args.data.expanduser().resolve() if args.data else data_dir()
        app = create_desktop_app(data, args.screens)
        port = free_port(args.port)
    except (ScreensMissing, OSError, RuntimeError) as exc:
        print(f"arthtrace: {exc}", file=sys.stderr)
        return 2
    url = f"http://{HOST}:{port}/"
    print(f"ArthTrace is open at {url} on this computer only. Its cases are kept in {data}.", flush=True)
    print("To stop it, close this window or press Ctrl+C.", flush=True)
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(url, port), daemon=True).start()
    import uvicorn

    uvicorn.run(app, host=HOST, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
