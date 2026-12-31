"""The offline classroom ZIP has a fixed executable shell and one fresh public lesson."""
from base64 import b64encode
import hashlib
import io
import os
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from autograde import python_faculty, python_lab_browser as lab, python_lab_export as source
from autograde.platform_service import PlatformAPIError, PlatformBinaryResponse
from autograde.platform_state import PlatformConflict, PlatformNotFound


def _pin(script):
    return b"sha256-" + b64encode(hashlib.sha256(script).digest())


def course_shell():
    """Use the real UI with small inert stand-ins for the public runtime and worker."""
    js = Path(__file__).resolve().parents[2] / "examples/python-workshop/browser/lab.js"
    script = js.read_text(encoding="utf-8").encode()
    original = json.dumps([{"title": f"original-{i}"} for i in range(9)]).encode()
    return (b'<!DOCTYPE html><meta content="script-src \'' + _pin(script) + b'\'">' +
            b'<textarea id="source" spellcheck="false"></textarea><button class="solid" id="run"></button>' +
            lab._PREFIX + b'[{"title":"standard"}]' + lab._SUFFIX +
            b'"worker code","notices":' + original + b',"version":"3.12.7"}</script><script>' + script + b'</script>')


@pytest.fixture()
def runtime(tmp_path, monkeypatch):
    page = course_shell()
    path = tmp_path / "python-lab" / lab.PAGE
    path.parent.mkdir()
    path.write_bytes(page)
    monkeypatch.setattr(lab, "PAGE_SHA256", hashlib.sha256(page).hexdigest())
    admin = SimpleNamespace(paths=SimpleNamespace(root=tmp_path))
    return admin, path, page


def test_installed_release_uses_its_own_pinned_zip_and_never_falls_back(runtime, monkeypatch):
    admin, path, page = runtime
    root = path.parents[1]
    data = root / "data"
    data.mkdir()
    path.parent.rename(data / "python-lab")
    admin.paths.root = data
    release = root / "source" / "release"
    release.mkdir(parents=True)
    (release / "server-requirements.txt").touch()
    package = release / lab.PACKAGE
    monkeypatch.setattr(lab, "sys", SimpleNamespace(prefix=str(root / ".venv")))
    assert lab.availability(admin, None, "course", "assignment") == "unavailable"
    with ZipFile(package, "w") as bundle:
        bundle.writestr(lab.PAGE, page)
    with pytest.raises(lab.LabUnavailable):
        lab._template(admin)
    monkeypatch.setattr(lab, "PACKAGE_SHA256", hashlib.sha256(package.read_bytes()).hexdigest())
    assert lab._template(admin) == page
    package.write_bytes(b"changed")
    with pytest.raises(lab.LabUnavailable):
        lab._template(admin)
    for extra in (True, False):
        with ZipFile(package, "w") as bundle:
            bundle.writestr(lab.PAGE, page if extra else page + b"changed")
            if extra:
                bundle.writestr("unexpected", b"")
        monkeypatch.setattr(lab, "PACKAGE_SHA256", hashlib.sha256(package.read_bytes()).hexdigest())
        with pytest.raises(lab.LabUnavailable):
            lab._template(admin)
    if os.name != "nt":
        package.rename(root / "original")
        package.symlink_to(root / "original")
        with pytest.raises(lab.LabUnavailable):
            lab._template(admin)
    # An independent server can continue using a manually staged, verified page.
    monkeypatch.setattr(lab, "sys", SimpleNamespace(prefix=str(root / "separate-venv")))
    assert lab._template(admin) == page


def test_lab_shell_must_be_intact_without_links(runtime):
    admin, path, page = runtime
    assert lab.read_template(path) == page
    path.write_bytes(page.replace(b"worker code", b"changed()"))
    assert lab.availability(admin, None, "course", "assignment") == "unavailable"
    path.unlink()
    assert lab.availability(admin, None, "course", "assignment") == "disabled"
    if os.name != "nt":
        original = path.with_suffix(".backup")
        original.write_bytes(page)
        path.symlink_to(original)
        with pytest.raises(lab.LabUnavailable):
            lab.read_template(path)


@pytest.mark.parametrize("invalid", [
    lab._PREFIX, lab._SUFFIX, lab._PREFIX + lab._PREFIX + lab._SUFFIX, lab._SUFFIX + lab._PREFIX,
])
def test_even_reviewed_files_must_have_one_unambiguous_slot(monkeypatch, invalid):
    monkeypatch.setattr(lab, "PAGE_SHA256", hashlib.sha256(invalid).hexdigest())
    with pytest.raises(lab.LabUnavailable):
        lab.validate_template(invalid)


