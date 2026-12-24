"""Package the four reviewed sources without copying any session or executing student code."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from autograde.assignment_admin import _archive_files, _assignment_export, _document
from autograde.assignment_documents import starter_readme


HERE = Path(__file__).resolve().parent
LESSONS = ("01-studio", "02-signal", "03-route", "04-votes")
TEACHER_ZIP = "Python-Lessons-Teacher.zip"


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def lesson_zip(name):
    if name not in LESSONS:
        raise ValueError("등록된 실습 이름을 선택하세요.")
    root = HERE / name
    problem = (root / "README.md").read_text(encoding="utf-8").strip()
    title = problem.splitlines()[0].removeprefix("# ")
    config = json.loads((root / "tests.json").read_text(encoding="utf-8"))
    document = _document(dict(language="python", mode="direct", platform="linux",
                              title=title, description=problem, tests=config["tests"],
                              negative_score=config["negative_score"]))
    # Normalize line endings on Windows and package only named, reviewed files.
    sources = {role: (root / f"{role}.py").read_text(encoding="utf-8").encode("utf-8")
               for role in ("starter", "solution", "negative")}
    grading = {"tests.json": encode({key: document[key] for key in ("tests", "negative_score")}),
               "solution/main.py": sources["solution"], "negative/main.py": sources["negative"]}
    # The portal uses this metadata only to identify the web draft format.
    # Each import gets a new draft ID, course, schedule and validation history.
    info = dict(origin="web", assignment_id=None, draft_id=f"draft_python_{name}", unavailable={})
    archive = _archive_files({
        "download-info.json": encode(info),
        "document.json": encode(document),
        "starter.zip": _archive_files({"main.py": sources["starter"],
                                       "README.md": starter_readme(document).encode("utf-8")}),
        "grading.zip": _archive_files(grading),
        "solution.zip": _archive_files({"main.py": sources["solution"]}),
        "negative.zip": _archive_files({"main.py": sources["negative"]}),
    })
    _assignment_export(archive)  # Validate the exact bytes using the portal importer.
    return archive


def build(output):
    members = {f"{name}-all.zip": lesson_zip(name) for name in LESSONS}
    members["README.md"] = (HERE / "README.md").read_text(encoding="utf-8").encode("utf-8")
    contents = {**members, TEACHER_ZIP: _archive_files(members)}
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    for name, data in contents.items():
        with (output / name).open("xb") as stream:
            stream.write(data)
    return output / TEACHER_ZIP


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="교수자 전용 Python 기초 실습 자료 4개를 만듭니다.")
    parser.add_argument("--output", type=Path, required=True, help="새 출력 폴더")
    options = parser.parse_args()
    try:
        package = build(options.output)
    except FileExistsError:
        parser.error("기존 폴더를 덮어쓰지 않습니다. 새 출력 폴더를 지정하세요.")
    print(f"{package}  SHA-256 {hashlib.sha256(package.read_bytes()).hexdigest()}")
    print("정답과 비공개 테스트가 들어 있습니다. 교수자만 보관하세요.")
