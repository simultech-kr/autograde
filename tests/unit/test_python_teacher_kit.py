"""Rebuild the teacher ZIP from a synthetic server wheel, without a live deployment."""
import hashlib
import io
import json
import os
from pathlib import Path
import posixpath
import re
import runpy
import stat
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

from autograde.python_workshop import build_workshop


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples/python-workshop"
LESSON = "autograde/workshops/python_bicycle"
FACULTY = tuple(f"autograde/workshops/faculty/{file}" for file in (
    "editor.html", "author_archive.js", "author_assessment.js", "author_read.js", "author_draft.js",
    "faculty_student_export.js", "faculty_studio.js", "faculty_studio.html", "faculty_studio.css",
    "studio_notices.json", "studio_runner.js", "case_runner.js", "score_notice.js",
    "bulk_cases.html", "bulk_cases.css", "bulk_cases.js",
))
CHECKER = tuple(f"autograde/workshops/semester/{file}" for file in (
    "check.html", "check.css", "check.js", "worker.js", "reconcile.js", "zip.js",
))


def wheel_fixture(tmp_path, *, changes=None):
    wheel = tmp_path / "school_autograde-9.8.7-py3-none-any.whl"
    metadata = "school_autograde-9.8.7.dist-info"
    members = {f"{metadata}/METADATA": b"Name: school-autograde\nVersion: 9.8.7\n",
               f"{metadata}/WHEEL": b"Wheel-Version: 1.0\n", f"{metadata}/RECORD": b""}
    for module in (ROOT / "src/autograde").glob("*.py"):
        members[f"autograde/{module.name}"] = module.read_bytes()
    members["autograde/web_tokens.css"] = (ROOT / "src/autograde/web_tokens.css").read_bytes()
    members["autograde/instructor_seat.js"] = (ROOT / "src/autograde/instructor_seat.js").read_bytes()
    members["autograde/maintenance_notice.js"] = (ROOT / "src/autograde/maintenance_notice.js").read_bytes()
    for asset in ("autograde/workshops/python_lessons.json", "autograde/workshops/python_semester.json",
                  "autograde/workshops/python_cafe.json", "autograde/workshops/python_score_catalog.json",
                  *FACULTY, *CHECKER):
        members[asset] = (ROOT / "src" / asset).read_bytes()
    for filename in ("starter/README.md", "starter/main.py", "instructor/partial.py",
                     "instructor/solution.py", "instructor/negative.py", "instructor/tests.json"):
        path = f"{LESSON}/{filename}"
        members[path] = (ROOT / "src" / path).read_bytes()
    members.update(changes or {})
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, content in members.items():
            if content is not None:
                archive.writestr(name, content)
    return wheel


def build(wheel, output):
    return subprocess.run([sys.executable, "-I", "-B", str(EXAMPLE / "build_kit.py"),
                           "--wheel", str(wheel), "--output", str(output)],
                          cwd=wheel.parent, capture_output=True, text=True, timeout=15)


