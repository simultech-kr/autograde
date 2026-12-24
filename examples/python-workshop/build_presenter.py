"""Package one verified, private set of teaching materials. Distribute the IDE ZIP separately."""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile
import zlib


HERE = Path(__file__).resolve().parent
IDE = "Autograde IDE.app.zip"
OFFLINE = "Autograde-Python-Offline-macOS-arm64.zip"
LESSON = "signed-sum-all.zip"
COURSE = "Python-Lessons-Teacher.zip"
# These self-contained pages can run scripts. The release manifest alone is
# insufficient: bind both to the independently reviewed public copies as well.
REVIEWED_PAGES = {
    "Python-Lesson.html": "bfe1c32278960b3a532ca9be97992ce48802ab1966c04d6b356195c454bc798f",
    "Autograde-Python-Classroom.html": "e8687b135fce8f1aa9acd85e93b5f53b0e7b32f6307830e2787756c8f634aac3",
}
# The five-tab tour includes the current Python-only editor and the two
# installed projection checks. Keep the four-tab recording reproducible.
TOUR_PAGES = {
    "Autograde-Python-Classroom.html": "5411b9a0fd0e17794b5c3a3f0315bf3a1c8ab501037032d3fe02d88143ca3c4f",
    "Python-Demo.html": "a7fa2ccfa81bad6bf348fd4593097b715a04719c75b60ee2ff3af6b91b9e4ae0",
}
# The assignment handoff is embedded in the six-tab guide. Its links are
# rehearsed using the new local kit. Older kits cannot open a selected task.
R89_PAGES = {
    **REVIEWED_PAGES, **TOUR_PAGES,
    "Python-Preview.html": "761efe24c2e24f20fcf91372c8233101cdadcb2769d320562c50b5654e9cc853",
    "Autograde-Python-Classroom.html": "a82b26b271b9ade3ca4f2b3354e034eedbeb7550eab4075ffba4afbf5731d739",
}
R89_OFFLINE_SHA256 = "ec9602d0522134ef1dc27b91e2184304291eb7ff50e28f0cfeadd50f0185af90"
# R9.0 reuses the reviewed R8.9 tour. Its separate public practice page
# goes only with the matching kit that can teach before the first submission.
PRACTICE = "Python-Practice.html"
R90_PRACTICE_SHA256 = "d71ea6c8e9638f0336d8dbda841b5a9912a1f7bbeec4a2988433b7bf13354bbc"
R90_OFFLINE_SHA256 = "23cbace8f3d688157a7f60e1f79de91297889cd3023bc27719db19977b6101fb"
# R9.1 pairs the eight-step R9.0 recording with the live per-test comparison.
R91_CLASSROOM_SHA256 = "782e6b21e1b013018ab0ff92fdbb11d52d4f09f873e2749b9bdfee1d2434becd"
R91_OFFLINE_SHA256 = "7f285318aefff3fd3df579cfcd6689b1f6dfdb56b852810c0058d355c5f31c9f"
R92_OFFLINE_SHA256 = "02ee5c620e615419cf50c903f1f55ba176a287d849cbcb265cb759b7b3e564b2"
# The lesson bank is live in R9.3. The receipt recording is from R9.2.
# Keep the rebuilt app and its CDHash checker together, even with a new manifest.
R93_OFFLINE_SHA256 = "5adc60b5b21ad4fa353649d1c3e997715e647372e273dfe9a6f3d1a43c95cc78"
# R9.5 reuses the reviewed receipt, Mac app and checker, but its server includes
# the selected submission's public feedback and source-line navigation.
R95_OFFLINE_SHA256 = "3efe417a6d4f19d2e08fc04e48b433b7b914de309228b448d44fca3f40fa9519"
FEEDBACK = "Autograde-Python-Feedback-R9.5.html"
FEEDBACK_SHA256 = "38cd750501806eab7f9e210725ac6c4211c57d4f43ae44004ae9211c1d0c3efe"
RECEIPT = "Autograde-Python-Receipt-R9.2.html"
R93_ASSETS = {
    RECEIPT: "cf060625c3fe27eaa2112304fc8570af65fd219d026b4930cd8bd74148a56539",
    IDE: "56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054",
    "Autograde-Mac-Check-0.5.34.zip": "fdd1666e8c3068afa6a108bb5703731d8fc8cbcc98a8ee45a96de446f0ea36c5",
}
# This handoff contains five fixed, reviewed exercises. A freshly generated release manifest
# cannot detect an accidental answer in a starter. Review both student files again on edits.
# SHA256(README.md + NUL + main.py) is independent of the ZIP compressor and timestamps.
REVIEWED_STARTERS = {
    LESSON: "0aff9ebb1c8176a8e74b06f4939c3b0f20f391f7df7bb5a752c3b0ae4eb07166",
    "01-studio-all.zip": "c163e22426017769ea4bdfaaf28afc2459b8646f6129edf48a72042c53c37aac",
    "02-signal-all.zip": "2523431540a0b13d0e92b4ba7821291497954014f7c0c568406c0aee4ec227a2",
    "03-route-all.zip": "3c5bcc88cacdf1ce8bc2ec3cc23015387f2369c04f70f22de784017bba363877",
    "04-votes-all.zip": "96a012ea168ad6856f2ad0157794ffeda8b81565689acd6d4ef5dc6dac1d6617",
}
COURSE_FILES = (set(REVIEWED_STARTERS) - {LESSON}) | {"README.md"}
SHOTS = ("example-mismatch.png", "example-match.png", "example-grades.png")
MIB = 1024 * 1024
KIT_FILES = {
    "START-HERE.txt", "Start.command", "Start-IDE.command", "class-preview.html",
    "student/starter.zip", "instructor/assignment.json", "instructor/grading-private.zip",
    "instructor/partial.py", "instructor/solution.py", "server/KIT-SHA256.json",
    "server/docs/operations/python-class-demo.md", "server/docs/testing/python-feedback.md",
    "server/docs/testing/python-instructor-evaluation.md", "server/runtime/fixed-stdio/Dockerfile",
    "server/offline/python-arm64.tar", "server/scripts/prepare-python-demo.command",
    "server/scripts/teach-python.command", "server/scripts/demo-python.command",
    "server/scripts/author-python.command", "server/scripts/demo_python_class.py",
    "server/scripts/python_demo_console.py", "server/scripts/python_demo_console.html",
    "server/scripts/ide/demo-macos-seat.mjs",
}
LESSON_FILES = {"document.json", "download-info.json", "grading.zip", "starter.zip",
                "solution.zip", "negative.zip"}
