"""Reproduce the private instructor folder and ten separate student practice labs."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

from autograde import python_semester as course
from autograde.assignment_admin import _archive_files, _assignment_export
from autograde.assignment_documents import starter_readme
from autograde.python_lab_browser import _render_zip, read_template
from autograde.python_workshop import _lesson_document

ROOT = Path(__file__).resolve().parent
TEACHER_ZIP = "Autograde-Python-Semester-Teacher.zip"


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def verified_page(path):
    return read_template(Path(path), packaged=True)


def reviewed(name):
    material = course.lesson(name)
    folder = ROOT / name if name[:2] > "04" else ROOT.parent / "lessons" / name
    for key, value in material.items():
        text = (folder / key).read_text(encoding="utf-8")
        if encode(json.loads(text) if key == "tests.json" else text) != encode(value):
            raise ValueError(f"실습 원본과 서버 자료가 다릅니다. {name}/{key}")
    return material


def teacher_archive(name):
    material = reviewed(name)
    doc = _lesson_document(material)
    grading = {role + "/main.py": material[role + ".py"].encode() for role in ("solution", "negative")}
    grading["tests.json"] = encode({key: doc[key] for key in ("tests", "negative_score")})
    data = _archive_files({
        "download-info.json": encode(dict(origin="web", assignment_id=None, draft_id="draft_python_" + name, unavailable={})),
        "document.json": encode(doc),
        "starter.zip": _archive_files({"main.py": material["starter.py"].encode(),
                                       "README.md": starter_readme(doc).encode()}),
        "grading.zip": _archive_files(grading),
        **{role + ".zip": _archive_files({"main.py": grading[role + "/main.py"]}) for role in ("solution", "negative")},
    })
    _assignment_export(data)
    return data


def student_filename(name):
    return "Autograde-Python-" + name + ".zip"


def teacher_index():
    rows = []
    for name, topic in course.STEPS.items():
        material = reviewed(name)
        doc = _lesson_document(material)
        rows.append(dict(number=name[:2], name=name, topic=topic, title=doc["title"], description=doc["description"],
                         starter=material["starter.py"], cases=doc["tests"], negative_score=doc["negative_score"],
                         archive=name + "-all.zip", student="../student/" + student_filename(name)))
    html = (ROOT / "teacher.html").read_text(encoding="utf-8")
    for tag in ("style", "script"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.S)
        html = html.replace("@" + tag.upper() + "@", b64encode(sha256(block.encode()).digest()).decode())
    if html.count("@DATA@") != 1:
        raise ValueError("교수자 자료의 템플릿을 확인하세요.")
    contents = json.dumps(rows, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    safe = contents.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return html.replace("@DATA@", safe).encode()


def build(destination, template):
    page = verified_page(template)
    if os.path.lexists(destination):
        raise ValueError("기존 자료를 덮어쓰지 않습니다. 새 경로를 지정하세요.")
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".term-") as raw:
        root = Path(raw) / "delivery"
        root.mkdir(mode=0o700)
        for folder in ("instructor", "student"):
            (root / folder).mkdir(mode=0o700)
        items = {"instructor/START.html": teacher_index(), "README.md": (ROOT / "README.md").read_bytes()}
        for name in course.STEPS:
            items["instructor/" + name + "-all.zip"] = teacher_archive(name)
            items["student/" + student_filename(name)] = _render_zip(page, course.public_lab(name))
        items["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {key}\n"
                                      for key, data in sorted(items.items())).encode()
        items[TEACHER_ZIP] = _archive_files(items)
        for key, data in items.items():
            path = root / key
            with path.open("xb") as out:
                out.write(data)
            path.chmod(0o600)
        if os.path.lexists(destination):
            raise ValueError("출력 폴더가 이미 있습니다.")
        root.rename(destination)
    return sha256(items[TEACHER_ZIP]).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print("교수자 전용 · 정답 포함", TEACHER_ZIP, build(args.output, args.template))
