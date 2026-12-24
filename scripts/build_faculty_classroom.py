"""One instructor-only workshop with the classroom check and the matching web trial."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

if __package__:
    from . import build_portal_field as field, render_faculty_capacity as capacity
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_portal_field as field
    import render_faculty_capacity as capacity

delivery = field.delivery
RELEASE = "R10.39"
FIELD = f"Autograde-Field-{RELEASE}.html"
OUTPUT = f"Autograde-Python-Classroom-{RELEASE}.zip"


def welcome(page: bytes) -> bytes:
    text = page.decode("utf-8")
    # No extra script, style, or external link. Keep the existing CSP pins.
    changes = (
        ("Python 입문 · 교수자 시연 R10.39", "Python 입문 · 교수자 실습 R10.39"),
        ('<a href="#flow">수업 화면</a>', f'<a href="{FIELD}">실습실 점검</a>'),
        ('<small>R10.38 모의 수업 화면</small>',
         '<small>R10.38 모의 수업 화면</small>' +
         f'<a class="btn" href="{FIELD}">이 PC에서 Python 점검</a>'),
        ("이전 버전 시험 기록 · R10.38", "웹 제출 시험 · R10.39"),
        ("R10.38 시험 서버에서", "R10.39 시험 서버에서"),
    )
    for old, new in changes:
        if text.count(old) != 1:
            raise ValueError("교수자 시작 화면의 버전과 메뉴를 확인하세요.")
        text = text.replace(old, new)
    return text.encode()


def contents(teacher: Path, report: Path) -> dict[str, bytes]:
    raw = delivery._read(teacher.absolute(), delivery.RELEASES[RELEASE]["instructor"][1])
    delivery._entry("instructor", raw, RELEASE)
    record = delivery._read(report.absolute(), 32768)
    if sha256(record).hexdigest() != capacity.SEMESTER_REPORT:
        raise ValueError("이 버전에서 측정한 웹 제출 시험 기록이 필요합니다.")
    table = capacity.render(record)
    with ZipFile(BytesIO(raw)) as source:
        if sorted(source.namelist()) != sorted(delivery.PREVIEWS[RELEASE]):
            raise ValueError("교수자 파일 목록을 확인하세요.")
        files = {name: source.read(name) for name in source.namelist()}
    lab = files["student/" + field.LAB[0]]
    delivery._entry("student", lab, RELEASE)
    files[FIELD] = field.render(lab)
    files["START-HERE.html"] = welcome(files["START-HERE.html"])
    files["web-class.html"] = table
    return files


def build(teacher: Path, report: Path, *, output: Path | None = None, check: Path | None = None):
    if (output is None) == (check is None) or (output is not None and output.name != OUTPUT):
        raise ValueError(f"새 교수자 실습 ZIP의 파일명은 {OUTPUT}입니다.")
    files = contents(teacher, report)
    data = delivery._pack_preview(files)
    if check is not None:
        if delivery._read(check.absolute(), len(data)) != data:
            raise ValueError("다시 만든 교수자 실습 ZIP과 일치하지 않습니다.")
    else:
        capacity._publish(output.absolute(), data)
    return dict(name=OUTPUT, bytes=len(data), sha256=sha256(data).hexdigest(), files=len(files),
                field_sha256=sha256(files[FIELD]).hexdigest(), web_sha256=sha256(files["web-class.html"]).hexdigest(),
                release=RELEASE, instructor_only=True, publisher_signed=False, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="교수자용 5분 시연과 실습실 점검 파일을 한 번에 준비합니다.")
    parser.add_argument("--teacher", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--check", type=Path)
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (OSError, ValueError) as error:
        parser.error(str(error))
