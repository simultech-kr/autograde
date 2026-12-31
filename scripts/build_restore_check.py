"""Build or verify one self-contained offline instructor comparison page."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.qa_files import _cli_path, _read, _require

UI = ROOT / "scripts/restore_check"
SEMESTER = ROOT / "src/autograde/workshops/semester"
READERS = {
    "zip.js": "e43eca3cf928eacccf6ddb0a1a6f40b5a0f4855c935c5ca1f79a0fee53df7b37",
    "reconcile.js": "07496435c6f087073b08a8523f30447e0b163bd84781eba40f9c2b00c411340e",
}


def _asset(path, expected=None):
    data = _read(path, 256 << 10)
    _require(not expected or sha256(data).hexdigest() == expected, "학기 정산 형식과 판독기를 다시 확인하세요.")
    return data.decode("utf-8").replace("\r\n", "\n")


def _policy(text):
    return "'sha256-" + b64encode(sha256(text.encode()).digest()).decode() + "'"


def _card(key, number, title):
    return f"""<section id="{key}" class="pair" aria-labelledby="{key}-heading">
<div class="label"><span aria-hidden="true">0{number}</span><h2 id="{key}-heading">{title}</h2></div>
<button class="drop" aria-label="{title} ZIP 2개 선택" aria-describedby="{key}-note">
<svg width="25" height="25" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"
stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7">
<path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4M12 15V3M7 8l5-5 5 5"/></svg>
ZIP 2개 선택</button>
<input type="file" accept=".zip" multiple hidden aria-label="{title} 원본 정산 ZIP">
<p id="{key}-note" class="note"></p></section>"""


def render():
    template = _asset(UI / "page.html")
    css = _asset(UI / "page.css")
    readers = [_asset(SEMESTER / name, digest) for name, digest in READERS.items()]
    program = "\n".join(['"use strict";', "function analysisWorker() {", *readers,
                         _asset(UI / "worker.js"), "}", _asset(UI / "page.js")])
    _require("</script" not in program.lower() and "</style" not in css.lower(), "인라인 파일의 형식을 확인하세요.")
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
           f"worker-src blob:; style-src {_policy(css)}; script-src {_policy(program)}")
    cards = _card("before", 1, "복원 전") + _card("after", 2, "복원 후")
    for key, value in (("POLICY", csp), ("STYLE", css), ("CARDS", cards), ("PROGRAM", program)):
        token = f"@@{key}@@"
        _require(template.count(token) == 1, "템플릿의 치환 위치를 확인하세요.")
        template = template.replace(token, value)
    _require("@@" not in template, "미완성 템플릿입니다.")
    return template.encode()


def emit(output, check=False):
    data = render()
    if check:
        _require(_read(output, 1 << 20) == data, "도구가 현재 개발본과 다릅니다.")
    else:
        _require(output.suffix == ".html" and output.parent.resolve(strict=True) == output.parent,
                 "원본 경로에서 새 HTML 파일을 지정하세요.")
        with output.open("xb") as stream:
            stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true", help="파일을 쓰지 않고 현재 입력과 대조")
    args = parser.parse_args()
    try:
        print(emit(args.output, args.check))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