CHECK_FILES = {
    "mac-check/" + name for name in ("START-HERE.md", "SHA256SUMS", "ad-hoc-demo.cdhash",
                                     "check-macos-classroom.command", "check-macos-classroom.mjs",
                                     "check-ubuntu-classroom.mjs")
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stream_digest(stream):
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(MIB), b""):
        value.update(block)
    return value.hexdigest()


def read_source(root, name, limit, hashes=None):
    # All source paths come from this program. Never glob a release tree containing runtime state.
    path = root / name
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"배포 원본 파일을 확인하세요. {name}")
    with path.open("rb") as stream:
        if name == IDE:
            # The separate app is hundreds of MB. Verify it without duplicating it in memory.
            checksum = stream_digest(stream)
            data = None
        else:
            data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError(f"배포 원본 크기 제한을 초과했습니다. {name}")
            checksum = digest(data)
    if hashes is not None and hashes.get(name) != checksum:
        raise ValueError(f"SHA256SUMS와 배포 원본을 대조할 수 없습니다. {name}")
    return data


def read_manifest(root, expected):
    data = read_source(root, "SHA256SUMS", MIB)
    if expected is not None and digest(data) != expected:
        raise ValueError("SHA256SUMS 검사값을 다시 확인하세요.")
    hashes = {}
    for line in data.decode().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line)
        if not match or match[2] in hashes:
            raise ValueError("SHA256SUMS의 형식 또는 중복 항목을 확인하세요.")
        hashes[match[2]] = match[1]
    return hashes


