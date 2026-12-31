"""Build a single, offline instructor workshop from a byte-pinned classroom release.

The approved START.html is only read as data. No JS or Python from that file
is evaluated by the builder. All application code comes from this checkout.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import build_python_rehearsal as rehearsal
finally:
    sys.path.pop(0)

FOLDER = HERE / "faculty_tryout"
RELEASE = "R10.49.16"
SOURCE_SIZE = 18_365_240
SOURCE_SHA256 = "ffa472d0493eee30979beaa3986962e186454d56e23ff8db6d62e9d82c3b5238"
require = rehearsal.require

NOTICES_CSS = """
#workshop-notices {
  box-sizing:border-box; color-scheme:light dark; color:CanvasText; background:Canvas;
  width:min(44rem,94vw); max-height:86vh; overflow:auto; overscroll-behavior:contain;
  border:1px solid GrayText; border-radius:1rem; padding:clamp(1rem,3vw,2rem);
  font:inherit; line-height:1.6; overflow-wrap:anywhere;
}
#workshop-notices::backdrop {background:rgb(8 17 30 / .6)}
#workshop-notices h2, #workshop-notices p {color:inherit; margin:0 0 1rem;}
#workshop-notices h2 {font-size:1.23rem;}
#workshop-notices button {float:right; margin-left:.5rem; min-height:44px; cursor:pointer;
  padding:0 1rem; color:inherit; border-radius:.5rem; border:1px solid GrayText; background:Canvas}
#workshop-notices summary {cursor:pointer; min-height:44px; padding:.65rem 0; font-weight:600}
#workshop-notices pre {white-space:pre-wrap; overflow-wrap:anywhere; color:inherit;
  font:normal .88rem/1.55 monospace; background:transparent; padding:0}
