"""Build a public-only bicycle lab from the reviewed R10.28 teacher and browser ZIPs."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples/python-workshop/semester")]

from autograde import python_lab_browser as lab
from autograde.python_lab_export import practice_lesson
from browser_notices import extra_notices, verify_runtime

TEACHER_SHA256 = "976802b4d0a62bc9c0879ac768bc430ba383ab2a168aea87d5d0e8892d585d5a"
STARTER_SHA256 = "39343428f66e9cf09731628acece9f7f066cc339db141e4ff597c768eda4902c"
# Independent allowlist over exactly the fields a student is allowed to receive.
LESSON_SHA256 = "3bef73994af37ba9a34a5d6bf94ba518383838a6d3e6e0ab3e24a66d106e1aaf"


def public_lesson(teacher: Path) -> dict:
    """Use only the authenticated student starter and three explicitly public examples."""
    if teacher.is_symlink() or not teacher.is_file():
        raise ValueError("검토된 교수자 ZIP 원본을 지정하세요.")
    with teacher.open("rb") as source:
        raw = source.read((64 << 20) + 1)
    if sha256(raw).hexdigest() != TEACHER_SHA256:
        raise ValueError("교수자 ZIP 검증값이 다릅니다.")
    with ZipFile(BytesIO(raw)) as archive:
        assignment = json.loads(archive.read("instructor/assignment.json"))
        bundle = archive.read("student/starter.zip")
    if sha256(bundle).hexdigest() != STARTER_SHA256:
        raise ValueError("학생 시작 파일이 변경되었습니다.")
    with ZipFile(BytesIO(bundle)) as starter:
        task = starter.read("README.md").decode().strip()
        code = starter.read("main.py").decode()
    examples = [test for test in assignment["tests"]
                if test.get("public") is True and test.get("practice") is True]
    lesson = practice_lesson(assignment["title"], task, code, examples)
    canonical = json.dumps(lesson, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if task != assignment["description"] or sha256(canonical).hexdigest() != LESSON_SHA256:
        raise ValueError("학생용 과제 설명·시작 코드·공개 예제를 확인하세요.")
    return lesson


def _reviewed_runtime(page: bytes) -> dict:
    # Discard every template lesson before constructing the student package.
    suffix = page.split(lab._SUFFIX, 1)[1].split(b"</script>", 1)[0]
    data = json.loads(b'{"worker":' + suffix)
    verify_runtime(data)
    data["notices"].extend(extra_notices())
    verify_runtime(data)
    return data


def runtime(template: Path) -> dict:
    """Return reviewed Python assets, worker and notices for the matching teacher page."""
    return _reviewed_runtime(lab.read_template(template, packaged=True))


def build_handout(teacher: Path, template: Path) -> bytes:
    lesson = public_lesson(teacher)
    page = lab.read_template(template, packaged=True)
    payload = _reviewed_runtime(page)
    # Keep the page scripts, CSP and styles byte-identical. Replace the JSON
    # tail to include the five extra source notices, then use the server's
    # one-lesson serializer for the only entry in the ZIP.
    packed = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c").encode()
    start = page.index(lab._SUFFIX)
    end = page.index(b"</script>", start)
    amended = page[:start] + b"," + packed[1:] + page[end:]
    return lab._render_zip(amended, lesson)


def build_course_handout(template: Path) -> bytes:
    """Use the same public fields as the reviewed handout with today's guarded editor."""
    from autograde.python_workshop import build_workshop

    data = build_workshop()
    doc = data['document']
    with ZipFile(BytesIO(data["starter"])) as public:
        code = public.read('main.py').decode('utf-8')
    lesson = practice_lesson(doc["title"], doc["description"], code,
                             [t for t in doc['tests'] if t.get('public') is True and t.get('practice') is True])
    canonical = json.dumps(lesson, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if sha256(canonical).hexdigest() != LESSON_SHA256:
        raise ValueError("공개 문제와 시작 코드 또는 공개 예제 검토가 필요합니다.")
    return lab._render_zip(lab.read_template(template, packaged=True), lesson, course=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--teacher", type=Path)
    mode.add_argument("--course", action="store_true")
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    handout = build_course_handout(args.template) if args.course else build_handout(args.teacher, args.template)
    with args.output.open("xb") as target:
        target.write(handout)
    print(sha256(handout).hexdigest(), args.output)
