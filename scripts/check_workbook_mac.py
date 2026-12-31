"""Read-only Mac 1.11–1.13 rehearsal check. No inspected application or server code is executed.

Run with Python 3.12 -ISB on macOS. Before the first local preview is pinned,
the output is a candidate inventory, not a trusted release identifier.
"""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import sys
import tarfile
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import bicycle_mac_payload as payload, bicycle_mac_records as records
from scripts import build_score_catalog_institution as quizzes
from scripts import build_workbook_institution as server
from scripts import python_trial_history as fs
from scripts.verify_bicycle_delivery import require, verify_folder


class Profile(NamedTuple):
    version: str
    build: str
    edition: str
    count: int
    shared: str
    quiz: bool


WORKBOOK = Profile("1.11.0", "12", "R10.49.43", 367,
                   "3083b4d76419d7b2ae60bf763586c11aad33aa5556e9e34c605af1db24c6e337", False)
QUIZ = Profile("1.12.0", "13", "R10.49.44", 370,
               "553d8688c4148dfbfd3ca9c83e6dd022cc6cdffdecb102149b57411691bac8b6", True)
COMPACT = QUIZ._replace(version="1.13.0", build="14")
IDENTITY = "kr.simultech.autograde.bicycle.rehearsal"
BOOK = "7b14b6d1247fef1db190e067281e4bd254152f7af0e340cb1afcb403da70fc5f"
KIT = "Autograde-Python-Teaching-Demo"
PRIVATE = "Autograde-Python-count-75_streak-80_best-4-instructor.zip"
SHORTCUT = "d32e19064439bcee82603f8a7b5e5c500a04a902684a868f57b402ed61ab4867"
# The same reviewed runtime files (contents and executable bits) as 1.9 and 1.10.
ENGINE = "465d513a4ed49b8a5e008183a0efc19e1b00b0e019f2309f941f9ce00e95489f"
MODULES = "81be9288d71c46f47b9adb2f6e7e0d0b72c4aa5b0f16f664d0144bac56f414f9"
LAB = "release/Autograde-Python-Lab.zip"
BICYCLE = "6eaa5c454defae8c582da82529eb9f43625192f09165076be58cc386228147a3"
GRADER = "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c"
RES = "Contents/Resources/"
ROOT = "Autograde-Institution-Python/source/"
SOURCE = RES + "Room/" + ROOT
FACULTY = RES + "Faculty/"
CATALOG = SOURCE + "src/autograde/workshops/python_score_catalog.json"
CATALOG_PIN = "80e16531d81f7bd0ed3651675c6d8b629a0609cb5edad122246853d69e3c2c6e"
SHARED_SUPPORT = {
    "scripts/deploy/deploy.py", "scripts/deploy/deployment_config.py", "scripts/deploy/supervisor.py",
    "config/nginx-autograde-portal.conf.example", "config/nginx-autograde-next.locations.conf.example",
    "web/package.json", "web/package-lock.json", "web/next-env.d.ts", "web/next.config.ts",
    "web/tsconfig.json", "web/tests/fixtures.ts",
}


def sha(data):
    return sha256(data).hexdigest()


def _shared(files, prefix, profile):
    source = {key.removeprefix(prefix): digest for key, digest in files.items() if key.startswith(prefix)}
    common = {k: v for k, v in source.items() if k in SHARED_SUPPORT or k.startswith(("src/autograde/", "web/src/"))}
    require(len(common) == profile.count and sha(json.dumps(common, sort_keys=True).encode()) == profile.shared,
            f"기관판과 공통인 수업 코드 {profile.count}개를 확인하세요.")
    return common


def _servers(directory, profile=WORKBOOK):
    reviewed, labs = [], []
    release = quizzes if profile.quiz else server
    for edition in ("standard", "google"):
        raw, lab, _ = release.read_verified(directory, edition)
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as bundle:
            files = {entry.name: sha(bundle.extractfile(entry).read()) for entry in bundle}
        reviewed.append(_shared(files, ROOT, profile))
        labs.append(sha(lab))
    require(reviewed[0] == reviewed[1] and labs[0] == labs[1], "서버 두 판의 소스 또는 실습실이 다릅니다.")
    return reviewed[0], labs[0]


def _lesson_blobs(workshop):
    # Both versions carry the same reviewed offline workshop. Derive every
    # private pattern independently of the application being inspected.
    _, start, data = workshop.partition(b'<script id="workshopData" type="application/json">')
    data, end, _ = data.partition(b"</script>")
    require(start and end, "교수자 실습 자료가 없습니다.")
    rows = json.loads(data)["rows"]
    catalog = {f"{row['kind']}-{row['value']}": row["instructor"] for row in rows}
    require(len(rows) == len(catalog) == 22 and
            sha((json.dumps(catalog, indent=2) + "\n").encode("ascii")) == CATALOG_PIN,
            "교수자용 퀴즈 22개와 기관판의 원본이 다릅니다.")
    return [b64decode(item, validate=True) for item in catalog.values()]