#workshop-notices :focus-visible {outline:3px solid Highlight; outline-offset:2px}
"""

NOTICES_JS = """
document.getElementById("notices").addEventListener("click", () => {
  function node(tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  }
  const panel = document.createElement("dialog");
  panel.id = "workshop-notices";
  const title = node("h2", "Python 실행 환경과 고지");
  title.id = "workshop-notices-title";
  panel.setAttribute("aria-labelledby", title.id);
  const close = node("button", "닫기");
  close.type = "button";
  close.addEventListener("click", () => panel.close());
  panel.addEventListener("close", () => panel.remove(), {once:true});
  panel.append(close, title,
    node("p", "Python " + data.version + " · Pyodide " + data.pyodide),
    node("p", "각 입력을 브라우저의 독립된 환경에서 최대 12초 동안 실행합니다. 사용 가능한 패키지와 실행 시간은 서버와 다를 수 있습니다. 공식 성적은 포털에서 확인하세요."));
  for (const record of data.notices) {
    const entry = document.createElement("details");
    entry.append(node("summary", record.title), node("pre", record.url + "\\n" + record.text));
    panel.append(entry);
  }
  document.body.append(panel);
  panel.showModal();
});
"""


def _read(path, size):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.absolute() == path.resolve(),
            "링크가 아닌 원본 파일을 지정하세요.")
    require(info.st_size == size, "파일 크기가 일치하지 않습니다.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), "확인 중 파일이 변경되었습니다.")
        return stream.read(size + 1)


def _script(raw):
    # Reuse the opaque frame and per-test runner, without the authoring/import UI.
    runner, marker, _ = rehearsal._script().partition("const readLesson=(()=>{")
    score = (rehearsal.FOLDER / "rehearsal_score.js").read_text(encoding="utf-8")
    require(marker and "function simulate(" in runner and "function rehearsalBest(" in score and
            raw.count(runner.encode()) == 1 and raw.count(score.encode()) == 1,
            "원본과 일치하는 Python 실행기와 점수 계산기가 필요합니다.")
    return "\n".join((
        runner,
        'const data=JSON.parse(document.getElementById("runtime").textContent);',
        "const bike=data.lessons[0];", score, NOTICES_JS,
        (FOLDER / "feedback-workshop-model.js").read_text(encoding="utf-8"), ";",
        (FOLDER / "feedback-workshop-trials.js").read_text(encoding="utf-8"), ";",
        (FOLDER / "feedback-workshop.js").read_text(encoding="utf-8"), "\n})();",
    ))


def render(raw):
    require(len(raw) == SOURCE_SIZE and sha256(raw).hexdigest() == SOURCE_SHA256,
            f"{RELEASE} 교수자용 START.html 원본을 사용하세요.")
    reference = rehearsal.teaching._page(raw, "runtime")
    original = rehearsal.teaching.portal.block(raw, "runtime")
    data = {key: original[key] for key in ("worker", "bridge", "assets", "notices", "version", "pyodide")}
    data["lessons"] = [lesson for lesson in original["lessons"] if lesson["key"] == "bicycle"]
    require(len(data["lessons"]) == 1, "자전거 대여료 과제를 확인하세요.")
    bridge = data["bridge"].removeprefix("<script>").removesuffix("</script>")
    script = _script(raw)
    style = (FOLDER / "feedback-workshop.css").read_text(encoding="utf-8") + NOTICES_CSS
    template = (FOLDER / "feedback-workshop.html").read_text(encoding="utf-8")
    require("</script" not in script.lower() and "</style" not in style.lower(), "인라인 화면 구성을 확인하세요.")
    csp = (
        f"default-src 'none'; style-src '{rehearsal._pin(style)}'; "
        f"script-src '{rehearsal._pin(script)}' '{rehearsal._pin(bridge)}' 'wasm-unsafe-eval'; "
        "frame-src 'self'; worker-src blob:; base-uri 'none'; form-action 'none'; connect-src 'none'; object-src 'none'"
    )
    slots = ('<meta http-equiv="Content-Security-Policy" content="@@CSP@@">',
             '<style>@@CSS@@</style>', 'id="notices"',
             '<script type="application/json" id="runtime">@@DATA@@</script>', '<script>@@JS@@</script>')
    require(all(template.count(slot) == 1 for slot in slots) and
            [template.index(slot) for slot in slots] == sorted(template.index(slot) for slot in slots),
            "화면 템플릿의 보안 정책, 고지 버튼과 실행 자료 위치를 확인하세요.")
    page = template.replace("@@CSP@@", csp).replace("@@CSS@@", style).replace("@@JS@@", script)
    before, after = page.split("@@DATA@@")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    result = before.encode() + payload.replace("<", r"\u003c").encode() + after.encode()
    require(rehearsal.teaching._page(result, "runtime") == reference,
            "실행 환경과 소프트웨어 고지를 확인하세요.")
    return result


def build(source, target, *, check=False):
    source, target = Path(os.path.abspath(source)), Path(os.path.abspath(target))
    require(target.suffix.lower() == ".html" and target.parent.resolve(strict=True) == target.parent,
            "기존 폴더에 HTML 파일 경로를 지정하세요.")
    if tuple(part.lower() for part in source.parts[-3:-1]) == ("faculty", "instructor-only"):
        # samefile also catches alternate capitalization on a case-insensitive volume.
        require(not any(parent.samefile(source.parents[2]) for parent in target.parents),
                "원본 배포 폴더 외부에 저장하세요.")
    if not check:
        require(not os.path.lexists(target), "대상 파일이 이미 존재합니다.")
    payload = render(_read(source, SOURCE_SIZE))
    if check:
        require(_read(target, len(payload)) == payload, "생성한 결과와 다른 파일입니다.")
    else:
        # Publish the complete file in one step. A concurrent writer must win
        # or lose without clobbering an existing file, including a broken link.
        with TemporaryDirectory(dir=target.parent) as scratch:
            temporary = Path(scratch) / "workshop.html"
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                   getattr(os, "O_BINARY", 0), 0o600), "wb") as stream:
                stream.write(payload)
            os.link(temporary, target)
    return {"ok": True, "checked": check, "source_release": RELEASE,
            "instructor_only": True, "official_grades": False, "notices": 14,
            "bytes": len(payload), "sha256": sha256(payload).hexdigest(), "path": str(target)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True, help=f"{RELEASE} faculty/instructor-only/START.html")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="새 교수자용 HTML 경로")
    mode.add_argument("--check", type=Path, help="원본과 대조할 기존 HTML 경로")
    options = parser.parse_args()
    try:
        summary = build(options.source, options.output or options.check, check=options.check is not None)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

