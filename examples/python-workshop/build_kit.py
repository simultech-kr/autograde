"""Assemble the private instructor ZIP without installing or executing the supplied wheel."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from autograde.python_workshop import build_workshop


SERVER_FILES = (
    "scripts/author-python.command",
    "scripts/teach-python.command",
    "scripts/python_demo_console.py",
    "scripts/python_demo_console.html",
    "scripts/ide/demo-macos-seat.mjs",
    "scripts/demo-python.command",
    "scripts/prepare-python-demo.command",
    "scripts/demo_python_class.py",
    "runtime/fixed-stdio/Dockerfile",
)
LESSON = "autograde/workshops/python_bicycle/"
LESSON_FILES = (
    "starter/README.md", "starter/main.py", "instructor/tests.json",
    "instructor/negative.py", "instructor/partial.py", "instructor/solution.py",
)


def read_wheel(path):
    match = re.fullmatch(r"(school_autograde-[0-9][a-zA-Z0-9_.+!]+)-py3-none-any\.whl", path.name)
    if not match:
        raise ValueError("school_autograde 서버 wheel 파일을 지정하세요.")
    data = path.read_bytes()
    metadata = match[1] + ".dist-info/"
    assets = {LESSON + name for name in LESSON_FILES} | {
        "autograde/workshops/faculty/editor.html", "autograde/workshops/faculty/author_assessment.js",
        "autograde/workshops/faculty/author_archive.js", "autograde/workshops/faculty/author_read.js",
        "autograde/workshops/faculty/author_draft.js",
        "autograde/workshops/faculty/faculty_student_export.js", "autograde/workshops/faculty/faculty_studio.js",
        "autograde/workshops/faculty/faculty_studio.html", "autograde/workshops/faculty/faculty_studio.css",
        "autograde/workshops/faculty/studio_notices.json", "autograde/workshops/faculty/studio_runner.js",
        "autograde/workshops/faculty/case_runner.js",
        "autograde/workshops/faculty/score_notice.js",
        "autograde/workshops/faculty/bulk_cases.css", "autograde/workshops/faculty/bulk_cases.html",
        "autograde/workshops/faculty/bulk_cases.js",
        "autograde/workshops/semester/check.html", "autograde/workshops/semester/check.css",
        "autograde/workshops/semester/check.js", "autograde/workshops/semester/worker.js",
        "autograde/workshops/semester/reconcile.js", "autograde/workshops/semester/zip.js",
        "autograde/web_tokens.css", "autograde/instructor_seat.js", "autograde/maintenance_notice.js",
        "autograde/workshops/python_lessons.json",
        "autograde/workshops/python_semester.json", "autograde/workshops/python_cafe.json",
        "autograde/workshops/python_score_catalog.json"}
    modules = {p.relative_to(ROOT / "src").as_posix() for p in (ROOT / "src/autograde").glob("*.py")}
    required = assets | modules | {metadata + "METADATA", metadata + "WHEEL", metadata + "RECORD"}
    allowed = assets | {metadata + name for name in (
        "METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt")}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        if not required <= names or len(names) != len(archive.infolist()):
            raise ValueError("서버 wheel에 필수 모듈이나 수업 자료가 누락되었거나 중복된 경로가 있습니다.")
        for entry in archive.infolist():
            name = entry.filename
            module = re.fullmatch(r"autograde/[a-zA-Z0-9_]+\.py", name) and (ROOT / "src" / name).is_file()
            if (name not in allowed and not module) or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("서버 wheel에 배포 대상 외 파일이나 링크가 있습니다.")
        for name in assets | modules:
            if archive.read(name) != (ROOT / "src" / name).read_bytes():
                raise ValueError("수업 자료 또는 서버 모듈과 wheel의 버전이 다릅니다. 현재 소스로 wheel을 다시 빌드하세요.")
        return data, {name: archive.read(LESSON + name) for name in LESSON_FILES}


def check_zip(content, expected):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sorted(archive.namelist()) != sorted(expected) or any(
            archive.read(name) != data for name, data in expected.items()
        ):
            raise ValueError("학생용 파일과 교수자 채점 자료 구성을 확인하세요.")


def kit_instructions(*, offline=False):
    """Keep links navigable after extraction on a machine without the source repository."""
    guide = (ROOT / "docs/operations/python-class-demo.md").read_text(encoding="utf-8")
    # The standalone bicycle kit has no multi-lesson launcher or repository docs.
    _, bicycle = guide.split("<!-- bicycle-kit-start -->", 1)
    guide = guide.splitlines()[0] + "\n\n" + bicycle.lstrip()
    intro, rest = guide.split("## 다른 Mac에서 최초 준비하기", 1)
    troubleshooting = rest.split("## 문제를 구분하는 방법", 1)[1].split("## 반복 검증", 1)[0]
    step = ("1~2번을 따라 웹은 [Start.command](../../../Start.command), "
            "IDE는 [Start-IDE.command](../../../Start-IDE.command)를 여세요." if offline else "4번을 먼저 진행하세요.")
    text = (f"새 Mac에서는 [처음 시작하기](../../../START-HERE.txt)의 {step}\n\n"
            + intro + "## 문제를 구분하는 방법" + troubleshooting)
    text = text.replace("../../examples/python-workshop/README.md", "../../../class-preview.html")
    text = text.replace("../../src/autograde/workshops/python_bicycle/instructor/", "../../../instructor/")
    text = text.replace("[정산 기준과 내려받는 파일](../architecture/semester-assignment-results.md)",
                        "최신 제출을 기준으로 보면 채점 대기 중인 점수는 비어 있다. "
                        "정산 범위를 바꾼 뒤에는 같은 화면에서 CSV와 ZIP을 다시 받는다.")
    text = text.replace("[이전 실행 종료 확인과 원래 접수 복구](../testing/python-recovery.md)를 따른다.",
                        "격리 채점 엔진이 정상이고 이전 작업이 끝난 경우에만 **답안·복구 확인**을 연다. "
                        "이전 작업 중지를 확인한 뒤 **이 접수로 채점 복구**를 한 번 누른다. "
                        "이전 실행 상태가 불분명하면 재실행하지 않는다.")
    text = text.replace("운영 전환 시 [격리 채점 안내](isolated-instructor-authoring.md)를 따라 별도 데이터 경로와 승인 이미지를 준비한다.",
                        "운영 수업은 기관 운영자에게 별도 설치를 요청한다.")
    return text.encode("utf-8")


def teaching_notes(name):
    text = (ROOT / "docs/testing" / name).read_text(encoding="utf-8")
    if name == "python-instructor-evaluation.md":
        # The bicycle kit ships only this exercise, without the semester tools or repository.
        _, exercise = text.split("<!-- bicycle-evaluation-start -->", 1)
        exercise, _ = exercise.split("<!-- bicycle-evaluation-end -->", 1)
        return ("# 자전거 대여료 과제 수업 점검\n\n"
                "[시연 수업](../operations/python-class-demo.md)을 준비하고 모의 학생으로 진행합니다. "
                "학생에게는 [학생용 ZIP](../../../student/starter.zip)만 전달하세요.\n\n"
                + exercise.strip().replace("### ", "## ") + "\n").encode("utf-8")
    text = text.split("## 반복 시험", 1)[0]
    text = text.replace("../../src/autograde/workshops/python_bicycle/instructor/", "../../../instructor/")
    return text.encode("utf-8")


def assemble(wheel, output, *, offline_macos_arm64=None):
    wheel_data, assets = read_wheel(wheel)
    workshop = build_workshop()
    check_zip(workshop["starter"], {name: assets["starter/" + name] for name in ("main.py", "README.md")})
    check_zip(workshop["grading"], {
        "solution/main.py": assets["instructor/solution.py"],
        "negative/main.py": assets["instructor/negative.py"],
        "tests.json": assets["instructor/tests.json"],
    })
    guide = (HERE / "START-HERE.txt").read_text(encoding="utf-8").replace("{{SERVER_WHEEL}}", wheel.name)
    members = {
        "START-HERE.txt": guide.encode("utf-8"),
        "class-preview.html": (HERE / "class-preview.html").read_bytes(),
        "student/starter.zip": workshop["starter"],
        "instructor/grading-private.zip": workshop["grading"],
        "instructor/assignment.json": (json.dumps(workshop["document"], ensure_ascii=False, indent=2) + "\n").encode(),
        "instructor/partial.py": assets["instructor/partial.py"],
        "instructor/solution.py": assets["instructor/solution.py"],
        "server/" + wheel.name: wheel_data,
        "server/docs/operations/python-class-demo.md": kit_instructions(offline=offline_macos_arm64 is not None),
        "server/docs/testing/python-feedback.md": teaching_notes("python-feedback.md"),
        "server/docs/testing/python-instructor-evaluation.md": teaching_notes("python-instructor-evaluation.md"),
        **{"server/" + name: (ROOT / name).read_bytes() for name in SERVER_FILES},
    }
    extra = {}
    if offline_macos_arm64 is not None:
        sys.path.insert(0, str(HERE))
        from offline_kit import payload
        extra, config = payload(offline_macos_arm64)
        script = "server/scripts/prepare-python-demo.command"
        if members[script].count(b"\nOFFLINE = None\n") != 1:
            raise ValueError("오프라인 설치기 버전을 확인하세요.")
        members[script] = members[script].replace(b"\nOFFLINE = None\n", b"\nOFFLINE = " + config + b"\n")
        members.update({"server/" + name: data for name, data in extra.items()})
        for name in ("Start.command", "Start-IDE.command"):
            members[name] = (HERE / name).read_bytes()
        members["START-HERE.txt"] = (HERE / "OFFLINE.txt").read_bytes()
    # A fresh install and a repeat launch must use one coherent kit. This is
    # a consistency check, not a replacement for authenticating the ZIP.
    hashes = {name: hashlib.sha256(members["server/" + name]).hexdigest()
              for name in (*SERVER_FILES, wheel.name, *extra)}
    members["server/KIT-SHA256.json"] = (json.dumps(hashes, sort_keys=True, indent=2) + "\n").encode()
    # Only these named files can enter the kit. Never walk build or demo state.
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        temporary = Path(folder) / "kit.zip"
        with zipfile.ZipFile(temporary, "x") as archive:
            for name, data in sorted(members.items()):
                entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                mode = 0o700 if name.endswith(".command") else 0o600
                entry.external_attr = (stat.S_IFREG | mode) << 16
                if name.startswith("server/offline/"):
                    archive.writestr(entry, data, compress_type=zipfile.ZIP_STORED)
                else:
                    archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        temporary.chmod(0o600)
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        os.link(temporary, output)  # Publish the complete archive without replacing any existing output.
    return digest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Python 입문 수업 교수자 전용 키트를 만듭니다.")
    parser.add_argument("--wheel", type=Path, required=True, help="검토한 서버 wheel 파일")
    parser.add_argument("--output", type=Path, required=True, help="새 교수자 ZIP 경로")
    parser.add_argument("--offline-macos-arm64", type=Path, help="검토한 wheels 폴더와 image-arm64.tar가 있는 경로")
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".zip":
        parser.error("출력 파일 이름은 .zip으로 끝나야 합니다.")
    try:
        digest = assemble(args.wheel, args.output, offline_macos_arm64=args.offline_macos_arm64)
    except FileExistsError:
        parser.error("이미 존재하는 파일입니다. 새 출력 경로를 지정하세요.")
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(f"{digest}  {args.output}")
    print("교수자 전용 키트입니다. 학생에게는 student/starter.zip만 전달하세요.")


if __name__ == "__main__":
    main()