def _markers(workbook, lessons):
    return [blob for part in (workbook, *lessons) for blob in (part, b64encode(part))]


def _book(folder):
    index = verify_folder(folder, BOOK)
    kit = index["faculty/" + KIT + ".zip"]
    private = index["faculty/" + PRIVATE]
    prefix = "faculty/" + KIT + "/"
    files = {n.removeprefix(prefix): d for n, d in index.items() if n.startswith(prefix)}
    with ZipFile(BytesIO(server._checked(folder / "faculty" / (KIT + ".zip"), kit, 32 << 20))) as z:
        require(len(files) == len(z.namelist()) == 8 and
                all(sha(z.read(KIT + "/" + n)) == digest for n, digest in files.items()),
                "교수자 시연 ZIP과 압축 해제된 파일이 다릅니다.")
        lessons = _lesson_blobs(z.read(KIT + "/workshop.html"))
    files["Workbook-instructor.zip"] = private
    raw = server._checked(folder / "faculty" / PRIVATE, private, 32 << 10)
    with ZipFile(BytesIO(raw)) as z:
        parts = [z.read(n) for n in z.namelist() if n.endswith(".zip")]
    require(len(parts) == len(set(parts)) == 3 and set(parts).issubset(lessons), "교수자 과제 ZIP 세 개를 확인하세요.")
    return kit, files, _markers(raw, lessons)


def _scan(app, files, markers, counts, profile=WORKBOOK):
    # The signing verifier limits entry counts to *issued* builds. This bounded
    # walk can also fingerprint the first new preview before those pins exist.
    total = 0
    def fail(exc):
        raise ValueError("앱 폴더를 읽을 수 없습니다.") from exc

    for folder, children, names, fd in os.fwalk(app, follow_symlinks=False, onerror=fail):
        base = Path(folder).relative_to(app)
        counts["directories"] += 1
        require(len(base.parts) < 64 and counts["directories"] <= 1300 and len(names) + len(files) <= 8200,
                "예상한 앱 크기를 넘었습니다.")
        for child in children:
            mode = os.stat(child, dir_fd=fd, follow_symlinks=False).st_mode
            require(stat.S_ISDIR(mode), "앱 내부의 폴더 연결은 허용하지 않습니다.")
            yield (base / child).as_posix(), mode, b""
        for name in names:
            path = (base / name).as_posix()
            require(not name.startswith(".env") and Path(name).suffix.lower() not in
                    {".pyc", ".db", ".sqlite", ".sqlite3", ".key", ".pem", ".log", ".csv"},
                    "배포에서 제외할 개인 파일이 있습니다.")
            data, mode = fs._read(name, min(160 << 20, (560 << 20) - total), dir_fd=fd)
            total += len(data)
            digest = sha(data)
            if path == CATALOG:
                require(profile.quiz and digest == CATALOG_PIN and not mode & 0o111,
                        "서버 전용 퀴즈 자료의 버전이나 내용이 다릅니다.")
            elif not path.startswith(FACULTY):
                require(not any(m in data for m in markers), "허용한 위치 밖에 비공개 과제 ZIP이 있습니다.")
            if path.startswith(SOURCE + "web/.next/static/chunks/app/student/") and name.endswith(".js"):
                if "요청이 많아 임시본 처리가 지연됐습니다.".encode() in data:
                    counts["student_bundle"] = True
            files[path] = (digest, bool(mode & 0o111))
            yield path, mode, data


def _tree(files, prefix):
    return {n.removeprefix(prefix): value for n, value in files.items() if n.startswith(prefix)}


def _signature(app):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--deep", app], env=env,
                   check=True, timeout=120, capture_output=True)
    meta = subprocess.run(["/usr/bin/codesign", "--display", "--verbose=4", app], env=env,
                          check=True, timeout=30, capture_output=True).stderr.splitlines()
    require(b"Signature=adhoc" in meta and ("Identifier=" + IDENTITY).encode() in meta,
            "내부 시연용 앱의 서명을 확인하세요.")
    records.verify(app)


def _profile(plist):
    for profile in (WORKBOOK, QUIZ, COMPACT):
        if (plist["CFBundleShortVersionString"], plist["CFBundleVersion"], plist["CFBundleIdentifier"],
            plist["CFBundleExecutable"], plist["LSMinimumSystemVersion"]) == (
                profile.version, profile.build, IDENTITY, "AutogradePython", "15.0"):
            return profile
    raise ValueError("Mac 1.11.0 빌드 12, 1.12.0 빌드 13 또는 1.13.0 빌드 14를 선택하세요.")


