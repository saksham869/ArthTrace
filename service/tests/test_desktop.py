"""ArthTrace as one program on a CA firm's computer (arth_service/desktop.py): the service under /api and the screens,
built as plain files, at /, on one address that listens on this computer only."""
import os
import re
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arth_service import desktop

BUILT = os.environ.get("ARTH_SCREENS")  # CI's web job: the real screens, built with ARTH_EXPORT=1
RUN, CASE = "0123456789abcdef", "fedcba9876543210"


@pytest.fixture
def screens(tmp_path) -> Path:
    """Screens shaped as the export writes them: a page per folder, its data beside it, and a 404 page."""
    folder = tmp_path / "screens"
    (folder / "runs").mkdir(parents=True)
    (folder / "index.html").write_text("<title>ArthTrace</title>new case")
    (folder / "runs" / "index.html").write_text("a run's page")
    (folder / "runs" / "index.txt").write_text("the run page's data")
    (folder / "404.html").write_text("no such page")
    return folder


def test_the_screens_and_the_service_share_one_address(tmp_path, screens):
    client = TestClient(desktop.create_desktop_app(tmp_path / "data", screens))
    assert "new case" in client.get("/").text
    assert client.get(f"/runs/?id={RUN}").text == "a run's page"
    assert client.get("/runs/index.txt").text == "the run page's data"  # a file of the screens, never taken for a run
    assert client.get("/api/").json()["service"] == "ArthTrace"
    assert [pack["id"] for pack in client.get("/api/workflows").json()][:1] == ["itr3_fno"]
    missing = client.get("/no-such-page/")
    assert (missing.status_code, missing.text) == (404, "no such page")


def test_an_old_address_of_a_run_or_a_case_moves_to_its_new_one(tmp_path, screens):
    client = TestClient(desktop.create_desktop_app(tmp_path / "data", screens), follow_redirects=False)
    moved = client.get(f"/runs/{RUN}")
    assert (moved.status_code, moved.headers["location"]) == (307, f"/runs/?id={RUN}")
    assert client.get(f"/cases/{CASE}/").headers["location"] == f"/cases/?id={CASE}"
    assert client.get(f"/api/runs/{RUN}").status_code == 404  # the service's own addresses are left alone


def test_without_built_screens_the_program_says_how_to_build_them(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(desktop.SCREENS_ENV, raising=False)
    monkeypatch.setattr(desktop, "BESIDE", tmp_path / "web" / "out")
    assert desktop.main(["--data", str(tmp_path / "data"), "--no-browser"]) == 2
    said = capsys.readouterr().err
    assert "the screens are not built in" in said and "ARTH_EXPORT=1 npm run build" in said


def test_a_busy_port_gives_way_to_the_next_free_one():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        busy = taken.getsockname()[1]
        assert desktop.free_port(busy) not in (busy, None)


@pytest.mark.skipif(not BUILT, reason="the screens are built in CI's web job, which sets ARTH_SCREENS")
def test_the_built_screens_load_from_the_program(tmp_path):
    client = TestClient(desktop.create_desktop_app(tmp_path / "data", Path(BUILT)))
    home = client.get("/")
    assert home.status_code == 200 and "ArthTrace" in home.text
    scripts = re.findall(r'src="(/_next/static/[^"]+\.js)"', home.text)
    assert scripts and all(client.get(script).status_code == 200 for script in scripts)
    for page in ("/cases/", f"/cases/?id={CASE}", f"/runs/?id={RUN}", "/rules/", "/maps/", "/workflows/", "/settings/"):
        assert client.get(page).status_code == 200, page
    assert client.get("/no-such-page/").status_code == 404
