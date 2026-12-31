"""Package revision 2 of the readiness field guide with the verified server command unchanged."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_readiness_site as base
from scripts.qa_files import _cli_path, _read, _require

VERSION, COMMAND, PIN = base.VERSION, base.COMMAND, base.PIN
FOLDER = base.FOLDER + "-r2"
ASSETS = base.BASE / "field_review"
ERROR = "현장 점검 도구 2판의 파일과 폴더를 확인하세요."


def _asset(name):
    return _read(ASSETS / name, 24 << 10).decode()


def _section(text, start, stop, replacement):
    _require(text.count(start) == text.count(stop) == 1 and text.index(start) < text.index(stop), ERROR)
    return text[:text.index(start)] + replacement + "\n\n" + text[text.index(stop):]


def _script(text):
    # The pinned template owns CLI rendering, reply validation and troubleshooting.
    # Only the checklist and transitions between reports are different here.
    text = _section(text, "  function progress() {", "  function show(",
                    _asset("checklist.js").rstrip())
    text = _section(text, '        scope = field("scope");', "      }\n    });\n  });\n  $(\"tasks\").onchange",
                    '        const change = () => {scope = field("scope"); configure();};\n'
                    '        if ($("tasks").querySelector(":checked")) ask(change, () => select("scope", scope));\n'
                    '        else change();')
    text = base._once(text, '  $("print").onclick = () => window.print();',
                      '  $("print").onclick = () => {progress(); window.print();};')
    text = base._once(text, '    edition = "standard"; scope = "local";',
                      '    forgetReference();\n    edition = "standard"; scope = "local";')
    text = base._once(text, '    $("tasks").replaceChildren();',
                      '    rows.push(...rows.splice(edition === "google" ? 3 : 2, 2));\n'
                      '    $("tasks").replaceChildren();')
    return base._once(text, "    resetInput();\n  }\n\n  function parse(",
                      "    arrangeChecks();\n    resetInput();\n  }\n\n  function parse(")


def _page(text):
    text = base._once(text, "검토판 <b>", "현장 도구 2판 · <b>")
    text = base._once(text, "터미널의 마지막 JSON 한 줄만 붙여넣으세요. 입력한 내용은 이 창에서만 처리합니다.",
                      "이번 서버에서 방금 받은 JSON 한 줄을 붙여넣으세요. 새로 입력하면 이전 확인 표시가 지워집니다.")
    text = _section(text, '<p class="tip">접속 경로가 정상이어도', '<div id="tasks"></div>',
                    '<p id="taskHint" class="tip">파일과 접속을 먼저 확인하세요.</p>')
    text = base._once(text, '<p id="verdict" aria-live="polite"></p>',
                      '<p id="verdict" aria-live="polite"></p>\n' + _asset("record.html").rstrip())
    return base._once(text, "창을 닫거나 새로 고침하면 입력한 결과가 사라집니다.",
                      "창을 닫거나 새로고침하기 전에 필요한 기록을 저장하세요.")


def _input(path, limit):
    inputs = base.BASE / "gradebook_site"
    if path.parent != inputs:
        return base._input(path, limit)
    text = base._input(path, limit).decode()
    if path.name == "app.js":
        text = _script(text)
    elif path.name == "index.html":
        text = _page(text)
    elif path.name == "style.css":
        text += "\n" + _asset("checklist.css")
    data = text.encode()
    _require(len(data) <= limit, ERROR)
    return data


def build(folder, *, check=False):
    pack = base._packager()
    pack.FOLDER, pack._read, pack.ERROR = FOLDER, _input, ERROR
    return dict(pack.build(folder, check=check), guide_revision=2)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError):
        parser.error(ERROR)
