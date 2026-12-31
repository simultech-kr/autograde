"""Read-only, release-specific student handout checks on Windows and POSIX."""
import hashlib
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import check_python_student_windows_4920 as handout
finally:
    sys.path.pop(0)


def zipped(name, page):
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        z.writestr(name, page)
    return buf.getvalue()


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    directory = tmp_path.resolve() / "실습 자료 (2)"
    directory.mkdir()
    for key, (name, _, html, _) in handout.HANDOUTS.items():
        data = f"<h1>{key} 연습</h1>\r\n".encode()
        raw = zipped(html, data)
        (directory / name).write_bytes(raw)
        monkeypatch.setitem(handout.HANDOUTS, key, (name, digest(raw), html, digest(data)))
    return directory


def test_full_handout_and_one_extracted_page(folder, capsys):
    assert handout.main([str(folder), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] and report["host"] == sys.platform
    assert report["scope"] == "student-zip"
    assert report["expected"] == ["Autograde-Bicycle.zip", "Autograde-Cafe.zip"]
    name, _, html, _ = handout.HANDOUTS["bicycle"]
    recipient = folder.parent / "학생"
    recipient.mkdir()
    (recipient / name).write_bytes((folder / name).read_bytes())
    assert handout.check(recipient, "bicycle")["passed"]
    assert not handout.check(recipient, "cafe")["passed"]
    assert not handout.check(recipient)["passed"]
    page = recipient / html
    with ZipFile(recipient / name) as z:
        page.write_bytes(z.read(html))
    assert handout.check(recipient, "bicycle", True)["code"] == "contents"
    (recipient / name).unlink()
    assert handout.check(recipient, "bicycle", True)["passed"]
    page.write_bytes(page.read_bytes().replace(b"\r\n", b"\n"))
    assert handout.check(recipient, "bicycle", True)["code"] == "mismatch"


@pytest.mark.parametrize("unexpected", ["Instructor.zip", "MAKE-LESSON.html", "desktop.ini",
                                         "Autograde-Cafe (1).zip", "20261111-개인답안.py"])
def test_unexpected_entries_are_neither_read_nor_logged(folder, capsys, unexpected, monkeypatch):
    p = folder / unexpected
    p.write_bytes(b"private")
    monkeypatch.setattr(handout, "_verified", lambda *_: pytest.fail("unexpected read"))
    assert handout.main([str(folder), "--json"]) == 1
    result = capsys.readouterr().out
    assert json.loads(result)["code"] == "contents" and "private" not in result
    assert str(folder) not in result and unexpected not in result
    assert p.read_bytes() == b"private"


def test_modified_archives_blocked_before_zip_decoding(folder, monkeypatch):
    monkeypatch.setattr(handout, "ZipFile", lambda *_: pytest.fail("unexpected ZIP open"))
    (folder / "Autograde-Bicycle.zip").write_bytes(zipped("../main.py", b"not official"))
    assert handout.check(folder)["code"] == "mismatch"


def test_html_digest_is_verified_inside_approved_zip(folder, monkeypatch):
    name, pin, html, _ = handout.HANDOUTS["cafe"]
    monkeypatch.setitem(handout.HANDOUTS, "cafe", (name, pin, html, "0" * 64))
    assert handout.check(folder)["code"] == "mismatch"


def test_blocks_links_and_detects_windows_reparse_bit(folder):
    assert handout._linked(SimpleNamespace(st_mode=stat.S_IFDIR,
                                         st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT | 16))
    (folder.parent / "alias").hardlink_to(folder / "Autograde-Bicycle.zip")
    assert handout.check(folder)["code"] == "file"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows may require elevated symlink privileges")
def test_linked_directory_refused_even_if_files_match(folder):
    alias = folder.parent / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    assert handout.check(alias)["code"] == "location"


def test_missing_folder_does_not_leak_path_or_create_it(tmp_path, capsys):
    missing = tmp_path.resolve() / "student-20261111"
    assert handout.main([str(missing)]) == 1
    text = capsys.readouterr().out
    assert "배포 보류" in text and "20261111" not in text and not missing.exists()


def test_browser_check_refuses_unapproved_data_before_loading_playwright(tmp_path):
    folder = tmp_path.resolve() / "private-20261111"
    folder.mkdir()
    (folder / "Instructor.zip").write_bytes(b"private")
    tool = ROOT / "scripts/check_python_student_windows_chrome_4920.py"
    result = subprocess.run([sys.executable, "-ISB", "-X", "utf8", str(tool), str(folder)],
                            capture_output=True, encoding="utf-8", timeout=10)
    assert result.returncode == 1 and not result.stderr and "20261111" not in result.stdout
    report = json.loads(result.stdout)
    assert not report["passed"] and report["verified"] == []
    assert report["stage"] == "학생용 ZIP 대조" and report["error"] == "ValueError"
