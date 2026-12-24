"""Build the offline, instructor-only Python exercise and its independently shareable lab."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import python_bicycle_handout as student

TEACHER = "Autograde-Python-Teaching.html"
PUBLIC = "Autograde-Python-Lab.html"
KIT = student.TEACHER_SHA256
LAB_DIGEST = "2912379ce3bba6a04cd9d5a811639d3aea78a45630e1fc1adc80ba11c59b506f"
FACULTY = "Autograde-Python-Teaching-R10.29.zip"
SOURCE = HERE.parent / "src/autograde/workshops/python_bicycle/instructor"


def _digest(data):
    return sha256(data).hexdigest()


def _script_hash(source):
    if "\r" in source:
        raise ValueError("Use normalized line endings")
    return "'sha256-" + b64encode(sha256(source.encode()).digest()).decode() + "'"


def _exercise(teacher):
    if teacher.is_symlink() or not teacher.is_file() or teacher.stat().st_size > 60 << 20:
        raise ValueError("확인된 교수자용 ZIP을 지정하세요.")
    data = teacher.read_bytes()
    if _digest(data) != KIT:
        raise ValueError("R10.28 교수자용 ZIP의 SHA-256을 확인하세요.")
    with ZipFile(BytesIO(data)) as archive:
        tests = json.loads(archive.read("instructor/assignment.json"))["tests"]
        code = {key: archive.read(f"instructor/{key}.py").decode() for key in ("partial", "solution")}
    if (tests != json.loads((SOURCE / "tests.json").read_bytes())["tests"]
            or any(value != (SOURCE / f"{key}.py").read_text(encoding="utf-8") for key, value in code.items())
            or len(tests) != 5 or sum(t["weight"] for t in tests) != 100):
        raise ValueError("교수자 과제와 채점 기준이 일치하지 않습니다.")
    return {**code, "tests": tests}


def render(teacher: Path, template: Path):
    exercise = _exercise(teacher)
    handout = student.build_handout(teacher, template)
    with ZipFile(BytesIO(handout)) as archive:
        if archive.namelist() != [PUBLIC]:
            raise ValueError("공개 실습 파일 구성을 확인하세요.")
        page = archive.read(PUBLIC)
    # Reuse one public copy of the runtime. Only the student HTML, never the
    # enclosing teacher file, is made available through the handout button.
    prefix = b'<script type="application/json" id="data">'
    if _digest(page) != LAB_DIGEST or page.count(prefix) != 1:
        raise ValueError("학생용 실습 데이터를 확인하세요.")
    config = json.loads(page.split(prefix)[1].split(b"</script>", 1)[0])
    lesson, = config["lessons"]
    sample = [(case["input"], case["output"]) for case in lesson["cases"]]
    if sample != [(t["input"], t["output"]) for t in exercise["tests"] if t["public"]]:
        raise ValueError("공개 예제와 채점 기준이 일치하지 않습니다.")
    bridge = config["bridge"]
    if not bridge.startswith("<script>") or not bridge.endswith("</script>"):
        raise ValueError("실행 프레임을 확인하세요.")
    text = lambda name: (HERE / "python_live" / name).read_text(encoding="utf-8")
    app, css = text("teaching.js"), text("teaching.css")
    policy = ("default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; "
              "frame-src 'self'; worker-src blob:; "
              f"script-src {_script_hash(app)} {_script_hash(bridge[8:-9])} 'wasm-unsafe-eval'; "
              f"style-src {_script_hash(css)}")
    # Only encode data, never interpolate code or test strings into executable JS.
    payload = json.dumps({**exercise, "lab": b64encode(page).decode("ascii")},
                         ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    html = text("shell.html")
    for key, value in (("POLICY", escape(policy, quote=True)), ("CSS", css), ("JS", app), ("DATA", payload)):
        marker = "@@" + key + "@@"
        if html.count(marker) != 1:
            raise ValueError(f"잘못된 템플릿 위치 {key}")
        html = html.replace(marker, value)
    return html.encode(), page, handout


def _faculty_zip(html):
    buffer = BytesIO()
    guide = (HERE / "python_live/START-HERE.txt").read_text(encoding="utf-8").encode()
    with ZipFile(buffer, "w") as archive:
        for path, content in (("START-HERE.txt", guide), (TEACHER, html)):
            info = ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content, compress_type=ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


def build(teacher, template, output):
    if output.exists() or output.is_symlink() or output.parent.resolve(strict=True) != output.parent.absolute():
        raise ValueError("새 출력 폴더를 지정하세요.")
    html, page, handout = render(teacher, template)
    files = {TEACHER: html, FACULTY: _faculty_zip(html),
             "student/" + PUBLIC: page, "student/Autograde-Python-Lab.zip": handout}
    digests = {key: _digest(value) for key, value in files.items()}
    with TemporaryDirectory(dir=output.parent) as stage:
        root = Path(stage) / "release"
        (root / "student").mkdir(parents=True)
        for path, raw in files.items():
            (root / path).write_bytes(raw)
        (root / "SHA256SUMS").write_bytes("".join(f"{d}  {p}\n" for p, d in digests.items()).encode())
        output.mkdir(mode=0o700)
        root.replace(output)
    return digests


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", required=True, type=Path)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.teacher, args.template, args.output), ensure_ascii=False))
