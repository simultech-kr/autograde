"""Compose a course pack in the reviewed offline faculty exercise chooser."""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import sha256
from pathlib import Path
import json
import os
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "src")]

from scripts.bicycle_workshop_inputs import _members
from scripts.score_workshop import build as faculty
from scripts.score_workbook.student_build import shell

ORIGINAL = "36243aa7b482ee47c3784e85c40f2a3ad2f97a75befd360923408161e207f22b"


def once(source, old, new):
    if not old or source.count(old) != 1:
        raise ValueError("교수자 시연 원본을 확인하세요.")
    return source.replace(old, new)


def _hash(text):
    return b64encode(sha256(text.encode()).digest()).decode()


def render(payload):
    if sha256(faculty.render(payload).encode()).hexdigest() != ORIGINAL:
        raise ValueError("검토된 교수자용 연습 환경이 필요합니다.")
    public = shell(payload)
    if public["tail"] != payload["tail"]:
        raise ValueError("학생용 실행 환경을 확인하세요.")
    rows = []
    for row in payload["rows"]:
        files = _members(b64decode(row["starter"], validate=True), "main.py", "README.md")
        lesson, = json.loads(row["studentJson"])
        if files["main.py"] != lesson["starter"].encode() or len(lesson["cases"]) != 3:
            raise ValueError("학생 실습과 시작 파일의 내용이 다릅니다.")
        rows.append(dict(row, publicReadme=files["README.md"].decode()))
    page = faculty.render(dict(payload, rows=rows, workbook=dict(before=public["before"], footer=public["footer"])))
    page = once(page, '<button id="export" class="primary">수업용 파일 받기 <span aria-hidden="true">↓</span></button>',
                '<div class="actions"><button id="export">현재 문제 받기 ↓</button>'
                '<button id="workbook" class="primary" aria-haspopup="dialog">수업 묶음 만들기</button></div>')
    page = once(page, '<script id="workshopData"', (HERE / "faculty.html").read_text(encoding="utf-8") +
                '<script id="workshopData"')
    for tag, suffix in (("style", "css"), ("script", "js")):
        original = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        addition = (HERE / ("faculty." + suffix)).read_text(encoding="utf-8")
        if f"</{tag}" in addition.lower():
            raise ValueError("잘못된 인라인 코드입니다.")
        if tag == "style":
            new = original + "\n" + addition
        else:
            new = once(original, '  const status = $("downloadStatus");',
                       '  for (const el of all("#pack-html,#pack-starter,#pack-instructor")) '
                       'el.disabled = waiting || !packRows().length;\n  const status = $("downloadStatus");')
            new = once(new, "function busy(value) {", 'function busy(value) {\n  $("workbook").disabled = value;')
            new = once(new, 'choose("count");', addition + '\nchoose("count");')
        page = once(page, f"<{tag}>{original}</{tag}>", f"<{tag}>{new}</{tag}>")
        # Chrome also applies the opening document's CSP to a blob: preview.
        # Authorize just the static student assets. No arbitrary inline code.
        part = public["before" if tag == "style" else "footer"]
        student = part.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        page = once(page, "sha256-" + _hash(original),
                    "sha256-" + _hash(new) + "' 'sha256-" + _hash(student))
    return page.encode()


def build(lab, output):
    if output.suffix != ".html" or output.absolute().parent != output.parent.resolve(strict=True):
        raise ValueError("새 HTML 파일의 실제 경로가 필요합니다.")
    data = render(faculty.collect(lab))
    with open(output, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.lab, args.output))
