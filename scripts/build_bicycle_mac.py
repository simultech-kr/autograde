"""Build a relocatable, ad-hoc signed internal Apple Silicon teaching rehearsal.

No distribution signature, notarization or commercial redistribution clearance.
All inputs used to create the application come from the local build machine.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import prepare_bicycle_portal as portal, build_bicycle_tour as tour
from scripts import bicycle_python_runtime as python_runtime, bicycle_proxy_runtime as proxy_runtime

TOOLS = ROOT / "scripts/bicycle_mac"
GRADER = "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c"
NAME = "Autograde Python.app"
EXECUTABLE = "AutogradePython"
IDENTITY = "kr.simultech.autograde.bicycle.rehearsal"
VERSION = "1.12.0"
BUILD_NUMBER = "13"
COMPACT = ("1.13.0", "14")
RELEASE = "R10.49.44"
# 370 shared files independently compared with both .44 installation archives.
SHARED_SOURCE = "553d8688c4148dfbfd3ca9c83e6dd022cc6cdffdecb102149b57411691bac8b6"
FACULTY = "1cb5ae6ced2d584e87090f5b7bf0f1af8200042b466bf6f3137a5ac210fa20eb"
WORKBOOK = "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a"
WORKBOOK_NAME = "Autograde-Python-count-75_streak-80_best-4-instructor.zip"
CLASSROOM_TOUR = "294d6b7735398a1b88e72f5e42358e67bd4442297d44e0ec3624a1d2dccebe01"
DEMO_FILES = ("START.html", "practice.html", "results.html", "scores.html", "score-input.xlsx",
              "classroom.html", "workshop.html", "SHA256SUMS")
MINIMUM = "15.0"


def checksum(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def stage_class(resources, lab, student, grader):
    """Include only the exercise, code and reviewed synthetic offline files."""
    from scripts import prepare_python_class_tour
    walkthrough = prepare_python_class_tour.document().encode("utf-8")
    if sha256(walkthrough).hexdigest() != CLASSROOM_TOUR:
        raise ValueError("교수자용 첫 수업 시연 자료가 검토한 파일과 다릅니다.")
    room = resources / "Room"
    source = room / "Autograde-Institution-Python/source"
    (source / "release").mkdir(parents=True)
    checked = portal.host.checked
    (source / "release/Autograde-Python-Lab.zip").write_bytes(checked(lab, portal.LAB, 8 << 20))
    samples = room / "Samples"
    (samples / "student").mkdir(parents=True)
    bundle = checked(student, portal.STUDENT, 8 << 20)
    (samples / "student" / portal.host.STUDENT).write_bytes(bundle)
    with ZipFile(BytesIO(bundle)) as files:
        (resources / "Practice.html").write_bytes(files.read("Autograde-Python-Lab.html"))
    (resources / "Grader.pyz").write_bytes(checked(grader, GRADER, 50 << 20))
    (resources / "Guide.html").write_text(tour.render(), encoding="utf-8")
    (resources / "Python-Class.html").write_bytes(walkthrough)
    # NSWorkspace drops a fragment when launching Chrome with a file URL.
    # Let a local, script-free document navigate to the three-problem selection.
    shutil.copyfile(TOOLS / "Open-workbook.html", resources / "Open-workbook.html")
    portal.copy_sources(source)
    portal.stage_host(room)
    partial = (source / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_text(encoding="utf-8")
    (samples / "1-60.py").write_text(partial, encoding="utf-8")
    (samples / "2-100.py").write_text(portal.once(partial, "extra_minutes // 10", "(extra_minutes + 9) // 10"),
                                     encoding="utf-8")
    (room / "live-desk.html").write_text(portal.desk(partial), encoding="utf-8")
    shutil.copyfile(TOOLS / "entry.py", resources / "entry.py")
    for helper in ("lesson_check.py", "workspace_check.py"):
        shutil.copyfile(TOOLS / helper, room / helper)
    shutil.copyfile(ROOT / "scripts/portal_trial/live_supervisor.py", room / "live_supervisor.py")
    # Keep the local desk, synthetic class and browser checks outside the server tree.
    for name in ("section_lesson.py", "section_rehearsal.py", "section_rehearsal.html"):
        shutil.copyfile(ROOT / "scripts" / name, room / name)
    for name in ("check_section_rehearsal.py", "section_student_journey.py", "section_teacher_journey.py"):
        shutil.copyfile(ROOT / "tests/isolated" / name, room / name)
    for helper in ("section_room.py", "workbook_room.py", "quiz_room.py", "quiz-desk.html"):
        shutil.copyfile(TOOLS / helper, room / helper)
    return source


def check_source(source):
    # The two synthetic HTTPS drivers exist only in the evaluation app.
    names = set(portal.SUPPORT) - {"scripts/demo_python_class.py", "tests/isolated/classroom_https.py"}
    for tree in ("src/autograde", "web/src"):
        names.update(p.relative_to(source).as_posix() for p in (source / tree).rglob("*") if p.is_file())
    hashes = {key: checksum(source / key) for key in names}
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != SHARED_SOURCE:
        raise ValueError(f"Mac 앱의 수업 코드가 두 {RELEASE} 기관판과 다릅니다. 원본을 대조하세요.")


def stage_faculty(resources, faculty):
    """Only the approved, private faculty handoff may enter the offline area."""
    raw = portal.host.checked(faculty, FACULTY, 32 << 20)
    prefix = "Autograde-Python-Teaching-Demo/"
    with ZipFile(BytesIO(raw)) as bundle:
        if (sorted(bundle.namelist()) != sorted(prefix + name for name in DEMO_FILES)
                or sum(row.file_size for row in bundle.infolist()) > 48 << 20):
            raise ValueError("교수자 전용 시연 자료의 파일 목록을 확인하세요.")
        # No archive-supplied paths, permissions or links. Never place this
        # folder under Room, the student handout or the server source tree.
        folder = resources / "Faculty"
        folder.mkdir(mode=0o700)
        for name in DEMO_FILES:
            (folder / name).write_bytes(bundle.read(prefix + name))


def stage_workbook(resources, faculty):
    """The reference submission ZIP is a sibling of the offline faculty ZIP.

    Keep this confidential input outside every HTTP and student resource root.
    Nothing downloaded during the presentation is copied into the app.
    """
    private = portal.host.checked(faculty.with_name(WORKBOOK_NAME), WORKBOOK, 32 << 10)
    with (resources / "Faculty/Workbook-instructor.zip").open("xb") as stream:
        stream.write(private)


def stage_runtime(resources, lab, student, grader, faculty):
    source = stage_class(resources, lab, student, grader)
    check_source(source)
    stage_faculty(resources, faculty)
    stage_workbook(resources, faculty)
    engine = resources / "Engine"
    engine.mkdir()
    print("Python 실행환경과 Chrome 드라이버 준비", flush=True)
    python = python_runtime.stage(engine / "Python")
    print("HTTPS 프록시 준비", flush=True)
    proxy = proxy_runtime.stage(engine / "Proxy")
    print("Next.js 포털 빌드", flush=True)
    from scripts import bicycle_web_runtime
    node = engine / "Python" / python["node"]
    if checksum(node) != python_runtime.NODE_SHA256:
        raise ValueError("검증된 브라우저 드라이버가 필요합니다.")
    web = bicycle_web_runtime.stage(source / "web", engine / "Web", node=node)
    report = dict(architecture="arm64", minimum_macos=MINIMUM, trial=True, production_approved=False,
                  server=RELEASE, shared_source_sha256=SHARED_SOURCE, faculty_sha256=FACULTY, workbook_sha256=WORKBOOK,
                  classroom_tour_sha256=CLASSROOM_TOUR,
                  grader_sha256=GRADER, student_sha256=portal.STUDENT, lab_sha256=portal.LAB,
                  python=python, proxy=proxy, web=web)
    (resources / "Build.json").write_text(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")


def empty_target(dest):
    if (not dest.is_absolute() or os.path.lexists(dest) or dest.parent.resolve(strict=True) != dest.parent
            or not dest.parent.is_dir() or ':' in str(dest) or any(ord(c) < 32 for c in str(dest))):
        raise ValueError("기존 경로·연결을 피하고 새 출력 폴더의 절대 경로를 지정하세요.")


def staging_parent(output):
    """Keep the unsealed tree and the live relocation test out of the handoff folder.

    A final rename needs one volume. If the per-user temporary directory is
    on another volume, keep staging on the chosen output volume instead.
    """
    temp = Path(tempfile.gettempdir()).resolve(strict=True)
    return temp if temp.stat().st_dev == output.parent.stat().st_dev else output.parent



def seal(app, *, compile_launcher=True, compact=False):
    contents = app / 'Contents'
    out = contents / 'MacOS'
    out.mkdir(exist_ok=True)
    if compile_launcher:
        subprocess.run(['/usr/bin/xcrun', 'swiftc', '-swift-version', '5', '-target', 'arm64-apple-macosx15.0',
                        '-O', TOOLS / 'Launcher.swift', '-o', out / EXECUTABLE], check=True, timeout=150)
    icon = contents / 'Resources/Autograde.icns'
    with tempfile.TemporaryDirectory(dir=app.parent) as scratch:
        icons = Path(scratch) / 'Autograde.iconset'
        icons.mkdir()
        subprocess.run(['/usr/bin/xcrun', 'swift', TOOLS / 'Icon.swift', icons], check=True, timeout=120)
        subprocess.run(['/usr/bin/iconutil', '-c', 'icns', icons, '-o', icon], check=True, timeout=30)
    version, number = COMPACT if compact else (VERSION, BUILD_NUMBER)
    info = dict(CFBundleName="Autograde Python", CFBundleDisplayName="Autograde Python",
                CFBundleIdentifier=IDENTITY, CFBundlePackageType="APPL", CFBundleExecutable=EXECUTABLE,
                CFBundleShortVersionString=version, CFBundleVersion=number, CFBundleIconFile=icon.name,
                NSHighResolutionCapable=True, LSMinimumSystemVersion=MINIMUM, LSApplicationCategoryType="public.app-category.education",
                NSHumanReadableCopyright="Autograde · Internal classroom evaluation")
    (contents / 'Info.plist').write_bytes(plistlib.dumps(info))
    subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', '--timestamp=none',
                    '--identifier', IDENTITY, app], check=True, timeout=120)
    subprocess.run(['/usr/bin/codesign', '--verify', '--strict', app], check=True, timeout=120)




def inventory(app):
    """Detect links, accidental local data, build-machine paths and post-run changes."""
    result = {}
    local = [str(p).encode() for p in (ROOT, Path.home(), app.parent) if len(p.parts) >= 3]
    overlap = max(map(len, local))
    for path in app.rglob('*'):
        name = path.relative_to(app).as_posix()
        if path.is_symlink():
            raise ValueError("시연 앱에 파일 링크가 있습니다.")
        if path.is_dir():
            continue
        if (path.stat().st_nlink != 1 or not path.is_file() or
                path.name.startswith('.env') or path.suffix.lower() in {
                    '.pyc', '.db', '.sqlite3', '.sqlite', '.key', '.pem', '.log', '.csv'}):
            raise ValueError("시연에 포함할 수 없는 파일입니다. " + name)
        digest = sha256()
        tail = b''
        with path.open('rb') as stream:
            while block := stream.read(1 << 20):
                data = tail + block
                if any(value in data for value in local):
                    raise ValueError("빌드 장비 경로가 남았습니다. " + name)
                tail = data[-overlap:]
                digest.update(block)
        result[name] = [digest.hexdigest(), path.stat().st_mode & 0o111 != 0]
    return result


def _trial(binary, mode, cwd, env):
    """Require all milestones for the selected lesson in the extracted application."""
    steps = {
        '--check': ['AUTHOR', 'SAVE', 'FIRST', 'RETRY'],
        '--sections-check': ['CHECKCOPY', 'CHECKPUBLISH', 'CHECKRESTORE', 'CHECKRETRY', 'CHECKRESULTS'],
        '--workbook-check': ['PREVIEW', 'CHECKDRAFT', 'CHECKGRADE', 'CHECKRESULTS'],
    }[mode]
    expected = ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', *steps, 'CLEAN', 'PASSED']
    output = subprocess.run([binary, mode], env=env, cwd=cwd, capture_output=True,
                            text=True, timeout=540)
    stages = output.stdout.splitlines()
    if output.returncode != 0 or stages != expected:
        # Do not echo arbitrary child output or include it in the release report.
        codes = set(expected) | {"VERIFY", "RUNTIME", "CLEANUP", "CANCEL", "BUSY", "CHROME", "WORKSPACE",
                                 "DOCKER", "REMOTE", "GRADER", "LOCATION", "SPACE", "MISSING", "CONFLICT",
                                 "STORE", "LOAD", "PLATFORM", "PROBE"}
        stage = next((s for s in reversed(stages) if s.startswith("FAIL-") and s[5:] in codes), "UNKNOWN")
        lesson = {"--sections-check": "분반 수업", "--workbook-check": "수업 묶음"}.get(mode, "수업")
        raise ValueError(f"{lesson} 점검에 실패했습니다 ({stage}). 실행 환경과 점검 단계를 확인하세요.")
    return stages


def _quiz_trial(resources, cwd, env):
    """Keep sample answers out of the shipped desk. Exercise only the verified local app."""
    probe = ROOT / "tests/isolated/check_mac_quiz.py"
    command = [resources / "Engine/Python/bin/python3", "-IBS", probe]
    result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=360)
    if result.returncode or result.stdout.splitlines()[-1:] != [b"QUIZ_BROWSER_PASS"]:
        raise ValueError("학생 포털 실습, 공식 제출, 재제출과 성적 대조를 확인하세요.")


def checked_copy(app, dest, *, compact=False):
    """Finder-compatible ZIP. Prove the clean, moved copy still works after extraction."""
    original = inventory(app)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    version, number = COMPACT if compact else (VERSION, BUILD_NUMBER)
    if (info.get("CFBundleShortVersionString"), info.get("CFBundleVersion")) != (version, number):
        raise ValueError("시연 앱의 버전과 빌드 번호를 확인하세요.")
    if compact:
        from scripts.bicycle_compact_mac import check_resources, check_routes
        check_resources(app)
    archive = dest / "Autograde-Python-Mac-Preview.zip"
    if os.path.lexists(archive):
        raise ValueError("새 출력 폴더를 사용하세요.")
    subprocess.run(['/usr/bin/ditto', '-c', '-k', '--norsrc', '--keepParent', app, archive],
                   check=True, timeout=180)
    with tempfile.TemporaryDirectory(dir=app.parent) as tmp:
        moved = Path(tmp) / '수업 점검' / NAME
        moved.parent.mkdir()
        subprocess.run(['/usr/bin/ditto', '-x', '-k', archive, moved.parent], check=True, timeout=180)
        if inventory(moved) != original:
            raise ValueError("압축을 풀고 나서 실행 파일이나 권한이 변경됐습니다.")
        if compact:
            check_routes(moved)
        binary = moved / "Contents/MacOS" / EXECUTABLE
        env = dict(HOME=str(Path.home()), PATH='/usr/bin:/bin:/usr/sbin:/sbin',
                   TMPDIR=os.environ.get('TMPDIR', '/tmp'), LANG='en_US.UTF-8')
        print('다른 경로에서 로그인, 임시본, 채점과 정리를 확인합니다.', flush=True)
        stages = _trial(binary, '--check', tmp, env)
        print('같은 복사본에서 분반 간 과제 복사, 공개, 재제출과 코드 비교를 확인합니다.', flush=True)
        section_stages = _trial(binary, '--sections-check', tmp, env)
        print('같은 복사본에서 수업 묶음 검토, 비공개 저장, 검증과 성적을 확인합니다.', flush=True)
        workbook_stages = _trial(binary, '--workbook-check', tmp, env)
        print('같은 분반에서 두 과제 공개, 브라우저 연습, 재제출, 코드 비교와 CSV를 확인합니다.', flush=True)
        _quiz_trial(moved / "Contents/Resources", tmp, env)
        subprocess.run([binary, '--verify'], cwd=tmp, env=env, check=True, timeout=60)
        if inventory(moved) != original:
            raise ValueError("수업이 끝난 뒤 앱 내부에 변경이 남았습니다.")
    return dict(name=archive.name, sha256=checksum(archive), size_bytes=archive.stat().st_size,
                version=version, build_number=number, server=RELEASE, faculty_sha256=FACULTY,
                classroom_tour_sha256=CLASSROOM_TOUR,
                application_files=len(original), prepared_files_bytes=sum((app / f).stat().st_size for f in original),
                changed_after_trial=False, signature="ad-hoc", notarized=False, production_approved=False,
                classroom_stages=stages, section_stages=section_stages, workbook_stages=workbook_stages,
                workbook_sha256=WORKBOOK, architecture="arm64", minimum_macos=MINIMUM)


def publish(app, output, *, compact=False):
    empty_target(output)
    with tempfile.TemporaryDirectory(dir=staging_parent(output)) as folder:
        handoff = Path(folder) / 'preview'
        handoff.mkdir()
        if compact:
            from scripts.bicycle_compact_mac import guide
            report = checked_copy(app, handoff, compact=True)
            report["compact"] = json.loads((app / "Contents/Resources/ClassroomRuntime.json").read_bytes())
            (handoff / 'README.md').write_bytes(guide())
        else:
            report = checked_copy(app, handoff)
            shutil.copyfile(TOOLS / 'README.md', handoff / 'README.md')
        (handoff / 'CHECK.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (handoff / 'SHA256SUMS').write_text(''.join(
            f"{checksum(f)}  {f.name}\n" for f in sorted(handoff.iterdir())), encoding='utf-8')
        # A separately executable copy stays beside the tested archive on the build Mac.
        app.rename(handoff / NAME)
        empty_target(output)
        handoff.rename(output)
    return report


def build(output, lab, student, grader, faculty):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac의 일반 사용자 환경과 Python 3.12가 필요합니다.")
    empty_target(output)
    with tempfile.TemporaryDirectory(dir=staging_parent(output)) as folder:
        app = Path(folder) / NAME
        resources = app / 'Contents/Resources'
        resources.mkdir(parents=True)
        stage_runtime(resources, lab, student, grader, faculty)
        seal(app)
        return publish(app, output)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for required in ('output', 'lab', 'student', 'grader', 'faculty'):
        parser.add_argument('--' + required, type=Path, required=True)
    arguments = parser.parse_args()
    try:
        result = build(**vars(arguments))
    except (OSError, ValueError, subprocess.SubprocessError) as failure:
        parser.error(str(failure))
    print(result['name'], result['sha256'])
