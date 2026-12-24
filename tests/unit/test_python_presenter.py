"""Deterministic private handoff without credentials, managed workspaces or an embedded IDE."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import zipfile

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "examples/python-workshop/build_presenter.py"
BUILDER = runpy.run_path(str(SCRIPT))
ASSEMBLE = BUILDER["assemble"]
VERSION = "0.5.34"
DIAGNOSTICS = f"Autograde-Mac-Check-{VERSION}.zip"
OFFLINE = "teacher/Autograde-Python-Offline-macOS-arm64.zip"
LESSON = "teacher/signed-sum-all.zip"
IDE = "Autograde IDE.app.zip"
SHOTS = ("example-mismatch.png", "example-match.png", "example-grades.png")
PAGES = ("Python-Lesson.html", "Autograde-Python-Classroom.html")


def test_walkthrough_is_reproducible_and_only_uses_explicit_qa_captures(tmp_path):
    render = runpy.run_path(str(SCRIPT.with_name("build_walkthrough.py")))["render"]
    (tmp_path / "personal.png").write_bytes(b"not-selected")
    for index, name in enumerate(SHOTS):
        (tmp_path / name).write_bytes(b"\x89PNG\r\n\x1a\n" + bytes([index]))
    output = render(tmp_path, VERSION)
    assert output == render(tmp_path, VERSION)
    assert output.count(b"<article ") == 9 and VERSION.encode() in output
    assert base64.b64encode(b"not-selected") not in output
    for name in SHOTS:
        assert base64.b64encode((tmp_path / name).read_bytes()) in output
    with pytest.raises(ValueError):
        render(tmp_path, "<script>")
    (tmp_path / SHOTS[0]).write_bytes(b"not-a-screen")
    with pytest.raises(ValueError):
        render(tmp_path, VERSION)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(names, link=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as out:
        for name in sorted(names):
            item = zipfile.ZipInfo(name)
            mode = stat.S_IFDIR | 0o700 if name.endswith("/") else stat.S_IFREG | 0o700
            item.external_attr = (stat.S_IFLNK | 0o777 if name == link else mode) << 16
            data = names[name] if isinstance(names, dict) else b"fixture"
            out.writestr(item, b"" if name.endswith("/") else data)
    return stream.getvalue()


def unpack(data):
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        return {name: package.read(name) for name in package.namelist()}


def signed_sum():
    description = "공백으로 구분한 정수 두 개를 입력받고 합을 한 줄에 출력하세요."
    read = "x, y = map(int, input().split())\n"
    solution, negative = read + "print(x + y)\n# 설명\n", read + "print(abs(x + y))\n"
    grading = {"negative_score": 60, "tests": [
        dict(title="기본 덧셈", input="2 3\n", output="5\n", public=True, practice=True, weight=60),
        dict(title="부호 확인", input="-10 1\n", output="-9\n", public=False, weight=40,
             hint="합이 음수인 경우의 부호를 확인하세요."),
    ]}
    return archive({
        "document.json": json.dumps(dict(title="부호가 있는 두 정수의 합", description=description,
                                         language="python", mode="direct", platform="linux",
                                         result_policy="immediate", due_at=None, opens_at=None, **grading)),
        "download-info.json": json.dumps(dict(origin="web", assignment_id=None, draft_id="draft_sum", unavailable={})),
        "starter.zip": archive({"README.md": description + "\n", "main.py": "# 계산식을 완성하세요.\n" + read}),
        "solution.zip": archive({"main.py": solution}),
        "negative.zip": archive({"main.py": negative}),
        "grading.zip": archive({"tests.json": json.dumps(grading), "solution/main.py": solution,
                                "negative/main.py": negative}),
    })


@pytest.fixture(scope="module")
def course_files():
    lessons = runpy.run_path(str(SCRIPT.parent / "lessons/build.py"))
    return {"README.md": b"Teacher", **{
        name + "-all.zip": lessons["lesson_zip"](name) for name in lessons["LESSONS"]}}


def manifest(folder):
    names = [path.relative_to(folder).as_posix() for path in folder.rglob("*")
             if path.is_file() and path.name != "SHA256SUMS"]
    checksums = "".join(f"{sha((folder / name).read_bytes())}  {name}\n" for name in sorted(names))
    (folder / "SHA256SUMS").write_bytes(checksums.encode())
    return sha(checksums.encode())


@pytest.fixture
def release(tmp_path):
    base = tmp_path / "확인한 시연본" / VERSION
    (base / "teacher/Python-Class/server/.venv").mkdir(parents=True)
    (base / "teacher/Python-Class/server/.venv/secret").write_bytes(b"NEVER_PACKAGE")
    (base / "teacher/START-HERE.md").write_bytes(b"NEVER_PACKAGE")
    (base / IDE).write_bytes(b"separate-ide-NOT_INSIDE")
    (base / "unrelated.zip").write_bytes(b"NEVER_PACKAGE")
    (base / OFFLINE).write_bytes(archive(BUILDER["KIT_FILES"] | {
        "server/school_autograde-0.1.0-py3-none-any.whl", "server/offline/fake-package.whl"}))
    (base / LESSON).write_bytes(signed_sum())
    (base / DIAGNOSTICS).write_bytes(archive(BUILDER["CHECK_FILES"] | {
        "mac-check/", "mac-check/._START-HERE.md"}))
    (base / "qa/mac").mkdir(parents=True)
    page = f"""<meta content="default-src 'none'"><title>{VERSION}</title>""" + '<article hidden></article>' * 9
    for shot in SHOTS:
        data = b"\x89PNG\r\n\x1a\n" + shot.encode()
        (base / "qa/mac" / shot).write_bytes(data)
        page += '<img src="data:image/png;base64,' + base64.b64encode(data).decode() + '">'
    (base / "Python-Demo.html").write_bytes(page.encode())
    manifest(base)
    return base


def test_delivery_transfers_to_an_empty_directory_with_no_development_links(release, tmp_path):
    output = tmp_path / "2차 시연" / "교수자 자료.zip"
    command = [sys.executable, "-I", str(SCRIPT), "--release", str(release),
               "--manifest-sha256", manifest(release), "--output", str(output)]
    result = subprocess.run(command, check=True, capture_output=True, encoding="utf-8")
    transfer = tmp_path / "받은 자료"
    original = output.read_bytes()
    assert sha(original) in result.stdout and sha((release / IDE).read_bytes()) in result.stdout
    with zipfile.ZipFile(output) as package:
        assert package.testzip() is None
        assert all(stat.S_ISREG(item.external_attr >> 16) for item in package.infolist())
        assert all(item.filename.startswith(f"Autograde-Python-{VERSION}/") for item in package.infolist())
        assert all(b"NEVER_PACKAGE" not in package.read(item) and b"NOT_INSIDE" not in package.read(item)
                   for item in package.infolist())
        package.extractall(transfer)
    assets = transfer / f"Autograde-Python-{VERSION}"
    assert {path.name for path in assets.iterdir()} == {
        "START-HERE.html", "SHA256SUMS", "Python-Demo.html", DIAGNOSTICS,
        Path(OFFLINE).name, Path(LESSON).name, *SHOTS}
    assert len(list(transfer.rglob("*"))) == 10
    guide = (assets / "START-HERE.html").read_text(encoding="utf-8")
    assert "{{" not in guide and "교수자 전용" in guide and sha((release / IDE).read_bytes()) in guide
    assert all(name not in guide for name in (*PAGES, "R8.6", "R8.5", "수업 설명 화면 열기"))
    for name in re.findall(r'(?:href|src)="([^"]+)"', guide):
        assert name == Path(name).name and (assets / name).is_file()
    for source in (OFFLINE, LESSON, DIAGNOSTICS, "Python-Demo.html", *("qa/mac/" + s for s in SHOTS)):
        assert (assets / Path(source).name).read_bytes() == (release / source).read_bytes()
    sums = (assets / "SHA256SUMS").read_text().splitlines()
    assert sums == sorted([f"{sha(p.read_bytes())}  {p.name}" for p in assets.iterdir()
                           if p.name != "SHA256SUMS"], key=lambda line: line[66:])
    copy = tmp_path / "other.zip"
    ASSEMBLE(release, copy)
    assert original == copy.read_bytes()
    with pytest.raises(ValueError):
        ASSEMBLE(release, output)
    assert output.read_bytes() == original


@pytest.fixture
def teaching_pages(release, monkeypatch):
    assert set(BUILDER["REVIEWED_PAGES"]) == set(PAGES)
    for name in PAGES:
        content = f"<!doctype html><title>Synthetic {name}</title>".encode()
        (release / name).write_bytes(content)
        monkeypatch.setitem(BUILDER["REVIEWED_PAGES"], name, sha(content))
    return manifest(release)


@pytest.mark.parametrize("tour", [False, True])
def test_reviewed_pages_and_optional_lessons_are_packaged_together(
        release, teaching_pages, course_files, tmp_path, monkeypatch, tour):
    if tour:
        for name in BUILDER["TOUR_PAGES"]:
            monkeypatch.setitem(BUILDER["TOUR_PAGES"], name, sha((release / name).read_bytes()))
    (release / "teacher" / BUILDER["COURSE"]).write_bytes(archive(course_files))
    (release / "teacher" / PAGES[0]).write_bytes(b"NEVER_PACKAGE")
    pin = manifest(release)
    first, second = tmp_path / "teacher.zip", tmp_path / "repeat.zip"
    for output in (first, second):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert first.read_bytes() == second.read_bytes()
    contents = unpack(first.read_bytes())
    root = f"Autograde-Python-{VERSION}/"
    guide = contents[root + "START-HERE.html"].decode()
    sums = contents[root + "SHA256SUMS"].decode().splitlines()
    if tour:
        assert "5개 탭" in guide and "R8.6" in guide and "R8.5" not in guide
        assert "실제 채점 준비" in guide and "9단계 실습" in guide
    else:
        assert "R8.5" in guide and "4개 탭" in guide and "R8.6" in guide
    assert "수업 설명 탭만 공유하세요" in guide
    assert "결과 분석 → 수업 설명 화면 열기" in guide
    assert root + BUILDER["COURSE"] in contents and BUILDER["COURSE"] in guide
    assert all(b"NEVER_PACKAGE" not in data and b"NOT_INSIDE" not in data for data in contents.values())
    for name in re.findall(r'(?:href|src)="([^"]+)"', guide):
        assert name == Path(name).name and root + name in contents
    for name, label in zip(PAGES, ("공개 예제로 수업 설명", "교수자 시연" if tour else "합성 수업 보고서")):
        content = contents[root + name]
        assert content == (release / name).read_bytes()
        assert f"{sha(content)}  {name}" in sums
        link, = re.findall(fr'<a [^>]*href="{re.escape(name)}"[^>]*>[^<]+</a>', guide)
        assert 'target="_blank"' in link and 'rel="noopener noreferrer"' in link
        assert label in link and "새 탭" in link


def test_new_pages_need_a_separately_pinned_manifest(release, teaching_pages, tmp_path):
    out = tmp_path / "unverified.zip"
    with pytest.raises(ValueError, match="--manifest-sha256"):
        ASSEMBLE(release, out)
    with pytest.raises(ValueError, match="검사값"):
        ASSEMBLE(release, out, manifest_sha256="0" * 64)
    assert not out.exists()


@pytest.fixture
def handoff_pages(release, monkeypatch):
    approved = BUILDER["R89_PAGES"]
    assert set(approved) == {*PAGES, "Python-Demo.html", "Python-Preview.html"}
    for name in approved:
        page = release / name
        if name != "Python-Demo.html":
            page.write_text(f"<title>R8.9 reviewed {name}</title>", encoding="utf-8")
        monkeypatch.setitem(approved, name, sha(page.read_bytes()))
    monkeypatch.setitem(ASSEMBLE.__globals__, "R89_OFFLINE_SHA256", sha((release / OFFLINE).read_bytes()))
    return manifest(release)


def test_assignment_handoff_links_all_reviewed_pages_and_lists_two_distinct_workflows(
        release, handoff_pages, tmp_path):
    outputs = [tmp_path / f"teacher-{i}.zip" for i in (1, 2)]
    for output in outputs:
        ASSEMBLE(release, output, manifest_sha256=handoff_pages)
    assert outputs[0].read_bytes() == outputs[1].read_bytes()
    contents = unpack(outputs[0].read_bytes())
    root = f"Autograde-Python-{VERSION}/"
    guide = contents[root + "START-HERE.html"].decode()
    assert "6개 탭" in guide and "R8.9" in guide and "5개 탭" not in guide
    assert all(f"<b>{label}</b>" in guide for label in (
        "수업 진행", "과제 공유", "오답 피드백", "수업 설명", "서버 갱신", "동시 제출"))
    assert "Ubuntu 가상 서버 40명" in guide and "Mac 60명" in guide
    assert "학생 웹에서 직접 수령하기" in guide and "선택한 과제 열기" in guide
    assert "실제 채점 준비" in guide and "수업 설명 탭만 공유" in guide
    assert "실제 과제 링크" in guide and "이 Mac에서만" in guide
    assert "student/starter.zip" in guide and "교수자만 보관" in guide
    assert not re.search(r'AK1-|https?://|<script', guide)
    for name in re.findall(r'(?:href|src)="([^"]+)"', guide):
        assert name == Path(name).name and root + name in contents
    for name in BUILDER["R89_PAGES"]:
        assert contents[root + name] == (release / name).read_bytes()
        assert f'href="{name}" target="_blank" rel="noopener noreferrer"' in guide
    assert contents[root + Path(OFFLINE).name] == (release / OFFLINE).read_bytes()
    assert contents[root + "SHA256SUMS"].decode().splitlines() == sorted(
        [f"{sha(data)}  {name.removeprefix(root)}" for name, data in contents.items()
         if name != root + "SHA256SUMS"], key=lambda line: line[66:])


@pytest.mark.parametrize("failure", [
    "unverified", "stale-manifest", "missing-preview", "missing-pair", OFFLINE, *BUILDER["R89_PAGES"],
])
def test_rehashed_stale_pages_or_old_offline_kit_cannot_be_selected_for_handoff(
        release, handoff_pages, tmp_path, failure):
    if failure == "missing-preview":
        (release / "Python-Preview.html").unlink()
    elif failure == "missing-pair":
        for name in PAGES:
            (release / name).unlink()
    elif failure == OFFLINE:
        # Still structurally valid. A previous kit cannot fulfill this tour's login steps.
        data = unpack((release / OFFLINE).read_bytes())
        data["server/scripts/python_demo_console.html"] = b"older teacher screen"
        (release / OFFLINE).write_bytes(archive(data))
    elif failure not in ("unverified", "stale-manifest"):
        (release / failure).write_bytes((release / failure).read_bytes() + b"\n")
    pin = None if failure == "unverified" else "0" * 64 if failure == "stale-manifest" else manifest(release)
    output = tmp_path / "invalid.zip"
    with pytest.raises(ValueError):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert not output.exists()


@pytest.fixture
def practice_pages(release, handoff_pages, course_files, monkeypatch):
    page = release / "Python-Practice.html"
    page.write_bytes(b"<!doctype html><title>R9.0 public practice</title>")
    previous = (release / OFFLINE).read_bytes()
    kit = unpack(previous)
    kit["server/scripts/python_demo_console.html"] = b"R9.0 teacher kit"
    (release / OFFLINE).write_bytes(archive(kit))
    (release / "teacher" / BUILDER["COURSE"]).write_bytes(archive(course_files))
    monkeypatch.setitem(ASSEMBLE.__globals__, "R90_PRACTICE_SHA256", sha(page.read_bytes()))
    monkeypatch.setitem(ASSEMBLE.__globals__, "R90_OFFLINE_SHA256", sha((release / OFFLINE).read_bytes()))
    return manifest(release), previous


def test_practice_kit_preserves_reviewed_tour_and_adds_standalone_guide(release, practice_pages, tmp_path):
    pin, _ = practice_pages
    first, second = tmp_path / "teacher.zip", tmp_path / "copy.zip"
    for output in (first, second):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert first.read_bytes() == second.read_bytes()
    root = f"Autograde-Python-{VERSION}/"
    contents = unpack(first.read_bytes())
    names = {*BUILDER["R89_PAGES"], "Python-Practice.html", DIAGNOSTICS, *SHOTS,
             Path(OFFLINE).name, Path(LESSON).name, BUILDER["COURSE"], "START-HERE.html", "SHA256SUMS"}
    assert set(contents) == {root + name for name in names}
    for name in (*BUILDER["R89_PAGES"], "Python-Practice.html", OFFLINE, LESSON, "teacher/" + BUILDER["COURSE"]):
        assert contents[root + Path(name).name] == (release / name).read_bytes()
    guide = contents[root + "START-HERE.html"].decode()
    ide_pin = sha((release / IDE).read_bytes())
    # Check the reviewed R9.0 template independently of changes to the R9.1 sections.
    template = guide.replace(VERSION, "{{VERSION}}").replace(ide_pin, "{{IDE_SHA256}}")
    assert sha(template.encode()) == "a572918979035682604bbc77702c5b6cdf981d88003c25bde30edffe007c6fa3"
    assert VERSION in guide and ide_pin in guide
    for name in (*BUILDER["R89_PAGES"], "Python-Practice.html"):
        assert f'href="{name}"' in guide
    for name in re.findall(r'(?:src|href)="([^"]+)"', guide):
        assert name.startswith("#") or name.split("#")[0] in names
    assert contents[root + "SHA256SUMS"].decode().splitlines() == [
        f"{sha(contents[root + name])}  {name}" for name in sorted(names - {"SHA256SUMS"})]


@pytest.mark.parametrize("failure", [
    "unverified", "stale-manifest", "old-kit", "unlisted", "missing-practice", "missing-lessons",
    "missing-tour", "mismatched-practice", "changed-kit", *BUILDER["R89_PAGES"],
])
def test_practice_page_and_kit_reject_mismatches_even_with_reissued_manifest(
        release, practice_pages, tmp_path, failure):
    pin, previous = practice_pages
    practice = release / "Python-Practice.html"
    if failure == "unverified":
        pin = None
    elif failure == "stale-manifest":
        pin = "0" * 64
    else:
        if failure == "old-kit":
            (release / OFFLINE).write_bytes(previous)
        elif failure == "changed-kit":
            kit = unpack((release / OFFLINE).read_bytes())
            kit["class-preview.html"] = b"unreviewed"
            (release / OFFLINE).write_bytes(archive(kit))
        elif failure in ("missing-practice", "unlisted"):
            practice.unlink()
        elif failure == "missing-lessons":
            (release / "teacher" / BUILDER["COURSE"]).unlink()
        elif failure == "missing-tour":
            for name in PAGES:
                (release / name).unlink()
        else:
            path = practice if failure == "mismatched-practice" else release / failure
            path.write_bytes(path.read_bytes() + b"\n")
        pin = manifest(release)
        if failure == "unlisted":
            practice.write_bytes(b"<!doctype html><title>R9.0 public practice</title>")
    output = tmp_path / "rejected.zip"
    with pytest.raises(ValueError):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert not output.exists()


@pytest.mark.parametrize("name", ["Python-Practice.html", OFFLINE])
def test_teaching_pair_is_reread_against_original_hashes(release, practice_pages, tmp_path, name):
    pin, _ = practice_pages
    path = release / name
    path.write_bytes(path.read_bytes() + b"replaced since review")
    output = tmp_path / "invalid.zip"
    with pytest.raises(ValueError, match="SHA256SUMS"):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert not output.exists()


@pytest.fixture
def comparison_pages(release, practice_pages, monkeypatch):
    _, r89_kit = practice_pages
    tour = release / PAGES[1]
    r89_tour = tour.read_bytes()
    r90_kit = (release / OFFLINE).read_bytes()
    tour.write_bytes(b"<title>Eight stages of R9.0</title>")
    kit = unpack(r90_kit)
    kit["server/scripts/python_demo_console.html"] = b"R9.1 case comparison"
    (release / OFFLINE).write_bytes(archive(kit))
    monkeypatch.setitem(ASSEMBLE.__globals__, "R91_CLASSROOM_SHA256", sha(tour.read_bytes()))
    monkeypatch.setitem(ASSEMBLE.__globals__, "R91_OFFLINE_SHA256", sha((release / OFFLINE).read_bytes()))
    return manifest(release), r89_tour, r89_kit, r90_kit


@pytest.mark.parametrize("edition", ["R9.1", "R9.2"])
def test_comparison_guide_pairs_recorded_tour_and_live_case_analysis(release, comparison_pages, tmp_path, monkeypatch, edition):
    pin, *_ = comparison_pages
    if edition == "R9.2":
        kit = unpack((release / OFFLINE).read_bytes())
        kit["server/scripts/python_demo_console.html"] = b"R9.2 receipt then grade"
        (release / OFFLINE).write_bytes(archive(kit))
        pin = manifest(release)
        with pytest.raises(ValueError):
            ASSEMBLE(release, tmp_path / "unknown.zip", manifest_sha256=pin)
        monkeypatch.setitem(ASSEMBLE.__globals__, "R92_OFFLINE_SHA256", sha((release / OFFLINE).read_bytes()))
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    for output in (first, second):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert first.read_bytes() == second.read_bytes()
    root = f"Autograde-Python-{VERSION}/"
    contents = unpack(first.read_bytes())
    guide = contents[root + "START-HERE.html"].decode()
    assert not re.search(r"R8\.9|6개 탭|<!--|\{\{|AK1-|https?://|<script", guide)
    assert ("접수번호와 시각" in guide) == (edition == "R9.2")
    assert BUILDER["RECEIPT"] not in guide and "이 실습으로 초안 만들기" not in guide
    for phrase in (f"교수자 실습판 {edition}", "8단계 시연은 R9.0", "01 오답 검증", "기대 점수를 60",
                   "04 제출과 정산", "40분과 41분", "수업 결과 분석하기 → 테스트별 학습 현황",
                   "테스트 3", "실패 → 통과", "코드·이력 보기", "교수자 전용", "student/starter.zip",
                   sha((release / IDE).read_bytes())):
        assert phrase in guide
    assert guide.count('<a class="start') == 3 and guide.count("<summary>") == 4
    assert f'href="{DIAGNOSTICS}" download' in guide
    names = {*BUILDER["R89_PAGES"], "Python-Practice.html", DIAGNOSTICS, *SHOTS,
             Path(OFFLINE).name, Path(LESSON).name, BUILDER["COURSE"], "START-HERE.html", "SHA256SUMS"}
    assert set(contents) == {root + name for name in names}
    for name in (*BUILDER["R89_PAGES"], "Python-Practice.html", DIAGNOSTICS):
        assert f'href="{name}"' in guide
        assert contents[root + name] == (release / name).read_bytes()
    assert contents[root + Path(OFFLINE).name] == (release / OFFLINE).read_bytes()
    assert contents[root + "SHA256SUMS"].decode().splitlines() == [
        f"{sha(contents[root + name])}  {name}" for name in sorted(names - {"SHA256SUMS"})]


@pytest.fixture(params=["R9.3", "R9.5"])
def bank_pages(release, comparison_pages, monkeypatch, request):
    old = (release / OFFLINE).read_bytes()
    kit = unpack(old)
    kit["server/scripts/python_demo_console.html"] = (request.param + " lesson bank").encode()
    (release / OFFLINE).write_bytes(archive(kit))
    (release / BUILDER["RECEIPT"]).write_bytes(b"<!doctype html><title>Five receipt scenes</title>")
    key = request.param.replace(".", "") + "_OFFLINE_SHA256"
    monkeypatch.setitem(ASSEMBLE.__globals__, key, sha((release / OFFLINE).read_bytes()))
    if request.param == "R9.5":
        feedback = release / BUILDER["FEEDBACK"]
        feedback.write_bytes(b"<!doctype html><title>Three public results</title>")
        monkeypatch.setitem(ASSEMBLE.__globals__, "FEEDBACK_SHA256", sha(feedback.read_bytes()))
    for name in (BUILDER["RECEIPT"], IDE, DIAGNOSTICS):
        monkeypatch.setitem(ASSEMBLE.__globals__["R93_ASSETS"], name, sha((release / name).read_bytes()))
    return manifest(release), old, request.param


def test_bank_guide_has_distinct_launch_paths_lesson_and_bundled_receipt(release, bank_pages, tmp_path):
    pin, _, revision = bank_pages
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    for dest in first, second:
        ASSEMBLE(release, dest, manifest_sha256=pin)
    assert first.read_bytes() == second.read_bytes()
    root = f"Autograde-Python-{VERSION}/"
    contents = unpack(first.read_bytes())
    guide = contents[root + "START-HERE.html"].decode()
    assert not re.search(r"<!--|\{\{|AK1-|https?://|<script", guide)
    assert guide.count("<summary>") == 4
    assert ("main.py:1:8" in guide and "학생에게 공개된 피드백" in guide) == (revision == "R9.5")
    for phrase in (f"교수자 실습판 {revision}", "접수와 채점 5장면 보기", "접수번호와 시각",
                   "브라우저 편집기는 시연 전용", "기관 포털에서 수령 코드", "IDE에서 제출",
                   "Start.command", "Start-IDE.command", "학생 IDE 열기 → 수령 코드 발급",
                   "과제 관리 → 새 과제 등록 → Python 실습 선택", "02 가장 긴 연속 수신 기록",
                   "이 실습으로 초안 만들기", "오답 기대 점수 수정", "실패 → 통과"):
        assert phrase in guide
    receipt = BUILDER["RECEIPT"]
    feedback = BUILDER["FEEDBACK"]
    assert (root + feedback in contents) == (revision == "R9.5")
    if revision == "R9.5":
        assert f'href="{feedback}" target="_blank" rel="noopener noreferrer"' in guide
        assert contents[root + feedback] == (release / feedback).read_bytes()
    assert f'href="{receipt}" target="_blank" rel="noopener noreferrer"' in guide
    assert contents[root + receipt] == (release / receipt).read_bytes()
    assert all(root + name in contents for name in re.findall('href="([^"]+)"', guide))
    assert contents[root + "SHA256SUMS"].decode().splitlines() == [
        f"{sha(data)}  {name.removeprefix(root)}" for name, data in sorted(contents.items())
        if name != root + "SHA256SUMS"]


@pytest.mark.parametrize("case", ["stale-kit", "unverified", "omitted", "post-review", "wrong-feedback", IDE, DIAGNOSTICS,
                                  BUILDER["RECEIPT"], OFFLINE, "Python-Practice.html", PAGES[1]])
def test_bank_rejects_receipt_or_ide_from_another_build(release, bank_pages, tmp_path, case):
    original, old_kit, _ = bank_pages
    if case == "stale-kit":
        (release / OFFLINE).write_bytes(old_kit)
    elif case == "wrong-feedback":
        (release / BUILDER["FEEDBACK"]).write_bytes(b"wrong classroom")
    elif case == "omitted":
        (release / BUILDER["RECEIPT"]).unlink()
    elif case != "unverified":
        path = release / (BUILDER["RECEIPT"] if case == "post-review" else case)
        path.write_bytes(path.read_bytes() + b"\n")
    pin = None if case == "unverified" else original if case == "post-review" else manifest(release)
    output = tmp_path / "wrong-pair.zip"
    with pytest.raises(ValueError):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert not output.exists()


@pytest.mark.parametrize("failure", [
    "unverified", "old-tour", "r89-kit", "r90-kit", "missing-practice", "missing-lessons",
    "missing-tour", "changed-practice", OFFLINE, *BUILDER["R89_PAGES"],
])
def test_comparison_edition_rejects_cross_pairs_and_changed_inputs(release, comparison_pages, tmp_path, failure):
    _, old_tour, r89_kit, r90_kit = comparison_pages
    if failure == "old-tour":
        (release / PAGES[1]).write_bytes(old_tour)
    elif failure in ("r89-kit", "r90-kit"):
        (release / OFFLINE).write_bytes(r89_kit if failure == "r89-kit" else r90_kit)
    elif failure == "missing-practice":
        (release / "Python-Practice.html").unlink()
    elif failure == "missing-lessons":
        (release / "teacher" / BUILDER["COURSE"]).unlink()
    elif failure == "missing-tour":
        (release / PAGES[1]).unlink()
    elif failure != "unverified":
        path = release / ("Python-Practice.html" if failure == "changed-practice" else failure)
        path.write_bytes(path.read_bytes() + b"\n")
    pin = None if failure == "unverified" else manifest(release)
    output = tmp_path / "wrong-pair.zip"
    with pytest.raises(ValueError):
        ASSEMBLE(release, output, manifest_sha256=pin)
    assert not output.exists()


@pytest.mark.parametrize("name", PAGES)
@pytest.mark.parametrize("change", ["partial", "missing", "edited", "rehashed", "link"])
def test_teaching_pair_must_match_both_manifest_and_review(release, teaching_pages, tmp_path, name, change):
    page = release / name
    pin = teaching_pages
    if change == "partial":
        page.unlink()
        pin = manifest(release)
    elif change == "missing":
        page.unlink()
    elif change == "link":
        if os.name != "posix":
            pytest.skip("POSIX Mac preparation host")
        outside = tmp_path / "moved.html"
        page.rename(outside)
        page.symlink_to(outside)
    else:
        page.write_bytes(b"<script>altered</script>")
        if change == "rehashed":
            pin = manifest(release)
    out = tmp_path / "invalid.zip"
    with pytest.raises(ValueError, match={"partial": "함께", "missing": "배포 원본", "link": "배포 원본",
                                          "edited": "SHA256SUMS", "rehashed": "검토한"}[change]):
        ASSEMBLE(release, out, manifest_sha256=pin)
    assert not out.exists()


def test_extra_lessons_are_checked_individually_and_only_included_with_manifest(release, tmp_path, course_files):
    name = BUILDER["COURSE"]
    pack = release / "teacher" / name
    for extra in (False, True):
        files = course_files.copy()
        if extra:
            files["04-votes-all.zip"] = archive({**unpack(files["04-votes-all.zip"]), "session.txt": b"private"})
        pack.write_bytes(archive(files))
        if not extra:
            ASSEMBLE(release, tmp_path / "unlisted.zip")
            with zipfile.ZipFile(tmp_path / "unlisted.zip") as unlisted:
                assert name.encode() not in unlisted.read(f"Autograde-Python-{VERSION}/START-HERE.html")
            ASSEMBLE(release, tmp_path / "with.zip", manifest_sha256=manifest(release))
            with zipfile.ZipFile(tmp_path / "with.zip") as included:
                assert name.encode() in included.read(f"Autograde-Python-{VERSION}/START-HERE.html")
                assert included.read(f"Autograde-Python-{VERSION}/{name}") == pack.read_bytes()
        else:
            with pytest.raises(ValueError, match="범위 밖"):
                ASSEMBLE(release, tmp_path / "invalid.zip", manifest_sha256=manifest(release))
            assert not (tmp_path / "invalid.zip").exists()


@pytest.mark.parametrize("name", sorted(BUILDER["REVIEWED_STARTERS"]))
def test_solution_replacing_starter_is_rejected_even_with_new_release_manifest(release, tmp_path, course_files, name):
    direct = name == BUILDER["LESSON"]
    exercise = unpack((release / LESSON).read_bytes() if direct else course_files[name])
    exercise["starter.zip"] = exercise["solution.zip"]
    if direct:
        (release / LESSON).write_bytes(archive(exercise))
    else:
        (release / "teacher" / BUILDER["COURSE"]).write_bytes(archive({**course_files, name: archive(exercise)}))
    with pytest.raises(ValueError, match=r"starter\.zip.*" + re.escape(name)):
        ASSEMBLE(release, tmp_path / "fail.zip", manifest_sha256=manifest(release))
    assert not (tmp_path / "fail.zip").exists()


@pytest.mark.parametrize("mistake", ["answer", "private-hint", "tests", "symlink", "wrong-lesson"])
def test_student_files_are_checked_even_if_names_are_correct(course_files, mistake):
    name = "02-signal-all.zip"
    exercise = unpack(course_files[name])
    student = unpack(exercise["starter.zip"])
    if mistake == "answer":
        student["main.py"] = unpack(exercise["solution.zip"])["main.py"]
    elif mistake == "private-hint":
        student["README.md"] += json.loads(exercise["document.json"])["tests"][-1]["hint"].encode()
    elif mistake == "tests":
        student["tests.json"] = unpack(exercise["grading.zip"])["tests.json"]
    elif mistake == "wrong-lesson":
        student = unpack(unpack(course_files["01-studio-all.zip"])["starter.zip"])
    exercise["starter.zip"] = archive(student, link="main.py" if mistake == "symlink" else None)
    with pytest.raises(ValueError, match=r"starter\.zip.*02-signal"):
        BUILDER["check_archive"](BUILDER["COURSE"], archive({**course_files, name: archive(exercise)}))


@pytest.mark.parametrize("changed", [OFFLINE, LESSON, IDE, DIAGNOSTICS, "Python-Demo.html", "qa/mac/" + SHOTS[0]])
def test_wrong_checksum_refuses_publication(release, tmp_path, changed):
    (release / changed).write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA256SUMS"):
        ASSEMBLE(release, tmp_path / "fail.zip")
    assert not (tmp_path / "fail.zip").exists()


def test_manifest_pin_duplicate_and_mismatched_screenshots(release, tmp_path):
    output = tmp_path / "fail.zip"
    pin = manifest(release)
    sums = release / "SHA256SUMS"
    sums.write_bytes(sums.read_bytes() + sums.read_bytes().splitlines(keepends=True)[0])
    with pytest.raises(ValueError, match="검사값"):
        ASSEMBLE(release, output, manifest_sha256=pin)
    with pytest.raises(ValueError, match="중복"):
        ASSEMBLE(release, output)
    (release / "qa/mac" / SHOTS[0]).write_bytes(b"\x89PNG\r\n\x1a\nstale")
    manifest(release)
    with pytest.raises(ValueError, match="9단계"):
        ASSEMBLE(release, output)
    assert not output.exists()


@pytest.mark.parametrize("bad", ["../outside", "/private/file", "server/.venv/secret", r"server\private",
                                 "autograde.db", "mac-check/._secret", "link", "missing"])
def test_rejects_nested_archive_with_unsafe_or_missing_content(release, tmp_path, bad):
    entries = BUILDER["CHECK_FILES"].copy()
    if bad == "missing":
        entries.remove("mac-check/check-macos-classroom.command")
    elif bad != "link":
        entries.add(bad)
    link = "mac-check/START-HERE.md" if bad == "link" else None
    (release / DIAGNOSTICS).write_bytes(archive(entries, link=link))
    manifest(release)
    with pytest.raises(ValueError, match="ZIP"):
        ASSEMBLE(release, tmp_path / "fail.zip")
    assert not (tmp_path / "fail.zip").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX Mac preparation host")
def test_no_source_directory_links(release, tmp_path):
    moved = tmp_path / "other"
    (release / "teacher").rename(moved)
    (release / "teacher").symlink_to(moved, target_is_directory=True)
    with pytest.raises(ValueError, match="배포 원본"):
        ASSEMBLE(release, tmp_path / "fail.zip")
    assert not (tmp_path / "fail.zip").exists()
