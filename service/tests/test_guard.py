"""Only ArthTrace's own pages use it (arth_service/guard.py): a request that comes by another name, as a website
that points its own name at this computer sends it (DNS rebinding), is refused; a change sent from another
website's page (cross-site request forgery) is refused and changes nothing; and no other site may show its pages in
a frame (clickjacking). A script on this computer, which names no page, goes through."""
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arth_service import desktop, guard
from arth_service.main import create_app

HERE = "http://127.0.0.1:8710"
OTHER = "https://news.example"  # a website open in the same browser


@pytest.fixture
def data(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data) -> TestClient:
    return TestClient(create_app(data), base_url=HERE)


def a_backup() -> bytes:
    """Any zip will do: a change from another site is refused before its body is read."""
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w") as made:
        made.writestr("backup.json", "{}")
    return blob.getvalue()


def test_the_names_a_browser_gives_this_computer_are_answered(client):
    for host in ("127.0.0.1:8710", "localhost:8710", "[::1]:8710", "LocalHost:8710", "127.0.0.1"):
        assert client.get("/settings", headers={"host": host}).status_code == 200, host
    assert "testserver" not in guard.LOCAL_HOSTS  # TestClient's own name is let through in tests only
    assert [guard.host_name(host) for host in ("[::1]:8710", "127.0.0.1:8710", "LOCALHOST", "::1")] == [
        "::1", "127.0.0.1", "localhost", "::1"]


def test_a_request_by_another_name_is_refused_so_a_rebound_name_reads_nothing(client):
    for host in ("news.example:8710", "127.0.0.1.news.example:8710", "localhost.news.example", "0.0.0.0:8710"):
        for path in ("/cases", "/backup", "/settings"):
            refused = client.get(path, headers={"host": host})
            assert (refused.status_code, refused.json()) == (403, {"detail": guard.WRONG_HOST}), (host, path)
    assert guard.refusal([]) == guard.WRONG_HOST  # no host at all
    assert guard.refusal([(b"host", b"127.0.0.1:8710"), (b"host", b"news.example")]) == guard.WRONG_HOST


def test_a_change_from_another_websites_page_is_refused_and_changes_nothing(client, data):
    sent = (
        ("POST", "/samples/itr3_fno", {}),
        ("PUT", "/settings", {"json": {"firm_ref": "FIRM-001"}}),
        ("POST", "/restore", {"files": {"file": ("arthtrace-backup.zip", a_backup(), "application/zip")}}),
        ("POST", "/cases", {"json": {"firm_ref": "FIRM-001", "case_ref": "SYN-001", "tax_year": "2025-26",
                                     "origin": "synthetic"}}),  # fmt: skip
        ("DELETE", "/cases/0123456789abcdef/documents/a.csv", {}),
    )
    for page in ({"origin": OTHER}, {"origin": "null"}, {"sec-fetch-site": "cross-site"}):
        for method, path, body in sent:
            refused = client.request(method, path, headers=page, **body)
            assert (refused.status_code, refused.json()) == (403, {"detail": guard.NOT_ITS_OWN}), (page, path)
    assert client.get("/cases").json() == {"cases": []} and client.get("/settings").json()["firm_ref"] is None
    assert not (data / "settings.json").exists()


def test_a_change_from_its_own_pages_from_the_dev_server_or_from_no_page_goes_through(client):
    own = {"origin": HERE, "sec-fetch-site": "same-origin"}
    assert client.put("/settings", json={"firm_ref": "FIRM-001"}, headers=own).status_code == 200
    dev = {"origin": "http://localhost:3000", "sec-fetch-site": "cross-site"}  # npm run dev in web/
    assert client.put("/settings", json={"firm_ref": "FIRM-002"}, headers=dev).status_code == 200
    assert client.put("/settings", json={"firm_ref": "FIRM-003"}).status_code == 200  # a script: no page named
    by_name = {"host": "localhost:8710", "origin": "http://localhost:8710"}
    assert client.put("/settings", json={"firm_ref": "FIRM-004"}, headers=by_name).status_code == 200
    other_port = {"origin": "http://127.0.0.1:9000"}  # another program's page on this computer is not ArthTrace's
    assert client.put("/settings", json={"firm_ref": "FIRM-005"}, headers=other_port).status_code == 403
    assert client.get("/settings").json()["firm_ref"] == "FIRM-004"


def test_another_website_may_ask_but_its_page_cannot_read_the_answer(client):
    asked = client.get("/cases", headers={"origin": OTHER})
    assert asked.status_code == 200 and "access-control-allow-origin" not in asked.headers  # the browser keeps it
    dev = client.get("/cases", headers={"origin": "http://localhost:3000"})
    assert dev.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_every_answer_says_only_its_own_pages_may_frame_it(tmp_path, client):
    framing = {"x-frame-options": "SAMEORIGIN", "content-security-policy": "frame-ancestors 'self'",
               "x-content-type-options": "nosniff", "referrer-policy": "no-referrer"}  # fmt: skip
    refused = client.get("/cases", headers={"host": "news.example"})
    for answer in (client.get("/settings"), client.get("/no-such-address"), refused):
        assert {name: answer.headers.get(name) for name in framing} == framing
    screens = tmp_path / "screens"
    screens.mkdir()
    (screens / "index.html").write_text("<title>ArthTrace</title>new case")
    one = TestClient(desktop.create_desktop_app(tmp_path / "one", screens), base_url=HERE)
    for answer in (one.get("/"), one.get("/api/settings")):
        assert {name: answer.headers.get(name) for name in framing} == framing
        assert answer.headers.get_list("x-frame-options") == ["SAMEORIGIN"]  # said once, not by both layers
    assert one.get("/", headers={"host": "news.example:8710"}).status_code == 403  # the screens too
    assert one.post("/api/samples/itr3_fno", headers={"origin": OTHER}).status_code == 403
