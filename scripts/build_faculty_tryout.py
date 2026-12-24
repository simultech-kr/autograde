"""Build an offline hands-on introduction from one reviewed public exercise."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import build_portal_field as field
finally:
    sys.path.pop(0)

# Allow only the synthetic R10.41 installation rehearsal. Never scan course
# folders or embed arbitrary screenshots, user files or authenticated pages.
EXERCISE = "f5e9b0fa52058d525b8ecb5505729bae9c70bbab8ae79ca603f5c4437041fc09"
SHOTS = {
    "READY": ("faculty/readiness.png", "5ee986f661345b4b920abf98317efc847a6d4d35a8fd019068ed7e7b6961ddcb"),
    "SETUP": ("browser-ready.png", "2ba4ba67c29aabd04b97d4e37ed832b6f2c8f1bbe2bc7f46130a6dae8650fe53"),
    "HINT": ("hint.png", "4e04f0fa55d5bf652188ff39f57023e42a2efdc8c519014bd357e27ed3e961e1"),
    "CHECK": ("faculty/original-best.png", "dca55ce11ee6d2161ad213098060b0cb9288521209cef34414205a186e5071c6"),
}


def reviewed(path, limit, expected):
    data = field.delivery._read(path, limit)
    if sha256(data).hexdigest() != expected:
        raise ValueError("사전 확인한 모의 수업 원본이 필요합니다.")
    return data


def render(evidence: Path) -> bytes:
    page = reviewed(evidence / "practice.html", 24 << 20, EXERCISE)
    block = page.partition(b'<script type="application/json" id="data">')[2].partition(b'</script>')[0]
    data = json.loads(block)
    exercise, = data.pop("lessons")
    data["cases"] = exercise["cases"]
    if len(data["notices"]) != 14 or [c["input"].strip() for c in data["cases"]] != ["30", "50", "31"]:
        raise ValueError("실습 자료의 공개 예제와 고지를 확인하세요.")
    runner = field._text(field.RUNNER)
    if sha256(runner.encode()).hexdigest() != field.RUNNER_HASH:
        raise ValueError("공개 실습용 실행기를 확인하세요.")
    folder = HERE / "faculty_tryout"
    code = '\n'.join(['"use strict";', runner, field._text(folder / "lesson.js")])
    style = field._text(folder / "lesson.css")
    policy = ("default-src 'none'; form-action 'none'; connect-src 'none'; base-uri 'none'; "
              "img-src data:; style-src " + field._pin(style) + "; script-src " + field._pin(code)
              + " " + field._pin(data["bridge"][8:-9]) + " 'wasm-unsafe-eval'; frame-src 'self'; worker-src blob:")
    body = field._text(folder / "lesson.html")
    slots = {key: "data:image/png;base64," + b64encode(reviewed(evidence / name, 2 << 20, pin)).decode("ascii")
             for key, (name, pin) in SHOTS.items()}
    slots.update(CSP=policy, CSS=style, SCRIPT=code, RUNTIME=field._json(data))
    for key, value in slots.items():
        tag = "@@" + key + "@@"
        if body.count(tag) != 1:
            raise ValueError("실습 화면 구성을 확인하세요.")
        body = body.replace(tag, value)
    return body.encode()


def build(evidence, output):
    if output.suffix != ".html" or output.exists() or output.is_symlink():
        raise ValueError("새 HTML 경로가 필요합니다.")
    raw = render(evidence.absolute())
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(raw)
    return dict(sha256=sha256(raw).hexdigest(), bytes=len(raw), release="R10.41", examples=3,
                synthetic=True, offline=True, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Python 교수자용 실습 파일 만들기", allow_abbrev=False)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.evidence, args.output)))
    except (OSError, ValueError):
        parser.error("R10.41 모의 수업 자료와 새 출력 경로를 확인하세요.")
