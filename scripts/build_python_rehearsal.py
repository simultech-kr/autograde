"""Build the instructor-only local Python rehearsal from the pinned evaluation kit.

The original classroom, student assets and deployment checksums stay intact.
Read only the approved teacher archive. Never import code from that archive.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import build_python_handoff as handoff
    from scripts import inspect_teaching_runtime as teaching
finally:
    sys.path.pop(0)

RELEASE = "R10.49.11"
BUNDLE = "Autograde-Python-Rehearsal-Instructor-Only.zip"
FOLDER = HERE / "faculty_tryout"
FACULTY = HERE.parent / "src/autograde/workshops/faculty"
EXAMPLE = "Autograde-Instructor-Python.zip"
delivery = teaching.portal.delivery
require = teaching.portal.require


def _pin(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode()


def _script(*, guided=False):
    def read(folder, name):
        return (folder / name).read_text(encoding="utf-8")

    batch = read(FACULTY, "studio_runner.js")
    single, mark, _ = batch.partition("async function simulate(")
    require(mark and single.count("function runBatch(") == 1, "Python 실행기 구성을 확인하세요.")
    single = single.replace("function runBatch(", "function runOneInput(")
    checks, mark, _ = read(FACULTY, "author_assessment.js").partition("async function newHandout(")
    require(mark and "function checkTests(" in checks, "과제 검사 구성을 확인하세요.")
    # The earlier faculty ZIPs have byte-pinned practice pages. Include the
    # new teaching hints only in the guided edition, before computing CSP.
    rehearsal, markers = re.subn(
        r"^  // @@BEGIN_GUIDE@@\n(.*?)^  // @@END_GUIDE@@\n",
        r"\1" if guided else "", read(FOLDER, "rehearsal.js"), flags=re.M | re.S)
    require(markers == 2 and "@@" not in rehearsal, "실습 안내 영역을 확인하세요.")
    return "\n".join(('"use strict";', '(()=>{', single, read(FACULTY, "case_runner.js"),
                      "const readLesson=(()=>{", read(FACULTY, "author_archive.js"),
                      read(FACULTY, "author_read.js"), checks, read(FOLDER, "rehearsal_reader.js"),
                      "return readLesson;})();", read(FOLDER, "rehearsal_score.js"),
                      rehearsal, "})();"))


def _lessons(page):
    # Only a JSON literal in a byte-pinned source. Do not use a JS interpreter.
    lines = [line for line in page.decode().splitlines() if line.startswith("const lessons=")]
    require(len(lines) == 1 and lines[0].endswith(";"), "편집기의 과제 목록을 확인하세요.")
    lessons = json.loads(lines[0][len("const lessons="):-1])
    require(len(lessons) == len({lesson["key"] for lesson in lessons}) == 12, "기본 과제 수가 다릅니다.")
    for lesson in lessons:
        lesson["description"] = lesson.pop("task")
    bike, = (lesson for lesson in lessons if lesson["key"] == "bicycle")
    seed = (FACULTY.parent / "python_bicycle/instructor/partial.py").read_text(encoding="utf-8")
    require(seed.count("blocks = extra_minutes // 10") == 1, "시연용 요금 계산 코드를 확인하세요.")
    bike["initial"] = seed
    bike["revision"] = seed.replace("blocks = extra_minutes // 10", "blocks = (extra_minutes + 9) // 10")
    return lessons


def render(editor, example, *, featured=None, guided=False):
    teaching._page(editor, "runtime")
    runtime = teaching.portal.block(editor, "runtime")
    data = {key: runtime[key] for key in ("worker", "bridge", "assets", "notices", "version", "pyodide")}
    data.update(lessons=_lessons(editor), decimal=b64encode(example).decode("ascii"))
    if featured is not None:
        # The packaged assignment and the photographed cohort use different rubrics.
        # Preserve the original lesson, including its starter and both teaching snippets.
        bike, = (item for item in data["lessons"] if item["key"] == "bicycle")
        require(featured["title"] == bike["title"] and featured["tests"][:5] == bike["tests"]
                and len(featured["tests"]) == 7 and sum(test["weight"] for test in featured["tests"]) == 120
                and all(test["public"] is False and not test.get("practice") for test in featured["tests"][5:]),
                "시연 과제의 공개 범위와 채점 기준을 확인하세요.")
        data["featured"] = dict(description=featured["description"], tests=featured["tests"])
    bridge = data["bridge"].removeprefix("<script>").removesuffix("</script>")
    script = _script(guided=guided)
    style = (FOLDER / "rehearsal.css").read_text(encoding="utf-8")
    page = (FOLDER / "rehearsal.html").read_text(encoding="utf-8")
    require("</script" not in script.lower() and "</style" not in style.lower(), "화면의 인라인 코드를 확인하세요.")
    for name, value in (("BRIDGE_HASH", _pin(bridge)), ("JS_HASH", _pin(script)), ("CSS_HASH", _pin(style)),
                        ("CSS", style), ("JS", script)):
        marker = f"@@{name}@@"
        require(page.count(marker) == 1, "리허설 화면 구성을 확인하세요.")
        page = page.replace(marker, value)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    before, after = page.split("@@DATA@@")
    result = before.encode() + payload.replace("<", r"\u003c").encode() + after.encode()
    teaching._page(result, "runtime")
    return result


def build(folder):
    verified = teaching._read(folder.absolute(), "teaching", RELEASE)
    with ZipFile(BytesIO(verified)) as archive:
        require(sorted(archive.namelist()) == sorted(handoff.TEACHER_FILES), "교수자 원본 구성을 확인하세요.")
        files = {name: archive.read(name) for name in handoff.TEACHER_FILES}
    files["examples.html"] = files.pop("START.html")
    files["START.html"] = render(files["MAKE-LESSON.html"], files[EXAMPLE])
    files["README.md"] = (HERE.parent / "docs/operations/python-rehearsal.md").read_bytes()
    files["SHA256SUMS"] = handoff.checksums(files)
    result = {"instructor-only/" + key: data for key, data in files.items()}
    result[BUNDLE] = delivery._pack_preview(files)
    result["SHA256SUMS"] = handoff.checksums(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--classroom", type=Path, required=True, help="R10.49.11 evaluation folder")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    try:
        root = (args.output or args.check).absolute()
        require(not root.resolve().is_relative_to(args.classroom.resolve()), "출력은 원본 전달 폴더 밖에 지정하세요.")
        files = build(args.classroom)
        if args.output:
            require(not os.path.lexists(root) and root.parent.resolve(strict=True) == root.parent,
                    "기존 파일과 연결 경로를 피하고 새 출력 폴더를 지정하세요.")
            with TemporaryDirectory(dir=root.parent) as tmp:
                stage = Path(tmp) / "trial"
                delivery._publish_tree(stage, files)
                require(not os.path.lexists(root), "새 폴더를 지정하세요.")
                stage.rename(root)
        delivery._check_tree(root, files)
        print(json.dumps(dict(based_on=RELEASE, sha256=sha256(files[BUNDLE]).hexdigest(),
                              bytes=len(files[BUNDLE]), instructor_only=True, official_grades=False)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