def test_kit_is_reproducible_private_and_matches_the_web_workshop(tmp_path):
    wheel = wheel_fixture(tmp_path)
    (tmp_path / ".env").write_text("NEVER_DISTRIBUTE")
    (tmp_path / "image.txt").write_text("NEVER_DISTRIBUTE")
    first, second = tmp_path / "kit.zip", tmp_path / "교수자 시연" / "second.zip"
    for target in (first, second):
        result = build(wheel, target)
        assert result.returncode == 0, result.stderr
        assert hashlib.sha256(target.read_bytes()).hexdigest() in result.stdout
        if os.name == "posix":
            assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert first.read_bytes() == second.read_bytes()
    workshop = build_workshop()
    with zipfile.ZipFile(first) as kit:
        assert sorted(kit.namelist()) == sorted([
            "START-HERE.txt", "class-preview.html", "student/starter.zip",
            "instructor/grading-private.zip", "instructor/assignment.json",
            "instructor/partial.py", "instructor/solution.py",
            "server/scripts/demo-python.command", "server/scripts/demo_python_class.py",
            "server/scripts/author-python.command", "server/docs/testing/python-instructor-evaluation.md",
            "server/scripts/teach-python.command", "server/scripts/python_demo_console.py",
            "server/scripts/python_demo_console.html",
            "server/scripts/ide/demo-macos-seat.mjs", "server/KIT-SHA256.json",
            "server/docs/testing/python-feedback.md",
            "server/scripts/prepare-python-demo.command",
            "server/docs/operations/python-class-demo.md", "server/runtime/fixed-stdio/Dockerfile",
            "server/" + wheel.name,
        ])
        assert kit.read("server/" + wheel.name) == wheel.read_bytes()
        guide = kit.read("server/docs/operations/python-class-demo.md").decode()
        assert "캠퍼스 자전거 대여료 계산하기" in guide
        evaluation = kit.read("server/docs/testing/python-instructor-evaluation.md").decode()
        assert "자전거 요금 재제출 분석" in evaluation and "../../../student/starter.zip" in evaluation
        assert "python-term-delivery.md" not in evaluation and "일괄 검증" not in evaluation
        assert "02-signal.command" not in guide and "python-release-rehearsal.md" not in guide
        inputs = [name for name in kit.namelist()
                  if name.startswith(("server/scripts/", "server/runtime/")) or name.endswith(".whl")]
        assert json.loads(kit.read("server/KIT-SHA256.json")) == {
            name.removeprefix("server/"): hashlib.sha256(kit.read(name)).hexdigest() for name in inputs}
        assert stat.S_IMODE(kit.getinfo("server/scripts/teach-python.command").external_attr >> 16) == 0o700
        assert stat.S_IMODE(kit.getinfo("server/scripts/demo-python.command").external_attr >> 16) == 0o700
        assert stat.S_IMODE(kit.getinfo("server/scripts/prepare-python-demo.command").external_attr >> 16) == 0o700
        assert stat.S_IMODE(kit.getinfo("server/scripts/author-python.command").external_attr >> 16) == 0o700
        for path in (name for name in kit.namelist() if name.endswith(".md")):
            guide = kit.read(path).decode()
            links = re.findall(r"\]\(([^)]+)\)", guide)
            assert links
            for link in links:
                relative, _, anchor = link.partition("#")
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), relative)) if relative else path
                assert target in kit.namelist()
                if anchor:
                    headings = re.findall(r"^#{1,6} +(.+)$", kit.read(target).decode(), re.MULTILINE)
                    assert anchor in {re.sub(r"[^\w -]", "", text.lower()).strip().replace(" ", "-")
                                      for text in headings}
        assert wheel.name in kit.read("START-HERE.txt").decode()
        preview = kit.read("class-preview.html")
        assert preview == (EXAMPLE / "class-preview.html").read_bytes()
        assert b"default-src 'none'" in preview and b"data:image/png;base64," in preview
        assert json.loads(kit.read("instructor/assignment.json")) == workshop["document"]
        assert kit.read("instructor/grading-private.zip") == workshop["grading"]
        assert kit.read("student/starter.zip") == workshop["starter"]
        with zipfile.ZipFile(io.BytesIO(kit.read("student/starter.zip"))) as student:
            assert sorted(student.namelist()) == ["README.md", "main.py"]
            for filename in student.namelist():
                assert student.read(filename) == (ROOT / "src" / LESSON / "starter" / filename).read_bytes()
        for name in ("partial.py", "solution.py"):
            assert kit.read("instructor/" + name) == (ROOT / "src" / LESSON / "instructor" / name).read_bytes()


