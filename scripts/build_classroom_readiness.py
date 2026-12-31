"""Assemble the detached R10.49.24 pre-class tools. No installation or report is included."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_guarded_acceptance, build_python_acceptance, check_classroom_readiness as checker

ROOT = Path(__file__).resolve().parents[1]
NAME = "Autograde-Classroom-Readiness-R10.49.24.zip"
PROBE = "check_classroom_readiness.py"
REHEARSE = "Autograde-Rehearse.pyz"
PINS = {
    PROBE: "515b047d7cf326ba539d0bbd60122d73eef83078016b61031f38659c2270fc8a",
    REHEARSE: "8affbbc45f1f348c95f82459ff4b503490f5dde5ae683b52049f8fce17cebb63",
}


def _read(path, limit):
    if (path.resolve(strict=True) != path or not path.is_file()
            or path.stat().st_nlink != 1 or path.stat().st_size > limit):
        raise ValueError("입력 자료의 형식과 경로를 확인하세요.")
    return path.read_bytes()


def render():
    # Exercise the same interface as the installed CLI, using no report from disk.
    healthy_python = checker._row("python", "grading", "ok")
    preview = []
    for area, checks in checker.LABELS.items():
        for key in checks:
            if area == "https" and key in ("instructor_portal", "student_portal"):
                code, detail = checker._asset("css_http_404", True)
                preview.append(checker._row(area, key, code, detail=detail))
            elif area == "python":
                preview.append(healthy_python)
            else:
                preview.append(checker._row(area, key, "ok"))
    config = dict(schema=checker.SCHEMA, areas=checker.AREAS, groups=checker.LABELS,
                  actions=checker.ACTIONS, grade=healthy_python["label"][len(checker.LABELS["python"]["grading"]):],
                  preview=dict(schema=checker.SCHEMA, checked_at="2000-01-01T00:00:00Z",
                               production_approved=False, python_requested=True, ok=False, checks=preview))
    page = _read(ROOT / "scripts/classroom_readiness.html", 64 << 10).decode("utf-8")
    data = json.dumps(config, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = page.replace("@@CONFIG@@", data)
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        page = page.replace(f"@@{tag.upper()}@@", b64encode(sha256(block.encode()).digest()).decode())
    if "@@" in page:
        raise ValueError("점검 화면에 연결되지 않은 내용이 있습니다.")
    return page.encode()


def files():
    entries = {PROBE: _read(ROOT / "scripts" / PROBE, 64 << 10), REHEARSE: build_guarded_acceptance.payload()}
    for name, data in entries.items():
        if sha256(data).hexdigest() != PINS[name]:
            raise ValueError(f"실제 시험을 통과한 도구를 확인하세요. {name}")
    entries["START.html"] = render()
    entries["README.md"] = _read(ROOT / "docs/operations/classroom-readiness-1049-24.md", 32 << 10)
    entries["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                     for name, data in sorted(entries.items())).encode()
    return entries


def build(path, *, check=False):
    path = Path(path).absolute()
    if path.name != NAME or path.parent.resolve(strict=True) != path.parent:
        raise ValueError("새 폴더와 지정된 ZIP 이름을 사용하세요.")
    data = build_python_acceptance._archive(files())
    if check:
        if _read(path, 2 << 20) != data:
            raise ValueError("배포본이 원본과 일치하지 않습니다.")
    else:
        with path.open("xb") as stream:
            stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(build(args.output, check=args.check))
