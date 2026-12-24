"""Finding the tools ArthTrace uses when a computer has them: LibreOffice for the formula check, wherever its
installer puts it (Tesseract's finding is tested with the scans, in test_scans.py)."""
from arth_engine.export import formula_check


def test_libreoffice_is_found_where_it_is_named_on_the_path_or_where_its_windows_installer_puts_it(tmp_path):
    named = tmp_path / "tools" / "soffice"
    named.parent.mkdir()
    named.write_text("")
    soffice = lambda name: "/usr/bin/soffice" if name == "soffice" else None  # noqa: E731
    libreoffice = lambda name: "/usr/bin/libreoffice" if name == "libreoffice" else None  # noqa: E731
    nowhere = lambda name: None  # noqa: E731
    find = formula_check.find_libreoffice
    assert find({"ARTH_LIBREOFFICE": str(named)}, windows=False, which=soffice) == str(named)
    assert find({"ARTH_LIBREOFFICE": str(tmp_path / "gone")}, windows=False, which=soffice) is None
    assert find({}, windows=False, which=soffice) == "/usr/bin/soffice"
    assert find({}, windows=False, which=libreoffice) == "/usr/bin/libreoffice"
    program = tmp_path / "Program Files" / "LibreOffice" / "program" / "soffice.exe"
    places = {"ProgramFiles": str(tmp_path / "Program Files")}
    assert find(places, windows=True, which=nowhere) is None
    program.parent.mkdir(parents=True)
    program.write_text("")
    assert find(places, windows=True, which=nowhere) == str(program)
    assert find(places, windows=True, which=soffice) == "/usr/bin/soffice"  # the PATH first


def test_how_to_install_libreoffice_names_its_download_page_on_windows():
    assert formula_check.DOWNLOAD in formula_check.how_to_install(windows=True)
    assert "libreoffice" in formula_check.how_to_install(windows=False)


def test_with_no_libreoffice_the_status_says_why_and_how_to_install_it(monkeypatch):
    monkeypatch.setattr(formula_check, "find_libreoffice", lambda: None)
    status = formula_check.status()
    assert status["available"] is False and status["program"] is None
    assert "not installed" in status["problem"] and status["install"] == formula_check.how_to_install()
    monkeypatch.setenv("ARTH_LIBREOFFICE", "/nowhere/soffice")
    assert formula_check.status()["problem"] == "ARTH_LIBREOFFICE names /nowhere/soffice, and there is no program there"
