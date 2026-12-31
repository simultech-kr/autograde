"""Build the R10.49.29 professor demonstration from a verified R10.49.28.2 ZIP.

Only the walkthrough is changed. Keep the original rehearsal, student
exercise, grading package, editor and browser notices byte-for-byte.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom_receiving as receiving, build_professor_workshop as previous
from scripts import build_python_acceptance as pack, build_python_professor_demo as demo
from scripts import prepare_offline_classroom as local
from scripts.build_cohort_portable import _manifest, _replace
from scripts.institution_packages import digest, require

RELEASE = "R10.49.29"
NAME = f"Autograde-Python-Professor-{RELEASE}.zip"
INSTRUCTOR = "lab/" + demo.LESSON
PIN = (49272316, "1bd03571c3ba36970d86c3e63494e3d57e5fead029ee4b02291960184b23589d")


def home(raw, answers):
    page = _replace(raw.decode(), previous.RELEASE, RELEASE + " · 실습 도구 " + previous.RELEASE)
    page = _replace(
        page, '<section class="own"',
        '<noscript><p role="alert">버튼을 사용할 수 없습니다. JavaScript를 허용한 Chrome에서 이 파일을 다시 여세요.</p></noscript>\n'
        '<p id="privacy"><b>화면을 공유하기 전에</b> · 교수자 전용 PC에서 시연하세요. '
        '모의 수업과 과제 편집기는 풀이와 비공개 자료를 포함하며 정답이 자동으로 가려지지 않습니다. '
        '학생에게는 수령 링크 또는 학생용 연습 ZIP만 보내세요.</p>\n<section class="own"')
    page = previous.section(
        page, '<a class="btn emph" href="' + INSTRUCTOR, '<div class="result"><b>시연 단계를',
        '<button id="instructor" class="btn emph" aria-haspopup="dialog">교수자용 과제 ZIP 받기 ↓</button>\n')
    controls, approval = previous.asset("solution-review.html").split('<dialog ')
    page = previous.section(page, '<p class="sub">수령 링크에서', '<div><div id="predictions"', controls)
    page = _replace(page, "</main>", "</main>\n<dialog " + approval)
    script = previous.block(page, "script").split("const attempts=", 1)[0]
    script = _replace(script, "function tab(index) {", "function tab(index) {\n  cover();")
    policy = _replace(previous.asset("solution-review.js"), "@@INSTRUCTOR@@", INSTRUCTOR)
    # The professor ZIP is private. Embedded examples keep instructor code
    # out of normal page text/search and avoid loose .py files for handouts.
    require(len(answers) == 3 and all(value and value.isascii() for value in answers),
            "자전거 과제 시연용 답안 세 개를 확인하세요.")
    examples = json.dumps([b64encode(value).decode("ascii") for value in answers])
    script += _replace(policy, "@@ATTEMPTS@@", examples)
    page = previous.replace_block(page, "script", script)
    css = previous.block(page, "style") + previous.asset("solution-review.css")
    page = previous.replace_block(page, "style", css)
    return page.encode()


def assemble(source):
    raw = local.local(source, 55 << 20)
    require((len(raw), digest(raw)) == receiving.AUTHOR_PIN, "교수자용 R10.49.28.2 원본을 확인하세요.")
    with ZipFile(BytesIO(raw)) as z:
        files = {name: z.read(name) for name in z.namelist()}
    answers = [files.pop(f"instructor-only/attempt-{i}/main.py") for i in (1, 2, 3)]
    files["START.html"] = home(files["START.html"], answers)
    links = re.findall(r'(?:href|src)="([^"]+)"', files["START.html"].decode())
    require(links and all(path in files for path in links) and digest(files[INSTRUCTOR]) == demo.PRIVATE,
            "시작 화면의 링크와 과제 ZIP을 확인하세요.")
    del files["SHA256SUMS"]
    files["SHA256SUMS"] = _manifest(files)
    return files


def build(source, output, *, check=False):
    files = assemble(source)
    raw = pack._archive(files)
    require((len(raw), digest(raw)) == PIN, "교수자용 ZIP이 검토한 파일과 다릅니다.")
    release = {NAME: raw, "README.md": previous.asset("solution-review.md").encode()}
    release.update({"professor/" + name: data for name, data in files.items()})
    release["SHA256SUMS"] = _manifest(release)
    previous.publish(output, release, check)
    return dict(release=RELEASE, name=NAME, size=len(raw), sha256=digest(raw),
                signed=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="교수자 전용 폴더")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.output, check=args.check)))
    except (OSError, ValueError, local.Stop) as exc:
        parser.exit(1, f"교수자 시연 준비 중단 · {exc}\n")
