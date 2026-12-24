"""Build the private, launchable four-topic classroom and its public browser lab."""
from __future__ import annotations

import argparse
import hashlib
from html import escape
import io
import json
import os
from pathlib import Path
import runpy
import stat
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
NAME = "Autograde-Python-Class"
PAGE = "Autograde-Python-Lab.html"
TOPICS = ("02-signal", "01-studio", "03-route", "04-votes")


def _entry(path, data, archive):
    info = ZipInfo(f"{NAME}/{path}")
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | (0o700 if path.endswith(".command") else 0o600)) << 16
    method = ZIP_STORED if path.startswith("teacher/server/offline/") else ZIP_DEFLATED
    archive.writestr(info, data, compress_type=method, compresslevel=6)


def _checked_lessons(build_workshop):
    # Refuse a classroom whose checked-out student materials and packaged
    # grading bank have drifted apart. Only the outputs of exercises() go to
    # the public HTML. Grading assets remain on the instructor side.
    lessons = runpy.run_path(str(HERE / "exercises.py"))["exercises"]()
    if tuple(lesson["id"] for lesson in lessons) != TOPICS:
        raise ValueError("실습실의 주제와 채점 실행 파일 구성을 확인하세요.")
    for lesson in lessons:
        preset = build_workshop("python-" + lesson["id"])
        document = preset["document"]
        with ZipFile(io.BytesIO(preset["starter"])) as starter:
            source = starter.read("main.py").decode()
        examples = [(c["input"], c["output"]) for c in document["tests"] if c["public"] and c.get("practice")]
        if (lesson["title"] != document["title"] or lesson["starter"] != source
                or examples != [(c["input"], c["output"]) for c in lesson["cases"][1:]]):
            raise ValueError(f"{lesson['id']} 브라우저 연습과 수업용 파일이 일치하지 않습니다.")
    return lessons


def _guide(lessons, *, release="R10.12"):
    cards = []
    for lesson in lessons:
        key = lesson["id"]
        cards.append(
            f'<li><a href="student/{PAGE}#{key}" target="_blank" rel="noopener noreferrer">'
            f'<span class="topic">{escape(lesson["topic"])}</span>'
            f'<strong>{escape(lesson["title"])} <span aria-hidden="true">↗</span></strong>'
            f'<code>teacher/{key}.command</code></a></li>'
        )
    template = (HERE / "class.html").read_text(encoding="utf-8")
    if template.count("@@CARDS@@") != 1:
        raise ValueError("교수자 안내 화면을 확인하세요.")
    if release in ("R10.9", "R10.12"):
        marker = "<details>\n<summary>직접 출제한 과제 하나만 학생에게 보내기"
        if template.count(marker) != 1:
            raise ValueError("직접 출제 안내 위치를 확인하세요.")
        example = (HERE / "class-authoring.html").read_text(encoding="utf-8")
        if release == "R10.12":
            quick = (HERE / "class-quick-start.html").read_text(encoding="utf-8")
            example = quick + "\n" + example.replace(
                "직접 출제해 보기 · 두 정수의 합과 테스트 표", "빈 초안에서 직접 작성하기 · 코드와 테스트 표")
        template = template.replace(marker, example + "\n" + marker)
    elif release != "R10.7":
        raise ValueError("교수자 안내 버전을 확인하세요.")
    return template.replace("@@CARDS@@", "\n".join(cards)).encode()


def build(directory: Path, *, wheel: Path, offline: Path, cache: Path) -> Path:
    kit = runpy.run_path(str(HERE.parent / "build_kit.py"))
    lessons = _checked_lessons(kit["build_workshop"])
    launcher = (HERE / "Grade.command.in").read_text(encoding="utf-8")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / (NAME + ".zip")
    with tempfile.TemporaryDirectory(dir=directory) as folder:
        stage = Path(folder)
        classroom = stage / "server.zip"
        kit["assemble"](wheel, classroom, offline_macos_arm64=offline)
        runtime = runpy.run_path(str(HERE / "runtime.py"))["runtime_payload"](cache)
        student = runpy.run_path(str(HERE / "build_lab.py"))["render"](runtime, lessons)
        from autograde.python_lab_browser import LabUnavailable, validate_template
        try:
            validate_template(student)
        except LabUnavailable as error:
            raise ValueError("학생 실습실이 서버에서 승인한 버전과 다릅니다. 배포 파일을 확인하세요.") from error
        output = stage / target.name
        with ZipFile(output, "x") as bundle, ZipFile(classroom) as server:
            _entry("START.html", _guide(lessons), bundle)
            _entry("student/" + PAGE, student, bundle)
            for lesson in lessons:
                key = lesson["id"]
                topic = key.split("-")[1]
                # Do not interpolate course descriptions or code into shell scripts.
                script = launcher.replace("@@TOPIC@@", topic).replace("@@TITLE@@", key)
                _entry(f"teacher/{key}.command", script.encode(), bundle)
            # Only the executable payload of the original Mac kit is needed.
            # Exclude its unrelated teacher answers, starter and bicycle guide.
            manifest = "server/KIT-SHA256.json"
            document = server.read(manifest)
            _entry("teacher/" + manifest, document, bundle)
            for name, sha in sorted(json.loads(document).items()):
                entry = "server/" + name
                content = server.read(entry)
                if hashlib.sha256(content).hexdigest() != sha:
                    raise ValueError("시연 서버 구성 파일이 일치하지 않습니다.")
                _entry("teacher/" + entry, content, bundle)
        # Check actual nested wheels, grader archive, and the embedded browser
        # payload before making the file visible. This step is offline.
        sys.path.insert(0, str(HERE.parents[2] / "scripts"))
        try:
            from python_class_review import check_teacher
            with ZipFile(output) as candidate:
                check_teacher(candidate, cache)
        finally:
            sys.path.pop(0)
        output.chmod(0o600)
        os.link(output, target)
    return target


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--wheel", required=True, type=Path)
    args.add_argument("--offline-macos-arm64", required=True, type=Path)
    args.add_argument("--cache", required=True, type=Path)
    args.add_argument("--out", required=True, type=Path)
    opts = args.parse_args()
    try:
        path = build(opts.out, wheel=opts.wheel, offline=opts.offline_macos_arm64, cache=opts.cache)
    except FileExistsError:
        args.error("기존 교수자 ZIP을 보존했습니다. 새 출력 폴더를 지정하세요.")
    except (ValueError, OSError) as exc:
        args.error(str(exc))
    print(hashlib.sha256(path.read_bytes()).hexdigest(), path)
