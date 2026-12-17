"""Password-protected PDFs: an unlocked copy that reads exactly like the original, made with a password
that is used once and kept nowhere.

The locked sample is testpack/pdf_samples.py's statement with the password 1234 (RC4, 40-bit); the
RC4-128 and AES variants are made here with pypdf, from the same made-up statement.
"""
from __future__ import annotations

import io

import pytest
from pypdf import PdfReader, PdfWriter

from arth_engine import cli
from arth_engine.kernel import pdf

import pdf_samples  # testpack is on the path (conftest.py)

SECRET = "s3cret-Pass-9"


def locked_with(algorithm: str, password: str = SECRET, owner: str | None = None) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_samples.STATEMENT)))
    writer.encrypt(user_password=password, owner_password=owner, algorithm=algorithm)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    yield
    pdf.forget()


def test_the_unlocked_copy_reads_exactly_like_the_statement():
    copy = pdf.unlock(pdf_samples.LOCKED, pdf_samples.PASSWORD)
    assert pdf.is_locked(pdf_samples.LOCKED) and not pdf.is_locked(copy)
    assert pdf.read(copy) == pdf.read(pdf_samples.STATEMENT)


def test_the_same_file_and_password_always_give_the_same_copy():
    assert pdf.unlock(pdf_samples.LOCKED, "1234") == pdf.unlock(pdf_samples.LOCKED, "1234")


@pytest.mark.parametrize("algorithm", ["RC4-40", "RC4-128", "AES-128", "AES-256"])
def test_rc4_and_aes_locks_open_with_their_password(algorithm):
    locked = locked_with(algorithm)
    with pytest.raises(pdf.PdfRefused, match="password-protected"):
        pdf.read(locked)
    assert pdf.read(pdf.unlock(locked, SECRET)) == pdf.read(pdf_samples.STATEMENT)


def test_the_owner_password_opens_it_too():
    locked = locked_with("AES-256", password="user-pass", owner="owner-pass")
    assert pdf.read(pdf.unlock(locked, "owner-pass")) == pdf.read(pdf_samples.STATEMENT)


def test_a_pdf_that_only_limits_printing_opens_without_a_password():
    restricted = locked_with("AES-128", password="", owner="owner-pass")
    assert not pdf.is_locked(restricted)
    assert pdf.read(restricted) == pdf.read(pdf_samples.STATEMENT)


@pytest.mark.parametrize(
    ("blob", "password", "reason"),
    [
        (pdf_samples.LOCKED, "4321", "the password does not open this PDF"),
        (pdf_samples.LOCKED, "", "the password does not open this PDF"),
        (pdf_samples.STATEMENT, "1234", "the PDF needs no password"),
        (b"pay_date,payer\n", "1234", "not a PDF file"),
    ],
)
def test_unlocking_is_refused_with_the_reason(blob, password, reason):
    with pytest.raises(pdf.PdfRefused, match=reason):
        pdf.unlock(blob, password)


def test_arth_unlock_asks_for_the_password_and_writes_a_copy(tmp_path, monkeypatch, capsys):
    locked = tmp_path / "statement-locked.pdf"
    locked.write_bytes(pdf_samples.LOCKED)
    prompts: list[str] = []
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: prompts.append(prompt) or pdf_samples.PASSWORD)
    assert cli.main(["unlock", str(locked), str(tmp_path / "statement.pdf")]) == 0
    assert prompts == ["Password for statement-locked.pdf: "]
    assert pdf.read((tmp_path / "statement.pdf").read_bytes()) == pdf.read(pdf_samples.STATEMENT)
    assert "the password was not kept" in capsys.readouterr().out


def test_arth_unlock_refuses_a_wrong_password_and_never_overwrites_a_file(tmp_path, monkeypatch, capsys):
    locked = tmp_path / "locked.pdf"
    locked.write_bytes(pdf_samples.LOCKED)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "wrong")
    assert cli.main(["unlock", str(locked), str(tmp_path / "copy.pdf")]) == 2
    assert not (tmp_path / "copy.pdf").exists()
    (tmp_path / "copy.pdf").write_bytes(b"keep me")
    assert cli.main(["unlock", str(locked), str(tmp_path / "copy.pdf")]) == 2
    assert (tmp_path / "copy.pdf").read_bytes() == b"keep me"
    refused = capsys.readouterr().err
    assert "the password does not open this PDF" in refused and "already exists" in refused
