"""Repackage an authenticated R10.34 rehearsal with the offline faculty editor."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import build_portal_delivery as delivery
    import portal_labs
    import python_faculty_lesson
finally:
    sys.path.pop(0)

BASE = "R10.34"
VERSION = "R10.34.1"
NAME = f"Autograde-Python-Demo-{VERSION}.zip"
LAB = "student/Autograde-Python-Lab.zip"
TEACHING = "Autograde-Python-Teaching.html"
EDITOR = "509c3ecf324fb343c73fd1974d0c211ee8bbad67b4b42fc78395536da724827c"


def _editor(path: Path | None) -> bytes:
    page = python_faculty_lesson.render() if path is None else delivery._read(path.absolute(), 1 << 20)
    if sha256(page).hexdigest() != EDITOR:
        raise ValueError("R10.34.1 편집기와 내용이 다릅니다. --reviewed-editor로 검토한 "
                         "R10.34.1 또는 R10.35 원본 ZIP의 MAKE-LESSON.html을 지정하세요.")
    return page


def build(teacher: Path, output: Path, *, reviewed_editor: Path | None = None):
    pins = delivery.RELEASES[BASE]
    name, size, _ = pins["instructor"]
    output = output.absolute()
    if teacher.name != name:
        raise ValueError("검토한 R10.34 교수자 시연 ZIP을 선택하세요.")
    if output.name != NAME or output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError(f"기존 폴더에 새 {NAME} 파일을 지정하세요.")
    raw = delivery._read(teacher.absolute(), size)
    delivery._entry("instructor", raw, BASE)
    with ZipFile(BytesIO(raw)) as archive:
        paths = delivery.PREVIEWS[BASE]
        if len(archive.namelist()) != len(paths) or set(archive.namelist()) != paths:
            raise ValueError("원본 ZIP의 파일 구성이 다릅니다.")
        files = {key: archive.read(key) for key in paths}
    delivery._entry("student", files[LAB], BASE)
    files["MAKE-LESSON.html"] = _editor(reviewed_editor)

    with TemporaryDirectory(dir=output.parent) as stage:
        workspace = Path(stage)
        teaching, student = workspace / TEACHING, workspace / Path(LAB).name
        teaching.write_bytes(files[TEACHING])
        student.write_bytes(files[LAB])
        files[TEACHING], files[LAB] = portal_labs.build(teaching, student)
        student_entry = delivery._entry("student", files[LAB], VERSION)
        files["START-HERE.html"] = (HERE / "python_web_demo.html").read_text(encoding="utf-8").encode()
        if b'href="MAKE-LESSON.html"' not in files["START-HERE.html"]:
            raise ValueError("과제 편집기 링크를 확인하세요.")
        target = workspace / NAME
        with ZipFile(target, "x") as archive:
            for name, body in sorted(files.items()):
                item = ZipInfo(name, date_time=(2026, 12, 16, 0, 0, 0))
                item.create_system = 3
                item.external_attr = 0o100644 << 16
                archive.writestr(item, body, compress_type=ZIP_DEFLATED, compresslevel=9)
        target.chmod(0o600)
        entry = delivery._entry("instructor", target.read_bytes(), VERSION)
        os.link(target, output)
    return {"release": VERSION, "bytes": entry["size"], "sha256": entry["sha256"],
            "files": len(files), "student_sha256": student_entry["sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="교수자용 오프라인 시연 ZIP 만들기", allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reviewed-editor", type=Path,
                        help="검토한 R10.34.1 또는 R10.35 교수자 ZIP에서 추출한 MAKE-LESSON.html")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.output, reviewed_editor=args.reviewed_editor)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