def check_student_files(name, data):
    with zipfile.ZipFile(io.BytesIO(data)) as starter:
        entries = starter.infolist()
        if (len(entries) != 2 or {item.orig_filename for item in entries} != {"README.md", "main.py"}
                or starter.comment or any(
                    item.flag_bits & 1 or item.file_size > MIB or item.comment or item.extra
                    or item.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
                    for item in entries)):
            raise ValueError(f"학생용 starter.zip에는 README.md와 main.py만 넣어 주세요. {name}")
        readme, source = starter.read("README.md"), starter.read("main.py")
        if digest(readme + b"\0" + source) != REVIEWED_STARTERS[name]:
            raise ValueError(f"검토한 학생용 starter.zip과 다릅니다. 정답과 비공개 자료를 확인하세요. {name}")


def check_archive(name, data):
    # The presenter never extracts a payload or runs an installer. Reject unexpected members
    # (including Apple alias paths, nested sessions or links) before passing through the bytes.
    required = {OFFLINE: KIT_FILES, COURSE: COURSE_FILES}.get(name, CHECK_FILES)
    if name in REVIEWED_STARTERS:
        required = LESSON_FILES
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        limit = 192 if name == OFFLINE else 8
        if len(entries) > 128 or sum(entry.file_size for entry in entries) > limit * MIB:
            raise ValueError(f"압축 해제 크기 또는 항목 수를 확인하세요. {name}")
        names = set()
        for entry in entries:
            member = entry.filename
            mode = entry.external_attr >> 16
            if (entry.orig_filename != member or member in names or entry.flag_bits & 1
                    or entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                    or stat.S_IFMT(mode) not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)):
                raise ValueError(f"ZIP 항목 또는 파일 형식을 확인하세요. {name}")
            names.add(member)
            if member in required:
                if member.endswith(".command") and not mode & stat.S_IXUSR:
                    raise ValueError(f"실행 권한이 없습니다. {name}")
                if name == COURSE and member.endswith(".zip"):
                    check_archive(member, archive.read(entry))
                continue
            if name == OFFLINE and re.fullmatch(
                    r"server/(?:school_autograde-|offline/)[A-Za-z0-9_+.-]+\.whl", member):
                continue
            # ditto may add the parent folder and AppleDouble records for the six check files.
            if required is CHECK_FILES and (member == "mac-check/" or
                    member.startswith("mac-check/._") and member.replace("/._", "/", 1) in CHECK_FILES):
                continue
            raise ValueError(f"배포 범위 밖의 ZIP 항목이 있습니다. {name}")
        if (not required <= names or (name == OFFLINE and (
                sum(item.startswith("server/school_autograde-") for item in names) != 1
                or not any(item.startswith("server/offline/") and item.endswith(".whl") for item in names)))
                or archive.testzip() is not None):
            raise ValueError(f"ZIP 파일이 손상됐거나 필수 항목이 누락됐습니다. {name}")
        if name in REVIEWED_STARTERS:
            check_student_files(name, archive.read("starter.zip"))


def _teaching_guide(edition):
    """Keep shared steps in one template and omit text for all other editions."""
    template = (HERE / "presenter-teaching.html").read_text(encoding="utf-8")
    guide = re.sub(r"<!-- (R9\.[01235](?: R9\.[01235])*) -->\n(.*?)<!-- /\1 -->\n",
                   lambda section: section[2] if edition in section[1].split() else "", template, flags=re.S)
    guide = guide.replace("{{EDITION}}", edition)
    if "<!-- R9." in guide or "<!-- /R9." in guide or f"교수자 실습판 {edition}" not in guide:
        raise ValueError("교수자 실습판 안내서 버전을 확인하세요.")
    return guide


