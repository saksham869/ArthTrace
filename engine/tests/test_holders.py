"""HOLDER-MATCH: every file that names its holder names the same one, and no holder's detail leaves the check.

The rules run first on marks made here, then through whole runs: the made-up Groww ledger and bank
statements of testpack/ (ledger_samples.py, bank_samples.py) and the made-up dividend statement
(pdf_samples.py). Every name, PAN and account number here is made up.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from arth_engine.errors import InvariantBroken, RowError
from arth_engine.kernel import holders, pdf
from arth_engine.kernel.holders import (
    ACCOUNT,
    APART,
    CONSISTENT,
    NAME,
    SAME,
    SIMILAR,
    TAX_ID,
    HolderMark,
    compare_ids,
    compare_names,
    name_words,
)
from arth_engine.local import load_case, local_ports
from arth_engine.model import Document, SourceLocation
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS, LEDGER_BANK
from arth_engine.packs.banking.adapters.bank_statement import BankStatementTemplate
from arth_engine.packs.foreign_income.adapters.sample_statement import SampleDividendStatement
from arth_engine.packs.funds.adapters.groww_ledger import GrowwFundsLedger
from arth_engine.runner import run

import bank_samples  # testpack is on the path (conftest.py)
import fsi_samples
import ledger_samples
import pdf_samples

ISSUERS = {TAX_ID: "IN", NAME: "", ACCOUNT: "broker.ucc"}
LABELS = {TAX_ID: "PAN", NAME: "Client Name", ACCOUNT: "Client Code"}


@pytest.fixture(autouse=True)
def fresh_reads():
    pdf.forget()
    yield
    pdf.forget()


def sha(n: int) -> str:
    return f"{n:064x}"


def documents(*numbers: int) -> tuple[Document, ...]:
    return tuple(Document(sha256=sha(n), name=f"file-{n}.pdf", size=1, kind="k", layout="l") for n in numbers)


def mark(n: int, kind: str, value: str, *, row: int = 2, issuer: str | None = None, masked: bool = False) -> HolderMark:
    source = SourceLocation(sha(n), 1, row)
    return HolderMark(kind, ISSUERS[kind] if issuer is None else issuer, LABELS[kind], source, value, masked)


def codes(findings) -> list[tuple[str, str]]:
    return sorted((finding.code, finding.severity) for finding in findings)


# The rules, on marks made here.


def test_names_are_compared_without_case_punctuation_order_or_honorifics():
    assert name_words("Smt. ASHA  verma") == name_words("Verma, Asha") == ("asha", "verma")
    assert compare_names(name_words("Mr Ravi Kumar"), name_words("KUMAR RAVI")) == (SAME, "")


def test_an_initial_or_a_missing_word_could_be_one_persons_name():
    assert compare_names(name_words("A. Verma"), name_words("Asha Verma")) == (
        SIMILAR, "one gives an initial where the other gives the word in full")  # fmt: skip
    missing = "one has a word the other does not"
    assert compare_names(name_words("Asha Verma"), name_words("Asha Rani Verma")) == (SIMILAR, missing)


def test_initials_alone_or_another_word_make_another_name():
    assert compare_names(name_words("A V"), name_words("Asha Verma"))[0] == APART
    assert compare_names(name_words("Asha Verma"), name_words("Ravi Verma"))[0] == APART


def test_either_name_may_be_the_one_with_the_initial():
    for left, right in (("Asha Verma", "A. Verma"), ("A. Verma", "Asha Verma"), ("Asha Rani Verma", "Asha Verma")):
        assert compare_names(name_words(left), name_words(right))[0] == SIMILAR, (left, right)


def test_ids_are_compared_in_full_or_on_the_characters_a_mask_shows():
    assert compare_ids("ABCDE1234F", "ABCDE1234F") == SAME
    assert compare_ids("ABCDE1234F", "ZZZZZ9999Z") == APART
    assert compare_ids("*****1234F", "ABCDE1234F") == CONSISTENT
    assert compare_ids("*****9999Z", "ABCDE1234F") == APART
    assert compare_ids("****4321", "123456784321") == CONSISTENT  # a bank shows the last digits only
    assert compare_ids("****4321", "123456781234") == APART


def test_a_different_pan_tells_two_holders_apart_whatever_their_names():
    marks = [mark(1, TAX_ID, "ABCDE1234F"), mark(1, NAME, "Asha Verma", row=3),
             mark(2, TAX_ID, "ZZZZZ9999Z"), mark(2, NAME, "Asha Verma", row=3)]  # fmt: skip
    findings, summary = holders.check(documents(1, 2), marks)
    assert codes(findings) == [("E17", "high")]
    (finding,) = findings
    assert "their PAN differs" in finding.detail["what"]
    assert [(line["document_sha256"], line["row"], line["role"]) for line in finding.detail["lines"]] == [
        (sha(1), 2, "PAN"), (sha(2), 2, "PAN")]  # fmt: skip
    assert summary["verdict"] == "different" and len(summary["holders"]) == 2


def test_one_pan_with_names_that_cannot_be_one_persons_is_for_the_ca():
    marks = [mark(1, TAX_ID, "ABCDE1234F"), mark(1, NAME, "Asha Verma", row=3),
             mark(2, TAX_ID, "ABCDE1234F"), mark(2, NAME, "Ravi Kumar", row=3)]  # fmt: skip
    findings, summary = holders.check(documents(1, 2), marks)
    assert codes(findings) == [("E18", "medium")]
    assert summary["verdict"] == "same" and summary["raised"] == ["E18"] and summary["linked_by"] == ["tax_id"]
    assert "Their names differ: see E18" in holders.summary_text(summary)


def test_an_account_printed_in_full_links_two_files_and_a_masked_one_does_not():
    marks = [mark(1, ACCOUNT, "1234567890"), mark(1, NAME, "Asha Verma", row=3), mark(2, ACCOUNT, "1234567890"),
             mark(3, ACCOUNT, "******7890", masked=True)]  # fmt: skip
    findings, summary = holders.check(documents(1, 2, 3), marks)
    assert findings == []
    by_document = {item["document_sha256"]: item["holder"] for item in summary["documents"]}
    assert by_document[sha(1)] == by_document[sha(2)] != by_document[sha(3)]
    assert summary["verdict"] == "unsure"  # the third shares nothing that can tell, either way
    outcomes = {tuple(item["documents"]): item["outcome"] for item in summary["comparisons"]}
    assert outcomes[(sha(1), sha(3))] == CONSISTENT


def test_accounts_that_differ_are_no_conflict_but_names_that_cannot_be_one_persons_are():
    marks = [mark(1, ACCOUNT, "1111111111"), mark(1, NAME, "Asha Verma", row=3),
             mark(2, ACCOUNT, "2222222222"), mark(2, NAME, "Ravi Kumar", row=3)]  # fmt: skip
    findings, summary = holders.check(documents(1, 2), marks)
    assert codes(findings) == [("E17", "high")]
    assert "their names cannot be one person's" in findings[0].detail["what"]
    assert [line["role"] for line in findings[0].detail["lines"]] == ["Client Name", "Client Name"]


def test_names_that_could_be_one_persons_with_nothing_else_are_for_the_ca():
    findings, summary = holders.check(documents(1, 2), [mark(1, NAME, "Asha Verma"), mark(2, NAME, "A. Verma")])
    assert codes(findings) == [("E18", "medium")]
    assert "one gives an initial" in findings[0].detail["what"]
    assert summary["verdict"] == "unsure"


def test_equal_names_link_files_but_never_across_different_pans():
    marks = [mark(1, NAME, "Asha Verma"), mark(2, NAME, "VERMA ASHA"), mark(2, TAX_ID, "ABCDE1234F", row=3),
             mark(3, NAME, "Asha Verma"), mark(3, TAX_ID, "ZZZZZ9999Z", row=3)]  # fmt: skip
    findings, summary = holders.check(documents(1, 2, 3), marks)
    assert codes(findings) == [("E17", "high")]  # files 2 and 3: one name, two PANs
    groups = sorted(len(holder["documents"]) for holder in summary["holders"])
    assert groups == [1, 2]  # file 1 joins one of them by name, never both


def test_files_that_name_no_holder_are_not_checked():
    findings, summary = holders.check(documents(1, 2), [])
    assert findings == [] and summary["verdict"] == "none"
    assert all(item["marks"] == [] and item["holder"] is None for item in summary["documents"])
    one = holders.check(documents(1, 2), [mark(1, NAME, "Asha Verma")])[1]
    assert one["verdict"] == "single"
    assert holders.summary_text(one) == (
        "One file names its holder; no other file names one to check it against. "
        "1 of the 2 files name no holder and were not checked."
    )


def test_a_name_of_honorifics_only_gives_nothing_to_compare():
    findings, summary = holders.check(documents(1, 2), [mark(1, NAME, "Mr."), mark(2, NAME, "Shri")])
    assert findings == [] and summary["verdict"] == "none"


def test_a_mark_that_is_not_one_of_the_cases_files_stops_the_run():
    with pytest.raises(InvariantBroken):
        holders.check(documents(1), [mark(2, NAME, "Asha Verma")])


def test_no_value_is_printed_or_kept():
    marks = [mark(1, TAX_ID, "ABCDE1234F"), mark(2, TAX_ID, "ZZZZZ9999Z"), mark(2, NAME, "Asha Verma", row=3)]
    findings, summary = holders.check(documents(1, 2), marks)
    kept = json.dumps([finding.to_canonical() for finding in findings]) + json.dumps(summary) + repr(marks)
    for value in ("ABCDE1234F", "ZZZZZ9999Z", "Asha", "Verma"):
        assert value not in kept


# Each adapter's marks, by place.


def test_the_groww_ledger_gives_its_clients_codes_pan_and_name_by_line():
    marks = GrowwFundsLedger().holder(ledger_samples.LEDGER, "groww.funds_ledger_pdf/v1", sha(1), "ledger.pdf")
    assert [(m.label, m.kind, m.issuer, m.source.page, m.source.row) for m in marks] == [
        ("Unique Client Code", ACCOUNT, "groww.ucc", 1, 2),
        ("PAN", TAX_ID, "IN", 1, 2),
        ("Client Name", NAME, "", 1, 3),
        ("Back-office Client Code", ACCOUNT, "groww.back_office", 1, 3),
    ]
    raws = GrowwFundsLedger().parse(ledger_samples.LEDGER, "groww.funds_ledger_pdf/v1", sha(1), "ledger.pdf")
    assert not any("ABCDE1234F" in text or "Sample Client" in text for row in raws for _, text in row.cells)


def test_the_dividend_statement_gives_its_account():
    layout = "example.dividend_statement_pdf/v1"
    (account,) = SampleDividendStatement().holder(pdf_samples.STATEMENT, layout, sha(1), "s.pdf")
    assert (account.kind, account.issuer, account.label) == (ACCOUNT, "example.global_brokerage", "Account")
    assert account.source.page == 1
    line = pdf.read(pdf_samples.STATEMENT).pages[0].lines[account.source.row - 1]
    assert line.text.startswith("Account ")


def test_the_bank_template_reads_its_holder_columns_and_keeps_them_out_of_its_rows():
    adapter = BankStatementTemplate()
    layout = adapter.detect(bank_samples.NAMED)
    assert layout == adapter.detect(bank_samples.BANK) == "arthtrace.bank_statement_csv/v1"
    name, account = adapter.holder(bank_samples.NAMED, layout, sha(1), "bank.csv")
    assert (name.kind, name.label, name.source.row) == (NAME, "account_holder", 2)
    assert (account.kind, account.issuer, account.masked) == (ACCOUNT, "bank", True)
    rows = adapter.parse(bank_samples.NAMED, layout, sha(1), "bank.csv")
    assert all(column not in ("account_holder", "account_number") for row in rows for column, _ in row.cells)
    assert rows == adapter.parse(bank_samples.BANK, layout, sha(1), "bank.csv")  # the same rows, holder or not
    assert adapter.holder(bank_samples.BANK, layout, sha(1), "bank.csv") == ()


def test_a_bank_statement_that_names_two_holders_is_refused_by_line_and_column():
    text = bank_samples.NAMED.decode().splitlines()
    text[4] = text[4].replace("Sample Client (made up)", "Other Client (made up)")
    with pytest.raises(RowError) as refused:
        BankStatementTemplate().holder("\n".join(text).encode(), "arthtrace.bank_statement_csv/v1", sha(1), "bank.csv")
    assert "row 5" in str(refused.value) and "account_holder" in str(refused.value)
    assert "differs from row 2" in str(refused.value) and "Other Client" not in str(refused.value)


# Whole runs.


def ledger_bank_case(folder: Path, bank: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ledger.pdf").write_bytes(ledger_samples.LEDGER)
    (folder / "bank.csv").write_bytes(bank)
    case = dict(bank_samples.CASE, documents=["ledger.pdf", "bank.csv"])
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return folder


def test_a_ledger_and_its_clients_bank_statement_are_one_holder(tmp_path):
    folder = ledger_bank_case(tmp_path / "case", bank_samples.NAMED)
    case = load_case(folder)
    result = run(case, LEDGER_BANK, local_ports(folder))
    summary = result.manifest["holders"]
    assert summary["verdict"] == "same" and summary["linked_by"] == ["name"] and summary["raised"] == []
    assert {"id": "HOLDER-MATCH", "version": "0.1.0"} in result.manifest["checks"]
    assert not [finding for finding in result.findings if finding.check_id == "HOLDER-MATCH"]
    assert summary == result.holders
    write_all(result, case, tmp_path / "out")
    with zipfile.ZipFile(tmp_path / "out" / "working_paper.xlsx") as paper:
        text = "".join(paper.read(name).decode() for name in paper.namelist() if name.endswith(".xml"))
    assert "Every file that names its holder names the same one: 2 files, linked by name." in text


def test_someone_elses_bank_statement_is_e17_at_both_names(tmp_path):
    folder = ledger_bank_case(tmp_path / "case", bank_samples.OTHER)
    result = run(load_case(folder), LEDGER_BANK, local_ports(folder))
    (finding,) = [finding for finding in result.findings if finding.check_id == "HOLDER-MATCH"]
    assert (finding.code, finding.severity) == ("E17", "high")
    ledger, bank = (document.sha256 for document in result.documents)
    places = sorted((line["document_sha256"], line["page"], line["row"], line["role"]) for line in finding.detail["lines"])
    assert places == sorted([(ledger, 1, 3, "Client Name"), (bank, None, 2, "account_holder")])
    assert result.manifest["holders"]["verdict"] == "different"


def test_the_holder_check_adds_no_holders_detail_to_any_file_a_run_writes(tmp_path):
    """The client code is left out of the scan: a real statement prints it inside its settlement numbers,
    which the entries keep as printed. This one does not, so the scan holds for every other detail."""
    folder = ledger_bank_case(tmp_path / "case", bank_samples.NAMED)
    case = load_case(folder)
    result = run(case, LEDGER_BANK, local_ports(folder))
    out = tmp_path / "out"
    write_all(result, case, out)
    written = []
    for path in sorted(out.rglob("*")):
        if path.suffix == ".xlsx":
            with zipfile.ZipFile(path) as paper:
                written.extend(paper.read(name).decode("utf-8", "replace") for name in paper.namelist())
        elif path.is_file():
            written.append(path.read_text(encoding="utf-8", errors="replace"))
    everything = "\n".join(written)
    for value in ("ABCDE1234F", "SAMPLE0000000001", "Sample Client", "XXXXXXXX4321", "********4321"):
        assert value not in everything, value


def test_a_statement_and_its_copy_for_one_account_are_one_holder(tmp_path):
    folder = tmp_path / "case"
    folder.mkdir()
    (folder / "statement.pdf").write_bytes(pdf_samples.STATEMENT)
    (folder / "statement-copy.pdf").write_bytes(pdf_samples.STATEMENT + b"\n")  # another file, the same statement
    (folder / fsi_samples.RATES_FILE).write_bytes(fsi_samples.RATES)
    documents_ = ["statement.pdf", "statement-copy.pdf"]
    (folder / "case.json").write_text(json.dumps(dict(fsi_samples.CASE, documents=documents_)), encoding="utf-8")
    result = run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))
    summary = result.manifest["holders"]
    assert summary["verdict"] == "same" and summary["linked_by"] == ["account"]
    assert {finding.code for finding in result.findings} == {"E4"}  # each dividend counted once; no holder finding