@pytest.mark.parametrize("name,content", [
    ("autograde/instructor_case_insights.py", None),
    ("autograde/backup_integrity.py", b"# stale server"),
    ("autograde/web_tokens.css", None),
    ("autograde/web_tokens.css", b"/* stale CSS */"),
    ("autograde/instructor_seat.js", None),
    ("autograde/maintenance_notice.js", None),
    ("autograde/maintenance_notice.js", b"/* stale schedule */"),
    ("autograde/instructor_seat.js", b"/* stale guard */"),
    ("autograde/workshops/python_lessons.json", None),
    ("autograde/workshops/python_lessons.json", b"{}"),
    ("autograde/workshops/python_semester.json", None),
    ("autograde/workshops/python_semester.json", b"{}"),
    ("autograde/workshops/python_cafe.json", None),
    ("autograde/workshops/python_cafe.json", b"{}"),
    ("autograde/workshops/python_score_catalog.json", None),
    ("autograde/workshops/python_score_catalog.json", b"{}"),
    ("autograde/python_faculty.py", None),
    *((name, content) for name in FACULTY for content in (None, b"stale editor")),
    *((name, content) for name in CHECKER for content in (None, b"stale checker")),
    ("autograde/workshops/semester/unreviewed.js", b"NEVER_DISTRIBUTE"),
    ("autograde/workshops/faculty/unreviewed.js", b"NEVER_DISTRIBUTE"),
    (f"{LESSON}/instructor/tests.json", None),
    (f"{LESSON}/starter/main.py", b"print('stale')"),
    (f"{LESSON}/instructor/partial.py", b"print('stale')"),
    ("autograde/.env", b"NEVER_DISTRIBUTE"),
    ("../secret.key", b"NEVER_DISTRIBUTE"),
])
def test_incomplete_mixed_or_unexpected_wheel_fails_before_writing(tmp_path, name, content):
    wheel = wheel_fixture(tmp_path, changes={name: content})
    target = tmp_path / "kit.zip"
    result = build(wheel, target)
    assert result.returncode != 0 and "NEVER_DISTRIBUTE" not in result.stderr
    assert not target.exists()


@pytest.mark.skipif(os.name != "posix", reason="The double-click launcher runs on macOS.")
def test_extracted_kit_and_installer_agree_before_git_or_docker(tmp_path):
    target = tmp_path / "demo.zip"
    assert build(wheel_fixture(tmp_path), target).returncode == 0
    folder = tmp_path / "교수자 키트"
    with zipfile.ZipFile(target) as archive:
        archive.extractall(folder)
        for entry in archive.infolist():
            (folder / entry.filename).chmod(stat.S_IMODE(entry.external_attr >> 16))
    # Stop at the first external prerequisite. No Docker access or network.
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "python3.12").write_text(
        '#!/bin/sh\nif [ "$3" = "-c" ]; then exit 0; fi\nexec "$PYEXEC" "$@"\n')
    (tools / "git").write_text('#!/bin/sh\n: > "$PROBE"\nexit 1\n')
    for command in tools.iterdir():
        command.chmod(0o700)
    probe = tmp_path / "git-probe"
    env = {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(tmp_path),
           "PYEXEC": sys.executable, "PROBE": str(probe)}
    setup = folder / "server/scripts/prepare-python-demo.command"
    result = subprocess.run([setup], cwd=tmp_path, env=env, input="", capture_output=True, text=True, timeout=5)
    assert result.returncode and probe.exists() and "Git" in result.stderr, result.stderr
    assert not (folder / "server/.venv").exists()
    probe.unlink()
    (folder / "server/scripts/python_demo_console.html").write_text("another kit")
    result = subprocess.run([setup], cwd=tmp_path, env=env, input="", capture_output=True, text=True, timeout=5)
    assert result.returncode and not probe.exists() and "SHA-256" in result.stderr, result.stderr


@pytest.mark.skipif(os.name != "posix", reason="The double-click launcher runs on macOS.")
def test_authoring_launcher_opens_empty_class_from_any_finder_directory(tmp_path):
    target = tmp_path / "kit.zip"
    assert build(wheel_fixture(tmp_path), target).returncode == 0
    scripts = tmp_path / "교수자 시연" / "server" / "scripts"
    scripts.mkdir(parents=True)
    launcher = scripts / "author-python.command"
    with zipfile.ZipFile(target) as kit:
        launcher.write_bytes(kit.read("server/scripts/author-python.command"))
    launcher.chmod(0o700)
    demo = scripts / "demo-python.command"
    demo.write_text('#!/bin/sh\n[ "$#" -eq 1 ] && [ "$1" = --empty ] || exit 1\npwd\n', encoding="utf-8")
    demo.chmod(0o700)
    run = subprocess.run([launcher], cwd=tmp_path, text=True, capture_output=True, timeout=5, check=True)
    assert Path(run.stdout.strip()).samefile(scripts)


