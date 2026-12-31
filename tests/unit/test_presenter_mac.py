"""An isolated rehearsal can fail without touching a lecturer's existing installation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile
from io import BytesIO

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import prepare_python_rehearsal as lesson
    from scripts.faculty_tryout import mac_start as runtime
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("mac", [False, True])
def test_intro_is_scoped_to_the_actual_available_launchers(mac):
    page = lesson.intro(mac).decode()
    assert (".command" in page) == mac
    assert ('href="#mac"' in page) == mac
    assert 'href="practice.html" target="_blank" rel="noopener"' in page
    assert 'href="practice.html#check" target="_blank" rel="noopener"' in page
    assert 'href="MAKE-LESSON.html" target="_blank" rel="noopener"' in page
    assert 'href="Browser-Notices.zip" download' in page
    assert "공개 예제 3개" in page and "비공개 2개" in page
    assert "학생용 연습 ZIP" in page and "교수자용 ZIP" in page
    assert 'href="walkthrough.html#p10"' in page and 'href="opening.html#hint"' in page
    assert "default-src 'none'" in page and "unsafe-inline" not in page
    css, = re.findall(r"<style>(.*?)</style>", page, re.S)
    assert lesson.csp(css) in page and "@@" not in page


@pytest.mark.parametrize("state", ["current", "missing", "modified"])
def test_history_mac_only_offers_the_reviewed_faculty_download(monkeypatch, tmp_path, state):
    from scripts import build_faculty_start as hub

    old, new = b"old", b"current"
    guide = ("이 Mac의 `Autograde-Python-Class-Mac` 폴더를 엽니다. "
             "예시 답안 3건을 채점하고 정리 완료 메시지까지 확인합니다. " + lesson.PORTABLE_NAME)
    pages = {"START.html": lesson.travel_link(b'<section aria-labelledby="tour-title">', old),
             lesson.PORTABLE_NAME: old}
    dest = tmp_path.resolve() / hub.FIRST_CLASS / hub.PORTABLE
    dest.parent.mkdir()
    digest = sha256(new).hexdigest()
    assert hub.MAC[hub.PORTABLE] == hub.LESSON[hub.PORTABLE]
    monkeypatch.setitem(hub.LESSON, hub.PORTABLE, digest)
    if state != "missing":
        dest.write_bytes(new if state == "current" else old)
    if state != "current":
        with pytest.raises(FileNotFoundError if state == "missing" else ValueError):
            lesson.history_materials(tmp_path.resolve(), pages, guide)
        assert hub.PORTABLE not in pages
        return
    updated = lesson.history_materials(tmp_path.resolve(), pages, guide)
    assert hub.PORTABLE in updated and lesson.PORTABLE_NAME not in updated
    assert "8개 경로" in updated and "Autograde-Python-Class-Mac" not in updated
    assert pages[hub.PORTABLE] == new and lesson.PORTABLE_NAME not in pages
    html = pages["START.html"].decode()
    assert f'href="{hub.PORTABLE}"' in html and digest in html
    assert lesson.PORTABLE_NAME not in html and sha256(old).hexdigest() not in html


def test_portable_excludes_runtime_and_files_added_to_local_lesson(monkeypatch, tmp_path):
    assert lesson.PUBLIC_FILES == {"START.html", "practice.html", "walkthrough.html", "opening.html",
                                   "MAKE-LESSON.html", "00-START-HERE.txt", "Browser-Notices.zip"}
    files = {name: name.encode() for name in lesson.PUBLIC_FILES}
    monkeypatch.setattr(lesson, "resources", lambda folder, mac, readiness_inputs: (files.copy(), {"personal": b"never copied"}))
    payload = lesson.portable(tmp_path)
    with ZipFile(BytesIO(payload)) as contents:
        assert set(contents.namelist()) == set(files) | {"SHA256SUMS"}
        assert contents.namelist()[-4:] == ["00-START-HERE.txt", "walkthrough.html", "opening.html", "SHA256SUMS"]
        for name, data in files.items():
            assert f"{sha256(data).hexdigest()}  {name}\n".encode() in contents.read("SHA256SUMS")
    with ZipFile(BytesIO(lesson.portable(tmp_path, readiness_inputs=tmp_path))) as current:
        assert current.namelist()[-4:] == ["opening.html", "walkthrough.html", "00-START-HERE.txt", "SHA256SUMS"]
    files[".live/runtime.json"] = b"unexpected"
    with pytest.raises(ValueError):
        lesson.portable(tmp_path)


@pytest.mark.parametrize("name", ["portable-readme.txt", "portable-readme-4922.txt"])
def test_portable_first_steps_cover_extraction_both_roles_and_failure(name):
    guide = (lesson.TEMPLATES / name).read_text(encoding="utf-8")
    assert guide.index("압축 풀기") < guide.index("START.html") < guide.index("6 × 7 = 42")
    assert "사진으로 보기" in guide and "학생용 연습 ZIP" in guide
    assert "정답" in guide and "공용 PC" in guide and "Browser-Notices.zip" in guide
    assert ".command" not in guide and "/Users/" not in guide


def test_mac_download_is_named_bound_and_identified_as_instructor_only():
    payload = b"example archive"
    page = lesson.travel_link(lesson.intro(True), payload).decode()
    assert f'href="{lesson.PORTABLE_NAME}" download' in page
    assert sha256(payload).hexdigest() in page
    assert page.index('id="transfer"') < page.index('교수자용 정답과 비공개') < page.index('id="save-tour"')
    assert "학생용 연습 ZIP" in page and "직접 만든 과제와 제출 기록" in page
    assert "@@" not in page and "unsafe-inline" not in page


@pytest.mark.skipif(os.name != "posix", reason="POSIX files required")
def test_course_setup_shows_17_scene_paths_and_rejects_changed_guide(tmp_path, monkeypatch):
    guide = tmp_path / "교수자 수업 개설.html"
    guide.write_text("<meta content=\"style-src 'unsafe-inline'\"><style>body{color:black}</style><header>", encoding="utf-8")
    monkeypatch.setattr(lesson, "COURSE_SETUP_SHA", sha256(guide.read_bytes()).hexdigest())
    tour = tmp_path / "교수자 시연 17장면.html"
    tour.write_text(guide.read_text(encoding="utf-8") +
                    '<p><b>직접 실습하기</b>시작.command</p><p><b>마치기</b>끝</p>'
                    '새 모의 수업에서 시작합니다.<section id="p17">', encoding="utf-8")
    monkeypatch.setattr(lesson, "COURSE_TOUR_SHA", sha256(tour.read_bytes()).hexdigest())
    pages = {"START.html": lesson.intro(True)}
    lesson.course_setup(pages, tmp_path)
    start = pages["START.html"].decode()
    for anchor in ("grant", "connections", "hint"):
        assert start.count(f'href="opening.html#{anchor}"') == 1
    for anchor in ("p10", "p11", "p12"):
        assert start.count(f'href="walkthrough.html#{anchor}"') == 1
    assert "1~11단계" in pages["walkthrough.html"].decode()
    assert "10–14단계" not in start
    assert b"unsafe-inline" not in pages["opening.html"]
    assert b'href="START.html"' in pages["opening.html"]
    offline = {"START.html": lesson.intro(False)}
    lesson.course_setup(offline, tmp_path, mac=False)
    assert set(offline) == {"START.html", "opening.html", "walkthrough.html"}
    assert b".command" not in b"".join(offline.values())
    assert b'practice.html' in offline["walkthrough.html"]
    assert "교수자 전용 · 오프라인 시연" in offline["START.html"].decode()
    assert b'href="walkthrough.html#p12"' in offline["START.html"]
    guide.write_bytes(b"modified")
    with pytest.raises(ValueError):
        lesson.course_setup(pages, tmp_path)


def test_live_followup_requires_the_matching_server_without_relabeling_the_portable_tour(monkeypatch, tmp_path):
    assert lesson.PORTABLE_NAME == "Autograde-Python-Portable-R10.49.22-r2.zip"
    assert lesson.REHEARSAL_SERVER == "0fc119a317a614302475be40837916f8657c9c83974b3af153865a33f33b35b7"
    old, new = b"reviewed server", b"reviewed focus server"
    monkeypatch.setattr(lesson, "REHEARSAL_SERVER", sha256(old).hexdigest())
    monkeypatch.setattr(lesson, "SCOPED_SERVER", sha256(new).hexdigest())
    server = tmp_path / "standard.tar.gz"
    server.write_bytes(old)
    assert lesson.live_server(tmp_path, readiness_inputs=tmp_path) == ("R10.49.22-r2", old)
    with pytest.raises(ValueError, match="standard.tar.gz"):
        lesson.live_server(tmp_path, readiness_inputs=tmp_path, scoped_followup=True)
    server.write_bytes(new)
    with pytest.raises(ValueError, match="standard.tar.gz"):
        lesson.live_server(tmp_path, readiness_inputs=tmp_path)
    assert lesson.live_server(tmp_path, readiness_inputs=tmp_path, scoped_followup=True) == ("R10.49.23-focus", new)
    with pytest.raises(ValueError, match="--readiness-inputs"):
        lesson.live_server(tmp_path, scoped_followup=True)


@pytest.mark.parametrize("options", [[], ["--portable", "--readiness-inputs", "inputs"]])
def test_focus_is_mac_only_and_cannot_fall_back_to_the_old_kit(monkeypatch, tmp_path, options, capsys):
    target = tmp_path / lesson.PORTABLE_NAME
    monkeypatch.setattr(sys, "argv", ["rehearsal", "--materials", str(tmp_path), "--output", str(target),
                                      "--scoped-followup", *options])
    with pytest.raises(SystemExit) as error:
        lesson.main()
    assert error.value.code == 2
    assert "--scoped-followup" in capsys.readouterr().err
    assert not target.exists()


@pytest.mark.parametrize("release", ["R10.49.21", "R10.49.22", "R10.49.22-r2", "R10.49.23-focus", "R10.49.24"])
def test_integrity_binds_generated_web_code_and_all_runtime_inputs(tmp_path, release):
    home = tmp_path.resolve()
    web = home / runtime.SOURCE / "web"
    (web / ".next").mkdir(parents=True)
    (web / ".next/BUILD_ID").write_text("build")
    folder = web / "node_modules"
    folder.mkdir()
    js = folder / "entry.js"
    js.write_text("original")
    (folder / "shortcut").symlink_to(js.name)
    data = json.dumps(dict(release=release, files=runtime.contents(home))).encode()
    unknown = data.replace(release.encode(), b"R10.49.99")
    (home / "runtime.json").write_bytes(unknown)
    with pytest.raises(ValueError):
        runtime.integrity(home, sha256(unknown).hexdigest())
    (home / "runtime.json").write_bytes(data)
    pin = sha256(data).hexdigest()
    (home / ".DS_Store").write_bytes(b"added by Finder")
    assert runtime.integrity(home, pin)["release"] == release
    with pytest.raises(ValueError):
        runtime.integrity(home, "f" * 64)
    js.write_text("modified")
    with pytest.raises(ValueError):
        runtime.integrity(home, pin)
    js.write_text("original")
    extra = web / "new-module.js"
    extra.touch()
    with pytest.raises(ValueError):
        runtime.integrity(home, pin)
    extra.unlink()
    extra.symlink_to(Path(__file__).resolve())
    with pytest.raises(ValueError):
        runtime.contents(home)


@pytest.mark.skipif(os.name != "posix", reason="Unix lock")
def test_double_click_skips_integrity_scan_while_the_room_is_live(tmp_path):
    file = tmp_path / "entry.py"
    file.touch()
    with runtime.exclusive(file) as first, runtime.exclusive(file) as second:
        assert first and not second
    with runtime.exclusive(file) as next_session:
        assert next_session


@pytest.mark.parametrize(("case", "hint"), [
    ("remote", "원격"), ("absent", "설치"), ("host", "이 Mac"), ("starting", "기다린"),
    ("missing", "이미지"), ("wrong", "이미지"), ("ready", None),
])
def test_docker_diagnosis_is_local_and_read_only(monkeypatch, case, hint):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    if case == "remote":
        monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid")
    calls = []

    def probe(*args):
        calls.append(args)
        if args[1:3] == ("context", "show"):
            return None if case == "absent" else "desktop-linux"
        if args[1:3] == ("context", "inspect"):
            return "ssh://example.invalid" if case == "host" else "unix:///test"
        assert args[1:3] == ("--context", "desktop-linux")
        if args[3] == "version":
            return None if case == "starting" else "test"
        assert args[3:6] == ("image", "inspect", "pinned")
        return {"missing": None, "wrong": "linux/amd64"}.get(case, "linux/arm64")

    result = runtime.engine("pinned", probe)
    if hint:
        assert hint in result
        assert "DOCKER_CONTEXT" not in os.environ
    else:
        assert result is None and os.environ["DOCKER_CONTEXT"] == "desktop-linux"
    if case == "remote":
        assert not calls
    if case == "host":
        assert len(calls) == 2
    if case == "starting":
        assert len(calls) == 3


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac launch shell")
def test_modified_entry_is_not_executed_and_fallback_does_not_require_python(tmp_path):
    folder = tmp_path.resolve() / "수업 폴더"
    runtime_dir = folder / ".live"
    runtime_dir.mkdir(parents=True)
    boot = folder / lesson.BOOT
    script = lesson.launcher("0" * 64, "0" * 64, check=False)
    assert "/Documents/" not in script and ".cache/" not in script and " -ISB " in script
    boot.write_text(script)
    boot.chmod(0o700)
    (runtime_dir / "launch.py").write_text("open('called','w').close()")
    result = subprocess.run([boot], capture_output=True, cwd=folder, text=True, timeout=10)
    assert result.returncode and "START.html" in result.stderr and not (runtime_dir / "called").exists()


def test_mac_history_reuses_exact_same_standard_archive_as_institution(tmp_path, monkeypatch):
    from scripts import prepare_python_readiness_update as current

    assert lesson.HISTORY_RELEASE == 'R10.49.24'
    server = tmp_path / 'standard.tar.gz'
    reviewed = b'current standard release'
    monkeypatch.setitem(current.COHORT, 'standard', sha256(reviewed).hexdigest())
    server.write_bytes(b'previous release')
    with pytest.raises(ValueError, match='standard.tar.gz'):
        lesson.live_server(tmp_path, readiness_inputs=tmp_path, history=True)
    with pytest.raises(ValueError, match='--history'):
        lesson.live_server(tmp_path, history=True)
    with pytest.raises(ValueError, match='--history'):
        lesson.live_server(tmp_path, readiness_inputs=tmp_path, history=True, scoped_followup=True)
    server.write_bytes(reviewed)
    assert lesson.live_server(tmp_path, readiness_inputs=tmp_path, history=True) == ('R10.49.24', reviewed)