def assemble(release: Path, output: Path, *, manifest_sha256=None):
    version = release.name
    if release.is_symlink() or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", version):
        raise ValueError("배포 버전 번호가 이름인 실제 폴더를 선택하세요.")
    if output.suffix.lower() != ".zip" or os.path.lexists(output):
        raise ValueError("새 .zip 파일 경로를 지정하세요. 기존 파일은 변경하지 않습니다.")
    hashes = read_manifest(release, manifest_sha256)
    read_source(release, IDE, 2048 * MIB, hashes)
    check = f"Autograde-Mac-Check-{version}.zip"
    inputs = {"Python-Demo.html": 12, f"teacher/{OFFLINE}": 128, f"teacher/{LESSON}": 4,
              check: 4, **{f"qa/mac/{shot}": 6 for shot in SHOTS}}
    if f"teacher/{COURSE}" in hashes:
        inputs[f"teacher/{COURSE}"] = 4
    pages = hashes.keys() & REVIEWED_PAGES.keys()
    classroom = "Autograde-Python-Classroom.html"
    tour = hashes.get(classroom) == TOUR_PAGES[classroom]
    handoff = hashes.get(classroom) == R89_PAGES[classroom]
    practice = PRACTICE in hashes
    offline = hashes.get(f"teacher/{OFFLINE}")
    edition = None
    live_kits = {R91_OFFLINE_SHA256: "R9.1", R92_OFFLINE_SHA256: "R9.2",
                 R93_OFFLINE_SHA256: "R9.3", R95_OFFLINE_SHA256: "R9.5"}
    receipt_editions = {"R9.3", "R9.5"}
    if offline == R95_OFFLINE_SHA256:
        if hashes.get(FEEDBACK) != FEEDBACK_SHA256:
            raise ValueError("R9.5 교수자 실습판의 제출 피드백 시연을 확인하세요.")
        inputs[FEEDBACK] = 1
    elif FEEDBACK in hashes:
        raise ValueError("제출 피드백 시연은 R9.5 교수자 실습판에만 포함합니다.")
    if RECEIPT in hashes and live_kits.get(offline) not in receipt_editions:
        raise ValueError("접수와 채점 5장면 시연은 R9.3과 R9.5 교수자 실습판에만 포함합니다.")
    if hashes.get(classroom) == R91_CLASSROOM_SHA256 or offline in live_kits:
        if (hashes.get(classroom) != R91_CLASSROOM_SHA256 or offline not in live_kits
                or hashes.get(PRACTICE) != R90_PRACTICE_SHA256):
            raise ValueError("오프라인 키트와 검토한 8단계 시연, 연습 화면을 함께 확인하세요.")
        edition = live_kits[offline]
        if edition in receipt_editions:
            if check not in R93_ASSETS or any(hashes.get(name) != pin for name, pin in R93_ASSETS.items()):
                raise ValueError(f"{edition}에 맞는 접수 시연과 Mac IDE, 점검 도구를 함께 확인하세요.")
            inputs[RECEIPT] = 1
    elif practice or offline == R90_OFFLINE_SHA256:
        if not handoff or hashes.get(PRACTICE) != R90_PRACTICE_SHA256 or offline != R90_OFFLINE_SHA256:
            raise ValueError("R9.0 연습 화면과 오프라인 키트, 검토한 R8.9 과제 공유 시연을 함께 확인하세요.")
        edition = "R9.0"
    if edition:
        if f"teacher/{COURSE}" not in hashes:
            raise ValueError(f"{edition} 시연에 필요한 Python-Lessons-Teacher.zip을 확인하세요.")
        inputs[PRACTICE] = 4
    if not handoff and offline == R89_OFFLINE_SHA256:
        raise ValueError("R8.9 오프라인 키트는 검토한 과제 공유 시연과 함께 배포하세요.")
    if pages:
        if pages != REVIEWED_PAGES.keys():
            raise ValueError("수업 설명 예제와 합성 수업 보고서를 SHA256SUMS에 함께 등록하세요.")
        if manifest_sha256 is None:
            raise ValueError("수업 설명 예제를 포함하려면 별도로 받은 --manifest-sha256 검사값을 지정하세요.")
        if edition in live_kits.values():
            approved = {**R89_PAGES, classroom: R91_CLASSROOM_SHA256}
        elif handoff:
            if not practice and offline != R89_OFFLINE_SHA256:
                raise ValueError("과제 공유와 학생 로그인을 지원하는 R8.9 오프라인 키트를 확인하세요.")
            approved = R89_PAGES
        else:
            approved = {**REVIEWED_PAGES, **TOUR_PAGES} if tour else REVIEWED_PAGES
        for name, reviewed in approved.items():
            if hashes.get(name) != reviewed:
                raise ValueError(f"검토한 수업 시연 화면과 다릅니다. {name}")
            inputs.setdefault(name, 4)
    files = {Path(name).name: read_source(release, name, size * MIB, hashes) for name, size in inputs.items()}
    for name in (check, OFFLINE, LESSON):
        check_archive(name, files[name])
    if COURSE in files:
        check_archive(COURSE, files[COURSE])
    demo = files["Python-Demo.html"]
    if (demo.count(b"<article ") != 9 or b"default-src 'none'" not in demo or version.encode() not in demo
            or any(not files[shot].startswith(b"\x89PNG\r\n\x1a\n")
                   or b"data:image/png;base64," + base64.b64encode(files[shot]) not in demo for shot in SHOTS)):
        raise ValueError("9단계 시연 화면과 해당 버전의 IDE 사진을 함께 확인하세요.")
    guide = _teaching_guide(edition) if edition else (HERE / "presenter.html").read_text(encoding="utf-8")
    if COURSE not in files:
        guide = re.sub(r"<!-- lessons -->.*?<!-- /lessons -->", "", guide, flags=re.S)
    if not pages:
        guide = re.sub(r"<!-- classroom -->.*?<!-- /classroom -->\n?", "", guide, flags=re.S)
    elif not practice and (tour or handoff):
        style, end, cards = (HERE / "presenter-tour.html").read_text(encoding="utf-8").partition("</style>")
        if handoff:
            cards = (HERE / "presenter-tour-r89.html").read_text(encoding="utf-8")
        heading, anchor, _ = guide.partition('<a class="start" href="Python-Demo.html">')
        _, marker, instructions = guide.partition("<!-- /classroom -->")
        if not (end and marker and anchor and "</head>" in heading and "실제 채점 준비" in instructions):
            raise ValueError("교수자 시연 안내서의 시작 메뉴와 채점 준비 안내를 확인하세요.")
        guide = heading.replace("</head>", style + end + "\n</head>", 1) + cards + instructions
    files["START-HERE.html"] = guide.replace("{{VERSION}}", version).replace("{{IDE_SHA256}}", hashes[IDE]).encode()
    files["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    output.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        candidate = Path(temp) / "presenter.zip"
        with zipfile.ZipFile(candidate, "x") as archive:
            for name, data in sorted(files.items()):
                entry = zipfile.ZipInfo(f"Autograde-Python-{version}/{name}")
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | 0o600) << 16
                archive.writestr(entry, data, compress_type=zipfile.ZIP_STORED if name.endswith(".zip")
                                 else zipfile.ZIP_DEFLATED)
        candidate.chmod(0o600)
        with candidate.open("rb") as stream:
            checksum = stream_digest(stream)
        os.link(candidate, output)  # Never overwrite an earlier handoff, even if another run just published it.
    return checksum, hashes[IDE]


def main(argv=None):
    cli = argparse.ArgumentParser(description="교수자 시연 자료와 오프라인 키트를 한 ZIP으로 묶습니다.")
    cli.add_argument("--release", type=Path, required=True, help="검토한 시연판 폴더 (예: build/python-class-demo/0.5.34)")
    cli.add_argument("--manifest-sha256", help="별도 경로로 받은 SHA256SUMS 파일의 SHA-256")
    cli.add_argument("--output", type=Path, required=True, help="기존 파일이 없는 새 ZIP 경로")
    args = cli.parse_args(argv)
    try:
        checksum, ide_hash = assemble(args.release, args.output, manifest_sha256=args.manifest_sha256)
    except (OSError, ValueError, zipfile.BadZipFile, zlib.error) as error:
        cli.error(str(error))
    print(f"{checksum}  {args.output}")
    print(f"{ide_hash}  {args.release / IDE}")
    print("교수자에게만 위 두 파일을 전달하세요. 시연 자료 ZIP 안의 START-HERE.html에서 시작합니다.")


if __name__ == "__main__":
    main()