@pytest.mark.skipif(os.name != "posix", reason="The double-click launchers run on macOS.")
def test_offline_kit_root_launchers_prepare_once_and_handoff_only_the_chosen_app(tmp_path, monkeypatch):
    # Exercise the real ZIP assembly and entry scripts without a GUI, Docker, pip or network.
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setitem(sys.modules, "offline_kit", SimpleNamespace(
        payload=lambda _: ({"offline/python-arm64.tar": b"fixture"}, b'{"image":"offline/python-arm64.tar"}')))
    builder = runpy.run_path(str(EXAMPLE / "build_kit.py"))
    archive = tmp_path / "offline.zip"
    builder["assemble"](wheel_fixture(tmp_path), archive, offline_macos_arm64=tmp_path)
    folder = tmp_path / "Python 수업 (교수자)"
    with zipfile.ZipFile(archive) as kit:
        kit.extractall(folder)
        for entry in kit.infolist():
            (folder / entry.filename).chmod(stat.S_IMODE(entry.external_attr >> 16))
        for name in ("Start.command", "Start-IDE.command"):
            assert kit.read(name) == (EXAMPLE / name).read_bytes()
            assert stat.S_IMODE(kit.getinfo(name).external_attr >> 16) == 0o700
            assert name.encode() in kit.read("START-HERE.txt")
            assert b"../../../" + name.encode() in kit.read("server/docs/operations/python-class-demo.md")
    scripts = folder / "server/scripts"
    prepare = scripts / "prepare-python-demo.command"
    prepare.write_text('#!/bin/bash\nprintf "prepare %s\\n" "$*" >> "$TRACE"\nexit "$PREPARE_STATUS"\n')
    teacher = scripts / "teach-python.command"
    assert teacher.read_bytes() == (ROOT / "scripts/teach-python.command").read_bytes()
    # Substitute only the system dialog binary in this disposable test copy.
    command = teacher.read_text()
    assert command.count("/usr/bin/osascript") == 1
    teacher.write_text(command.replace("/usr/bin/osascript", "./test-dialog"))
    for name, body in {
        "uname": "echo Darwin",
        "test-dialog": 'echo dialog >> "$TRACE"\nprintf "%s\\n" "$CHOICE"\nexit "$DIALOG_STATUS"',
        "demo-python.command": 'printf "%s\\n" "$@" >> "$TRACE"',
    }.items():
        (scripts / name).write_text("#!/bin/bash\n" + body + "\n")
        (scripts / name).chmod(0o700)
    app = tmp_path / "전용 좌석 $1/Autograde IDE.app"
    manifest = app / "Contents/Resources/autograde/bundle.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}")
    trace = tmp_path / "trace"

    def launch(name, *args, choice="", prepare_status=0, dialog_status=0):
        trace.write_text("")
        result = subprocess.run(
            [folder / name, *args], cwd=tmp_path, text=True, capture_output=True, timeout=5,
            env={"PATH": f"{scripts}:/usr/bin:/bin", "TRACE": str(trace), "CHOICE": choice,
                 "PREPARE_STATUS": str(prepare_status), "DIALOG_STATUS": str(dialog_status)})
        return result, trace.read_text().splitlines()

    prepared = ["prepare --prepare-only"]
    result, trace_lines = launch("Start-IDE.command", choice=str(app) + "/")
    assert result.returncode == 0 and trace_lines == prepared + ["dialog", "--teach", "--mac-ide-app", str(app)]
    result, trace_lines = launch("Start.command")
    assert result.returncode == 0 and trace_lines == prepared + ["--teach", "--runtime", "docker"]
    for options in ({}, {"choice": str(app), "dialog_status": 1}, {"choice": "/Applications/Other.app"}):
        result, trace_lines = launch("Start-IDE.command", **options)
        assert result.returncode == 0 and trace_lines == prepared + ["dialog", "--teach"]
    for name in ("Start.command", "Start-IDE.command"):
        result, trace_lines = launch(name, prepare_status=1)
        assert result.returncode and trace_lines == prepared
        result, trace_lines = launch(name, "--mac-ide-app", str(app))
        assert result.returncode and not trace_lines
    prepare.unlink()
    result, trace_lines = launch("Start-IDE.command")
    assert result.returncode and not trace_lines and "ZIP" in result.stderr


def test_kit_never_overwrites_existing_files(tmp_path):
    wheel = wheel_fixture(tmp_path)
    target = tmp_path / "kit.zip"
    target.write_bytes(b"existing archive")
    result = build(wheel, target)
    assert result.returncode != 0
    assert target.read_bytes() == b"existing archive"