def _room(hashes, profile):
    require(RES + "Room/workbook_room.py" in hashes and RES + "entry.py" in hashes,
            "수업 묶음 실행 코드가 없습니다.")
    if profile.quiz:
        require(hashes.get(CATALOG) == CATALOG_PIN and
                all(hashes.get(RES + "Room/" + name) not in (None, sha(b""))
                    for name in ("quiz_room.py", "quiz-desk.html")), "퀴즈 수업 자료 또는 전환 창이 없습니다.")


def verify(app, servers, book):
    app = fs._physical(app)
    require(app.name == payload.APP and app.is_dir() and not app.stat().st_mode & 0o7022, "앱 원본 폴더를 지정하세요.")
    plist = plistlib.loads(fs._read(fs._physical(app / "Contents/Info.plist"), 64 << 10)[0])
    profile = _profile(plist)
    shared, lab = _servers(fs._physical(servers), profile)
    kit, faculty, markers = _book(fs._physical(book))
    files, counts = {}, dict(directories=0, student_bundle=False)
    original, canonical, native = payload._fingerprints(_scan(app, files, markers, counts, profile), records.RECORDS)
    require(payload._pin(native) == payload._TARGETS, "검토한 네이티브 프로그램 목록과 다릅니다.")
    require(payload._pin(_tree(files, RES + "Engine/")) == ENGINE, "내장 Python 또는 프록시가 다릅니다.")
    web = _tree(files, SOURCE + "web/node_modules/")
    if profile == COMPACT:
        from scripts.bicycle_compact_mac import check_resources, verify_modules
        verify_modules(web)
        check_resources(app)
    else:
        require(payload._pin(web) == MODULES, "웹 의존성이 다릅니다.")
    require(counts["student_bundle"] and SOURCE + "web/.next/BUILD_ID" in files,
            "학생용 임시본 재시도 화면을 포함한 Next.js 빌드가 필요합니다.")
    hashes = {n: pair[0] for n, pair in files.items()}
    require(_tree(hashes, FACULTY) == faculty, "교수자 자료가 원본과 다릅니다.")
    require(hashes.get(RES + "Open-workbook.html") == SHORTCUT, "세 문제 묶기 바로가기를 확인하세요.")
    require(_tree(hashes, RES + "Room/Samples/student/") == {"Autograde-Student-Bicycle.zip": BICYCLE},
            "학생용 샘플 폴더가 다릅니다.")
    _room(hashes, profile)
    require(_shared(hashes, SOURCE, profile) == shared and hashes[SOURCE + LAB] == lab, "기관판의 실습실 파일이 다릅니다.")
    build = json.loads(fs._read(fs._physical(app / (RES + "Build.json")), 64 << 10)[0])
    require(build["server"] == profile.edition and build["trial"] is True and build["production_approved"] is False
            and build["architecture"] == "arm64" and build["minimum_macos"] == "15.0"
            and build["shared_source_sha256"] == profile.shared and build["faculty_sha256"] == kit
            and build["workbook_sha256"] == faculty["Workbook-instructor.zip"]
            and build["lab_sha256"] == lab and build["student_sha256"] == BICYCLE
            and build["grader_sha256"] == hashes[RES + "Grader.pyz"] == GRADER
            and build["classroom_tour_sha256"] == hashes[RES + "Python-Class.html"] == faculty["classroom.html"],
            "내장 시연 기록의 기관판 또는 자료가 다릅니다.")
    trusted = next((item for item in payload.RELEASES if item.version == profile.version), None)
    if trusted:
        require((trusted.build, trusted.server) == (profile.build, profile.edition) and
                (original, canonical, len(files), counts["directories"]) ==
                (trusted.original, trusted.payload, trusted.files, trusted.directories),
                "기준이 확정된 Mac 앱과 다릅니다.")
    _signature(app)
    return dict(version=profile.version, build=profile.build, server=profile.edition, signature="ad-hoc", trial=True,
                production_approved=False, pinned=bool(trusted), files=len(files), directories=counts["directories"],
                original=original, payload=canonical, native_files=len(native), shared_files=len(shared),
                shared_source_sha256=profile.shared, faculty_files=len(faculty), faculty_sha256=kit,
                workbook_sha256=faculty["Workbook-instructor.zip"], reviewed_editions=["standard", "google"],
                student_retry_bundle=True, book_index_sha256=BOOK, shortcut_sha256=SHORTCUT)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for key in ("app", "server", "book"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.app, args.server, args.book), sort_keys=True, indent=2))
    except (ValueError, OSError, KeyError, TypeError, BadZipFile, tarfile.TarError, plistlib.InvalidFileException,
            subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"검사 중단 · {reason}\n")
