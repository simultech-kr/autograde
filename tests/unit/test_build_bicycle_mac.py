"""Check the faculty demo package boundaries without invoking macOS tools."""
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import sys
from zipfile import ZipFile

import pytest

if sys.version_info < (3, 11):
    pytest.skip("The packaging tools use hashlib.file_digest", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_bicycle_mac as mac
finally:
    sys.path.pop(0)


@pytest.fixture
def app(tmp_path):
    path = tmp_path.resolve() / mac.NAME
    path.mkdir()
    return path


def test_new_app_version_and_refusal_to_relabel_previous_build(app, monkeypatch):
    (app / "Contents").mkdir()
    monkeypatch.setattr(mac.subprocess, "run", lambda *args, **kwargs: None)
    mac.seal(app, compile_launcher=False)
    plist = app / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    assert info["CFBundleShortVersionString"] == "1.12.0"
    assert info["CFBundleVersion"] == "13"
    assert mac.RELEASE == "R10.49.44"
    for old in ({"CFBundleShortVersionString": "1.5.0"}, {"CFBundleVersion": "6"},
                {"CFBundleShortVersionString": "1.6.0"}, {"CFBundleVersion": "7"},
                {"CFBundleShortVersionString": "1.7.0"}, {"CFBundleVersion": "8"},
                {"CFBundleShortVersionString": "1.8.0"}, {"CFBundleVersion": "9"},
                {"CFBundleShortVersionString": "1.9.0"}, {"CFBundleVersion": "10"},
                {"CFBundleShortVersionString": "1.10.0"}, {"CFBundleVersion": "11"},
                {"CFBundleShortVersionString": "1.11.0"}, {"CFBundleVersion": "12"}):
        plist.write_bytes(plistlib.dumps({**info, **old}))
        with pytest.raises(ValueError, match="버전과 빌드 번호"):
            mac.checked_copy(app, app.parent)


def test_demo_guide_reviews_publication_before_optional_excel_export():
    guide = (mac.TOOLS / "README.md").read_text(encoding="utf-8")
    assert mac.VERSION in guide.splitlines()[0]
    offset = 0
    for label in ("이전 최고 60점", "엑셀 없이", "분반 전체 정산", "공개 최고점", "과제별 점수와 합계", "성적표에 반영",
                  "현재 공개본이 유지", "실습 점수 반영 내역", "기존 시험·출석", "학생 B의 실습 합계는 빈칸",
                  "선택 항목으로 학생 화면 미리보기",
                  "현재 공개본과 비교", "선택 항목 학생 공개", "내 점수 → 시험·출석 성적",
                  "학생 B 창", "수강생 엑셀 저장 (.xlsx)", "두 번째 시연"):
        offset = guide.index(label, offset) + len(label)


@pytest.mark.parametrize("mode,steps", [
    ("--check", ["AUTHOR", "SAVE", "FIRST", "RETRY"]),
    ("--sections-check", ["CHECKCOPY", "CHECKPUBLISH", "CHECKRESTORE", "CHECKRETRY", "CHECKRESULTS"]),
    ("--workbook-check", ["PREVIEW", "CHECKDRAFT", "CHECKGRADE", "CHECKRESULTS"]),
])
def test_relocated_app_requires_each_lesson_milestone(app, mode, steps, monkeypatch):
    binary = app / "Contents/MacOS" / mac.EXECUTABLE
    expected = ["ENGINE", "FILES", "PORTAL", "BROWSER", *steps, "CLEAN", "PASSED"]
    reply = mac.subprocess.CompletedProcess([binary, mode], 0, "\n".join(expected) + "\n")

    def fake(command, **options):
        assert command == [binary, mode] and options["cwd"] == app.parent
        assert options["capture_output"] is True
        return reply

    monkeypatch.setattr(mac.subprocess, "run", fake)
    assert mac._trial(binary, mode, app.parent, {}) == expected
    for n in range(len(expected)):
        reply.stdout = "\n".join(expected[:n] + expected[n + 1:])
        with pytest.raises(ValueError, match="UNKNOWN"):
            mac._trial(binary, mode, app.parent, {})
    reply.stdout = "\n".join(expected)
    reply.returncode = 1
    with pytest.raises(ValueError, match="UNKNOWN"):
        mac._trial(binary, mode, app.parent, {})
    reply.stdout = "ENGINE\nFILES\nFAIL-PORTAL\nFAIL-PRIVATE\n"
    with pytest.raises(ValueError, match="FAIL-PORTAL") as error:
        mac._trial(binary, mode, app.parent, {})
    assert "PRIVATE" not in str(error.value)


@pytest.mark.skipif(os.name != "posix", reason="The Mac builder uses absolute POSIX paths")
def test_only_new_absolute_destinations_with_real_parents_are_allowed(app):
    parent = app.parent
    fresh = parent / "새 수업"
    mac.empty_target(fresh)
    assert not fresh.exists()
    saved = parent / "original.zip"
    saved.write_bytes(b"keep")
    alias = parent / "alias"
    alias.symlink_to(app, target_is_directory=True)
    dangling = parent / "dangling"
    dangling.symlink_to(fresh)
    for output in (app, saved, alias / "copy", dangling, Path("relative"),
                   parent / "bad:name", parent / "bad\nname"):
        with pytest.raises(ValueError, match="새 출력 폴더"):
            mac.empty_target(output)
    assert alias.is_symlink() and dangling.is_symlink()
    assert saved.read_bytes() == b"keep" and not list(app.iterdir())


@pytest.mark.parametrize("name", [
    ".env.local", "api.key", "cert.PEM", "roster.csv", "lesson.db", "scores.sqlite",
    "users.sqlite3", "session.log", "entry.pyc",
])
def test_inventory_rejects_private_files_even_in_nested_resources(app, name):
    nested = app / "Contents/Resources"
    nested.mkdir(parents=True)
    (nested / name).write_bytes(b"synthetic")
    with pytest.raises(ValueError, match="포함할 수 없는 파일"):
        mac.inventory(app)


@pytest.mark.skipif(os.name != "posix", reason="Apple Silicon staging uses POSIX file links")
@pytest.mark.parametrize("kind", ["hard", "symbolic", "directory", "dangling"])
def test_inventory_rejects_links(app, kind):
    outside = app.parent / "outside"
    outside.write_bytes(b"synthetic")
    link = app / "asset"
    if kind == "hard":
        link.hardlink_to(outside)
    elif kind == "directory":
        link.symlink_to(app.parent, target_is_directory=True)
    else:
        link.symlink_to(outside if kind == "symbolic" else outside.with_name("absent"))
    with pytest.raises(ValueError, match="파일 링크|포함할 수 없는 파일"):
        mac.inventory(app)
    assert outside.read_bytes() == b"synthetic"


def test_inventory_detects_embedded_build_path_split_across_read_boundary(app):
    location = str(app.parent).encode()
    prefix = b"x" * ((1 << 20) - len(location) // 2)
    (app / "binary").write_bytes(prefix + location + b"/file")
    with pytest.raises(ValueError, match="빌드 장비 경로"):
        mac.inventory(app)


@pytest.mark.skipif(os.name != "posix", reason="Executable permission is part of the Mac inventory")
def test_inventory_observes_mode_drift_and_content_changes(app):
    file = app / "launcher"
    file.write_bytes(b"original")
    file.chmod(0o700)
    digest = sha256(b"original").hexdigest()
    assert mac.inventory(app) == {"launcher": [digest, True]}
    file.chmod(0o600)
    assert mac.inventory(app) == {"launcher": [digest, False]}
    file.write_bytes(b"modified")
    assert mac.inventory(app)["launcher"][0] != digest


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    lab, student, grader = (tmp_path / name for name in ("lab.zip", "student.zip", "grader.pyz"))
    lab.write_bytes(b"synthetic lab")
    with ZipFile(student, "w") as bundle:
        bundle.writestr("Autograde-Python-Lab.html", b"public practice")
    grader.write_bytes(b"synthetic image")
    monkeypatch.setattr(mac.portal, "LAB", mac.checksum(lab))
    monkeypatch.setattr(mac.portal, "STUDENT", mac.checksum(student))
    monkeypatch.setattr(mac, "GRADER", mac.checksum(grader))
    return lab, student, grader


@pytest.mark.parametrize("changed", [0, 1, 2], ids=["lab", "student", "grader"])
def test_changed_pin_stops_assembly_before_using_the_input(app, inputs, changed):
    inputs[changed].write_bytes(b"unreviewed")
    with pytest.raises(ValueError, match="검증값"):
        mac.stage_class(app, *inputs)
    assert not (app / "Grader.pyz").exists()
    assert not (app / "Guide.html").exists()
    if changed < 2:
        assert not (app / "Practice.html").exists()
    assert all(p.read_bytes() != b"unreviewed" for p in app.rglob("*") if p.is_file())


def test_unreviewed_walkthrough_cannot_enter_app(app, inputs, monkeypatch):
    from scripts import prepare_python_class_tour
    monkeypatch.setattr(prepare_python_class_tour, 'document', lambda: 'wrong walkthrough')
    with pytest.raises(ValueError, match="시연 자료"):
        mac.stage_class(app, *inputs)
    assert not list(app.iterdir())


def test_class_separates_the_public_practice_and_instructor_examples(app, inputs):
    source = mac.stage_class(app, *inputs)
    for module in ("semester_gradebook", "instructor_semester_gradebook", "restore_students",
                   "assignment_transfer", "instructor_assignment_transfer"):
        relative = f"src/autograde/{module}.py"
        assert (source / relative).read_bytes() == (mac.ROOT / relative).read_bytes()
    assert (app / "Practice.html").read_bytes() == b"public practice"
    assert mac.checksum(app / "Python-Class.html") == mac.CLASSROOM_TOUR
    shortcut = (app / "Open-workbook.html").read_text(encoding="utf-8")
    assert shortcut.count("Faculty/workshop.html#class-example") == 2
    assert "default-src 'none'" in shortcut and "<script" not in shortcut
    assert (app / "Room/workbook_room.py").is_file()
    assert not list((app / "Room").rglob("Python-Class.html"))
    guide = (app / "Guide.html").read_text(encoding="utf-8")
    assert guide.count('src="data:image/png;base64,') == 10
    samples = app / "Room/Samples"
    assert list((samples / "student").iterdir()) == [samples / "student" / mac.portal.host.STUDENT]
    assert (samples / "student" / mac.portal.host.STUDENT).read_bytes() == inputs[1].read_bytes()
    partial = (samples / "1-60.py").read_text(encoding="utf-8")
    correct = (samples / "2-100.py").read_text(encoding="utf-8")
    assert partial != correct
    assert partial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10") == correct


@pytest.mark.parametrize("failure", [None, "--sections-check", "--workbook-check", "quiz"])
def test_relocation_exercises_all_lessons_before_handoff(app, monkeypatch, failure):
    """Exercise the three built-in checks and the live browser journey on the moved app."""
    (app / "Contents").mkdir()
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(
        dict(CFBundleShortVersionString=mac.VERSION, CFBundleVersion=mac.BUILD_NUMBER)))
    monkeypatch.setattr(mac, "inventory", lambda path: {})
    used = []

    def fake(command, **options):
        mode = command[1]
        if mode == '-c':
            command[-1].write_bytes(b"synthetic archive")
        if mode == "-IBS":
            assert not command[0].is_relative_to(app)
            assert command[0].as_posix().endswith("/Contents/Resources/Engine/Python/bin/python3")
            assert command[2].name == "check_mac_quiz.py"
            used.append("quiz")
            return mac.subprocess.CompletedProcess(command, int(failure == "quiz"), b"QUIZ_BROWSER_PASS\n")
        if mode in ('--check', '--sections-check', '--workbook-check'):
            assert not command[0].is_relative_to(app)
            used.append(mode)
            steps = {'--check': 'AUTHOR SAVE FIRST RETRY',
                     '--sections-check': 'CHECKCOPY CHECKPUBLISH CHECKRESTORE CHECKRETRY CHECKRESULTS',
                     '--workbook-check': 'PREVIEW CHECKDRAFT CHECKGRADE CHECKRESULTS'}[mode]
            if mode == failure:
                steps = steps.rsplit(" ", 1)[0]
            return mac.subprocess.CompletedProcess(command, 0, '\n'.join(
                ('ENGINE FILES PORTAL BROWSER ' + steps + ' CLEAN PASSED').split()))

    monkeypatch.setattr(mac.subprocess, "run", fake)
    if failure:
        labels = {"--sections-check": "분반 수업", "--workbook-check": "수업 묶음", "quiz": "학생 포털"}
        with pytest.raises(ValueError, match=labels[failure]):
            mac.checked_copy(app, app.parent)
    else:
        report = mac.checked_copy(app, app.parent)
        assert report["classroom_stages"][-3:] == ["RETRY", "CLEAN", "PASSED"]
        assert report["section_stages"][-3:] == ["CHECKRESULTS", "CLEAN", "PASSED"]
        assert report["workbook_stages"][4:8] == ["PREVIEW", "CHECKDRAFT", "CHECKGRADE", "CHECKRESULTS"]
        assert report["workbook_sha256"] == mac.WORKBOOK
    expected = ['--check', '--sections-check', '--workbook-check', 'quiz']
    assert used == (expected[:expected.index(failure) + 1] if failure else expected)


def test_only_a_pinned_faculty_workbook_can_be_bundled(app, monkeypatch):
    folder = app / "Faculty"
    folder.mkdir()
    demo = app.parent / "faculty.zip"
    workbook = demo.with_name(mac.WORKBOOK_NAME)
    target = folder / "Workbook-instructor.zip"
    with pytest.raises(ValueError, match="원본 파일"):
        mac.stage_workbook(app, demo)
    workbook.write_bytes(b"student bytes")
    with pytest.raises(ValueError, match="검증값"):
        mac.stage_workbook(app, demo)
    assert not target.exists()
    workbook.write_bytes(b"approved teaching example")
    monkeypatch.setattr(mac, "WORKBOOK", mac.checksum(workbook))
    mac.stage_workbook(app, demo)
    assert target.read_bytes() == workbook.read_bytes()
    with pytest.raises(FileExistsError):
        mac.stage_workbook(app, demo)
    assert not (app / "Room").exists()


def demo_package(app, monkeypatch, names=mac.DEMO_FILES):
    archive = app.parent / "faculty.zip"
    with ZipFile(archive, "w") as bundle:
        for name in names:
            bundle.writestr("Autograde-Python-Teaching-Demo/" + name, name.encode())
    monkeypatch.setattr(mac, "FACULTY", mac.checksum(archive))
    return archive


def test_faculty_pages_are_private_and_do_not_replace_existing_files(app, monkeypatch):
    archive = demo_package(app, monkeypatch)
    mac.stage_faculty(app, archive)
    assert {p.relative_to(app).as_posix(): p.read_bytes() for p in app.rglob("*") if p.is_file()} == {
        f"Faculty/{name}": name.encode() for name in mac.DEMO_FILES
    }
    page = app / "Faculty/START.html"
    page.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        mac.stage_faculty(app, archive)
    assert page.read_bytes() == b"keep"


@pytest.mark.parametrize("extra", ["../Room/answer.py", "roster.csv", "START.html", None])
def test_even_a_repinned_archive_requires_exactly_one_of_each_page(app, monkeypatch, extra):
    names = mac.DEMO_FILES + (extra,) if extra else mac.DEMO_FILES[:-1]
    if extra == "START.html":
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive = demo_package(app, monkeypatch, names)
    else:
        archive = demo_package(app, monkeypatch, names)
    with pytest.raises(ValueError, match="파일 목록"):
        mac.stage_faculty(app, archive)
    assert not list(app.iterdir())


def test_faculty_rejects_changed_archive_before_extraction(app, monkeypatch):
    archive = demo_package(app, monkeypatch)
    archive.write_bytes(archive.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="검증값"):
        mac.stage_faculty(app, archive)
    assert not list(app.iterdir())


@pytest.mark.skipif(os.name != "posix", reason="Mac packaging requires symbolic link support")
def test_faculty_rejects_link_even_to_approved_archive(app, monkeypatch):
    link = app.parent / "link.zip"
    link.symlink_to(demo_package(app, monkeypatch))
    with pytest.raises(ValueError, match="원본 파일"):
        mac.stage_faculty(app, link)
    assert not list(app.iterdir())


@pytest.mark.parametrize("changed", ["src/autograde/score.py", "web/src/page.tsx", "web/package.json",
                                      "web/src/unreviewed.tsx"])
def test_shared_source_detects_ui_and_server_drift(app, monkeypatch, changed):
    names = ("src/autograde/score.py", "web/src/page.tsx", "web/package.json")
    monkeypatch.setattr(mac.portal, "SUPPORT", ("web/package.json", "scripts/demo_python_class.py",
                                                "tests/isolated/classroom_https.py"))
    hashes = {}
    for name in names:
        target = app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(name.encode())
        hashes[name] = mac.checksum(target)
    monkeypatch.setattr(mac, "SHARED_SOURCE", sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest())
    mac.check_source(app)
    (app / changed).write_bytes(b"other release")
    with pytest.raises(ValueError, match=mac.RELEASE):
        mac.check_source(app)


@pytest.mark.skipif(os.name != "posix", reason="The Mac builder uses absolute POSIX paths")
def test_failed_relocation_check_leaves_no_partial_release(app, monkeypatch):
    def fail_after_copy(source, handoff):
        assert source == app
        (handoff / "preview.zip").write_bytes(b"incomplete")
        raise ValueError("trial failed")

    monkeypatch.setattr(mac, "checked_copy", fail_after_copy)
    with pytest.raises(ValueError, match="trial failed"):
        mac.publish(app, app.parent / "release")
    assert list(app.parent.iterdir()) == [app]


def test_builder_stages_and_validates_before_exposing_output(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    private = root / "build"
    share = root / "handoff"
    private.mkdir()
    share.mkdir()
    target = share / "new"
    monkeypatch.setattr(mac.tempfile, "gettempdir", lambda: str(private))
    monkeypatch.setattr(mac.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mac.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(mac.sys, "version_info", (3, 12))
    monkeypatch.setattr(mac.os, "geteuid", lambda: 501, raising=False)

    def staged(resources, *inputs):
        assert resources.is_relative_to(private)
        (resources / "sample").write_bytes(b"verified fixture")

    def checked(app, folder):
        assert app.is_relative_to(private) and folder.is_relative_to(private)
        assert not list(share.iterdir())
        return {"synthetic": True}

    monkeypatch.setattr(mac, "stage_runtime", staged)
    monkeypatch.setattr(mac, "seal", lambda app: None)
    monkeypatch.setattr(mac, "checked_copy", checked)
    assert mac.build(target, None, None, None, None) == {"synthetic": True}
    assert not list(private.iterdir())
    assert (target / mac.NAME / "Contents/Resources/sample").read_bytes() == b"verified fixture"
    assert list(share.iterdir()) == [target]