def _check_runtime(original, published):
    extra = json.loads((python_faculty._assets() / "studio_notices.json").read_bytes())
    assert len(extra) == 5
    digest = hashlib.sha256(json.dumps(extra, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    assert digest.hexdigest() == "a7e73665a21e38f1c527a5dd9c8b87b6834df78fd6711c2af09922df6c289c85"
    before, marker, after = original.partition(b'],"version":')
    assert marker and published.startswith(before) and published.endswith(marker + after)
    payload = json.loads(b'{"notices":' + published.split(b',"notices":', 1)[1].split(b"</script>", 1)[0])
    assert len(payload["notices"]) == 14 and payload["notices"][9:] == extra


def test_attachment_never_executes_lesson_text_or_carries_another_lesson(runtime, monkeypatch):
    admin, path, page = runtime
    marker = '</script><script>window.leak=true</script><img src="file:///test">'
    lesson = dict(id="assigned", title='..//"\r\n문제명', task=marker, starter="print('🐍')\n",
                  cases=[dict(name=marker, input='a,b \n\n', output='\\u003c')], topic="수업 과제")
    monkeypatch.setattr(source, "public_lesson", lambda *_: lesson)
    checks = []
    assert lab.availability(admin, None, "a", "b") == "available"
    response = lab.attachment(admin, None, "a", "b", lambda: checks.append(True))
    assert checks == [True] and isinstance(response, PlatformBinaryResponse)
    assert response.headers["Content-Type"] == "application/zip"
    disposition = response.headers["Content-Disposition"]
    assert disposition.isascii() and disposition.startswith("attachment;")
    assert not any(control in disposition for control in ("\r", "\n", "/", "\\", "%0A", "%0D"))
    with ZipFile(io.BytesIO(response.body)) as archive:
        assert archive.namelist() == [lab.PAGE]
        content = archive.read(lab.PAGE)
    assert b"<img" not in content and b"standard" not in content
    _check_runtime(page[page.index(lab._SUFFIX):page.index(b"<script>")],
                   content[content.index(lab._SUFFIX):content.index(b"<script>")])
    assert content.count(b"</script>") == 2
    data = content.split(lab._PREFIX, 1)[1].split(lab._SUFFIX, 1)[0]
    assert json.loads(data) == [lesson]
    assert list(path.parent.iterdir()) == [path]


def test_download_directions_distinguish_local_practice_web_permission_and_ide(runtime):
    _, _, page = runtime
    # Assignment text is not trusted script input, even if it matches a UI marker.
    lesson = {"task": lab._COURSE_GUIDANCE[0][0] + "</script>"}
    def parts(course):
        with ZipFile(io.BytesIO(lab._render_zip(page, lesson, course=course))) as archive:
            body = archive.read(lab.PAGE)
        head, _, rest = body.partition(lab._PREFIX)
        data, _, tail = rest.partition(lab._SUFFIX)
        runtime, _, script = tail.partition(b"<script>")
        script = script.removesuffix(b"</script>")
        assert _pin(script) in head and json.loads(data) == [lesson]
        return runtime, script.decode()

    original, old = parts(False)
    current, new = parts(True)
    _check_runtime(original, current)
    assert "공식 제출과 성적 확인은 수업 IDE" in old
    assert "수업 IDE에서 공식 제출" not in new and "공식 제출과 성적 확인은 수업 IDE" not in new
    assert 'window.addEventListener("beforeunload"' not in old
    assert 'window.addEventListener("pagehide",reset)' in new
    assert 'localStorage' not in new and 'sessionStorage' not in new
    for _, guard in lab._DRAFT_SAFEGUARDS:
        assert new.count(guard) == 1
    for text in ("아직 제출되지 않았습니다", "웹에서 공식 제출", "웹에서 다시 제출", "이 코드로 공식 제출",
                 "IDE로 제출하는 수업", "접수번호", "내 점수"):
        assert text in new


@pytest.mark.parametrize("changed", [None, b"[]", b'[{"title":"</script>"}]', b"!" * 65537])
def test_missing_or_changed_notices_disable_download_even_for_cached_classroom(runtime, monkeypatch, changed):
    admin, path, _ = runtime
    original = (python_faculty._assets() / "studio_notices.json").read_bytes()
    asset = path.parent / "studio_notices.json"
    asset.write_bytes(original)
    monkeypatch.setattr(python_faculty, "_assets", lambda: path.parent)
    monkeypatch.setattr(lab, "_CLASS_ZIPS", {})
    monkeypatch.setattr(source, "public_lesson", lambda *_: {"title": "lesson", "starter": ""})

    def get(classroom):
        return lab.attachment(admin, None, "a", "b", lambda: None, classroom=classroom).body

    cached = get(True)
    assert get(False) == cached
    if changed is None:
        asset.unlink()
    else:
        asset.write_bytes(changed)
    assert lab.availability(admin, None, "a", "b") == "unavailable"
    for classroom in (True, False):
        with pytest.raises(lab.LabUnavailable):
            get(classroom)
    asset.write_bytes(original)
    assert lab.availability(admin, None, "a", "b") == "available" and get(True) == cached


@pytest.mark.parametrize("replacement", [b',"other":', b',"notices":[{},', b',"notices":[],"other":'])
def test_course_zip_rejects_missing_or_already_supplemented_notices(runtime, replacement):
    page = runtime[2].replace(b',"notices":', replacement)
    with pytest.raises(lab.LabUnavailable):
        lab._render_zip(page, {}, course=True)


def test_course_zip_keeps_input_and_run_disabled_until_initial_reset(runtime):
    _, _, page = runtime
    # Teacher text can contain either literal marker without affecting the shell.
    lesson = {"task": '<textarea id="source" ' + '<button class="solid" id="run">\nreset();\n})();'}
    with ZipFile(io.BytesIO(lab._render_zip(page, lesson, course=True))) as archive:
        html = archive.read(lab.PAGE)
    head, data = html.split(lab._PREFIX)
    assert b'<textarea id="source" disabled placeholder="' in head
    assert b'<button class="solid" id="run" disabled>' in head
    assert json.loads(data.split(lab._SUFFIX)[0]) == [lesson]
    script = data.split(b"<script>")[1].removesuffix(b"</script>")
    assert head.count(_pin(script)) == 1
    assert script.rstrip().endswith(b'\nreset();\nsource.removeAttribute("placeholder");\n'
                                    b'source.disabled = false;\n$("run").disabled = false;\n})();')
    assert script.count(b"source.disabled = false;") == 1
    assert script.count(b'$("run").disabled = false;') == 1


@pytest.mark.parametrize("control", [b'<textarea id="source" ', b'<button class="solid" id="run">'])
def test_course_zip_requires_exactly_one_initial_editor_and_run_button(runtime, control):
    _, _, page = runtime
    for bad in (b"", control * 2):
        with pytest.raises(lab.LabUnavailable):
            lab._render_zip(page.replace(control, bad), {}, course=True)


@pytest.mark.parametrize("old", [lab._INDEPENDENT_EXAMPLES[0], *(k for k, _ in lab._DRAFT_SAFEGUARDS),
                                 "\nreset();\n})();"])
def test_course_guide_rejects_changed_script_or_missing_or_duplicate_marker(runtime, old):
    _, _, page = runtime
    with pytest.raises(lab.LabUnavailable):
        lab._render_zip(page.replace(b"sha256-", b"broken-"), {}, course=True)
    marker = old.encode()
    head = page.partition(lab._PREFIX)[0]
    original = page.partition(b"<script>")[2].removesuffix(b"</script>")
    for bad in (b"", marker * 2):
        script = original.replace(marker, bad)
        with pytest.raises(lab.LabUnavailable):
            lab._course_guide(head.replace(_pin(original), _pin(script)), script)


@pytest.mark.parametrize("action", ["hide", "amend", "logout"])
def test_no_stale_download_when_release_or_session_changes_mid_zip(runtime, monkeypatch, action):
    admin, _, _ = runtime
    calls = []

    def lesson(*args):
        calls.append(True)
        if len(calls) == 2 and action == "hide":
            raise PlatformNotFound()
        return {"title": "과제", "task": str(len(calls)) if action == "amend" else "설명"}

    def reauthorize():
        if action == "logout":
            raise PlatformAPIError(401, "expired", "만료")

    monkeypatch.setattr(source, "public_lesson", lesson)
    error = {"hide": PlatformNotFound, "amend": PlatformConflict, "logout": PlatformAPIError}[action]
    with pytest.raises(error):
        lab.attachment(admin, None, "course", "assignment", reauthorize)
    assert len(calls) == 2
    # Exceptions cannot permanently occupy an export slot.
    assert lab._SLOTS.acquire(blocking=False)
    assert lab._SLOTS.acquire(blocking=False)
    try:
        with pytest.raises(PlatformAPIError) as exc:
            lab.attachment(admin, None, "course", "assignment", reauthorize)
        assert exc.value.status == 503 and len(calls) == 2
    finally:
        lab._SLOTS.release()
        lab._SLOTS.release()
