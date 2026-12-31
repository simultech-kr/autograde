"""The learner-only revision must keep the pinned runtime, public data and CSP."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_python_learner_save_4919 as student
finally:
    sys.path.pop(0)

render = runpy.run_path(str(ROOT / "examples/python-workshop/browser/build_lab.py"))["render"]
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX release packager")
PRIVATE_MARKER = b"TEACHER_HINT_PRIVATE_NOT_FOR_DISTRIBUTION"


def bundle(page, extra=False):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as zipfile:
        zipfile.writestr(student.PAGE, page)
        if extra:
            zipfile.writestr("teacher.json", PRIVATE_MARKER)
    return buffer.getvalue()


@pytest.fixture()
def source(tmp_path, monkeypatch):
    page = render(dict(scripts="synthetic", assets={}, notices=[{"text":"public"}], version="3.12.7",
                       pyodide="stand-in"), [{"id":"assigned","title":"수업 과제"}])
    folder = tmp_path.resolve()
    (folder / "teacher.json").write_bytes(PRIVATE_MARKER)
    path = folder / "learner.zip"
    path.write_bytes(bundle(page))
    monkeypatch.setattr(student, "SOURCE_PIN", sha256(path.read_bytes()).hexdigest())
    return path, page


def test_rebuild_keeps_the_public_payload_and_limits_csp_change_to_the_new_hash(source):
    path, original = source
    before = path.read_bytes()
    data = student.build(path)
    assert data == student.build(path) and path.read_bytes() == before
    with ZipFile(BytesIO(data)) as archive:
        assert archive.namelist() == [student.PAGE]
        assert not archive.comment and not archive.testzip()
        new = archive.read(student.PAGE)
    assert new != original and PRIVATE_MARKER not in new

    def head(page):
        pre, _, script = page.partition(b"<script>")
        pin = b"sha256-" + b64encode(sha256(script.partition(b"</script>")[0]).digest())
        assert pre.count(pin) == 1
        return pre.replace(pin, b"PIN")

    assert head(new) == head(original)
    assert new.count(b'addEventListener("beforeunload"') == 1
    assert new.count(b'addEventListener("pagehide",reset)') == 1
    assert b'$("export").onclick = ' in new and b"Control+S Meta+S" in new
    assert b"localStorage" not in new and b"sessionStorage" not in new


def test_unknown_input_cannot_be_opened_as_a_zip(source):
    path, _ = source
    path.write_bytes(b"not a ZIP")
    with pytest.raises(ValueError, match="원본"):
        student.build(path)


def test_extra_archive_members_are_never_propagated(source, monkeypatch):
    path, original = source
    path.write_bytes(bundle(original, extra=True))
    monkeypatch.setattr(student, "SOURCE_PIN", sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="HTML"):
        student.build(path)


def test_reject_links(source):
    path, _ = source
    alias = path.with_name("link.zip")
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        student.build(alias)
    alias.unlink()
    alias.hardlink_to(path)
    with pytest.raises(ValueError):
        student.build(path)


@pytest.mark.parametrize("script", [b"", b"\r", b"</script>", b"</ScRipt >"])
def test_disallow_html_or_empty_editor_script(source, monkeypatch, script):
    path, _ = source
    monkeypatch.setattr(student, "_LEARNER_SAVE", script.decode())
    with pytest.raises(ValueError, match="저장 코드"):
        student.build(path)


def test_cli_only_creates_new_files_and_detects_drift(source, monkeypatch):
    path, _ = source
    out = path.with_name("revision.zip")

    def call(mode):
        monkeypatch.setattr(sys, "argv", ["build", "--source", str(path), mode, str(out)])
        student.main()

    call("--output")
    call("--check")
    out.write_bytes(b"cannot replace")
    for mode in ("--check", "--output"):
        with pytest.raises(SystemExit) as error:
            call(mode)
        assert error.value.code == 2 and out.read_bytes() == b"cannot replace"
