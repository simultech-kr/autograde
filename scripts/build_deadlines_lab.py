"""Bundle school intake, untimed practice and live two-seat checks for the deadline release."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_site as site
from scripts.build_gradebook_delivery import _private
from scripts.classroom_accept import package as frozen, server
from scripts.deadlines_school import distribution as intake
from scripts.field_review.desk_site import _once
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "scripts/deadlines_lab"
MANIFESTS = site.MANIFESTS
RELEASE = intake.RELEASE
ZIP = "Autograde-School-Lab-" + RELEASE + ".zip"
ERROR = "학생별 마감판의 학교 수령 ZIP, 수업 준비 ZIP, 현장 검사기와 출력 위치를 확인하세요."
LEGACY = {
    "server.py": "cb626f26e9299efb49be693af8aebcf0a359d23f6e57d3e96a485fc622b6c2a7",
    "seat.py": "b71ad7c2b623dafc187dc21117cfcd7ad0e4c48552728a91d68be810ecf1ec12",
    "review.css": "704783bb6641b9ee66216846e79d5e17c2d7e81a34cc3e0a0426fdbeb74b9a84",
    "review.js": "0ae9c67e4b86ad87e711dfc56fd6fcf42f6abde2179b07807c3faac3e948147a",
    "review.html": "08ad2944ae91d981ade7494e4157125c07309b28d2c98babe602c6ac675d2d9c",
}


def _prior(name):
    raw = _read(frozen.HERE / name, 64 << 10)
    _require(intake.digest(raw) == LEGACY[name], ERROR)
    return raw.decode()


def _application(parts, source, command):
    path = "scripts/classroom_accept/"
    parts[path + "__init__.py"] = b""
    parts[path + command + ".py"] = _once(
        source, 'RELEASE = "' + intake.PREVIOUS + '"', 'RELEASE = "' + RELEASE + '"').encode()
    parts["__main__.py"] = (
        "import sys\ntry:\n    from scripts.classroom_accept." + command + " import main\n"
        "except ImportError:\n    sys.exit('Python 3.12 전체 패키지와 원본 도구를 확인하세요.')\n"
        "raise SystemExit(main())\n").encode()
    for name, body in parts.items():
        compile(body, name, "exec", dont_inherit=True)
    return intake.kit._bundle(parts)


def tools(original):
    """Derive both command line programs from the same pinned, six-profile inspector."""
    _require(intake.digest(original) == intake.school.INSPECTOR, ERROR)
    with ZipFile(BytesIO(original)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    seat = _application({n: parts[n] for n in frozen.CLIENT}, _prior("seat.py"), "seat")
    host = _prior("server.py")
    for key in ("scripts/inspection/cli.py", "scripts/portal_health/engine.py"):
        parts[key] = server.adapt(key, parts[key])
    return _application(parts, host, "server"), seat


def _file(name):
    return _read(ASSETS / name, 64 << 10).decode().replace("\r\n", "\n")


def _logic():
    text = _prior("review.js")
    text = _once(text, '["order","server"', '["order","lesson","server"')
    text = _once(text, '"standard"?503:504', '"standard"?505:506')
    text = _once(text, 'el.classList.toggle("done", i<steps.indexOf(id));',
                 """const pending=i===1 && (steps.indexOf(id)>1 || id==="expired") && !lessonComplete();
    el.classList.toggle("done", !pending && i<steps.indexOf(id));
    if(i===1){
      el.classList.toggle("pending",pending);
      el.textContent=pending?"사전 검수 · 미확인":"사전 검수";
    }""")
    text = _once(text, 'if(status && receipt && !$("prepare").disabled) serverStep();',
                 'if(status && receipt && !$("prepare").disabled) lessonStep();')
    text = _once(text, '$("orderAgain").onclick=()=>{if(leave())init();};',
                 '$("orderAgain").onclick=editLesson;')
    text = _once(text, 'status=receipt=edition=ticket=null;', 'status=receipt=edition=ticket=null;resetLesson();')
    text = _once(text, 'const rows=[...routine];\n  const last=rows.splice(2,2);',
                 'const rows=[], last=routine.slice(2,4);')
    text = _once(text, 'if (edition==="google") rows.push(', 'if (edition==="google") practice.push(')
    google = frozen.between(text, 'if (edition==="google") practice.push(', "  rows.push(...last);")
    text = _once(text, google, "")
    text = _once(text, 'const passed=connected() && done===all.length && opsValid();',
                 'const passed=connected() && done===all.length && opsValid() && lessonComplete();')
    text = _once(text, '"직접 확인 "+done', '(!lessonComplete()?"사전 검수에 미확인 항목이 있습니다. ":"")+"현장 확인 "+done')
    text = _once(text, 'schema:"autograde.classroom-review.v1"', 'schema:"autograde.classroom-review.v2"')
    text = _once(text, 'status_at:status.issued_at,ticket,', 'status_at:status.issued_at,request_sha256:status.request_sha256,ticket,')
    text = _once(text, 'manual:boxes().map(b=>b.parentElement.querySelector("b").textContent),',
                 'manual:[...practice.map(row=>row[0]),...boxes().map(b=>b.parentElement.querySelector("b").textContent)],')
    text = _once(text, '  invalidate(); progress();', '  displayPractice();invalidate();progress();')
    return _once(text, 'function reviewStep(){', _once(_file('lesson.js'), '// GOOGLE', google.strip())
                 + '\nfunction reviewStep(){')


def page(original, lab, seat):
    old = original.decode()
    parts = [
        frozen.between(old, "  const version = ", "  let edition = null, scope = "),
        frozen.between(old, "  const health = (() =>", '  let ticket = "", readId = 0;'),
        frozen.between(old, "  function ensure(ok, reason)", "  function inspect() {"),
    ]
    _require(all(task[0] in parts[0] for task in site.TASKS)
             and f'const version = "{RELEASE}"' in parts[0], ERROR)
    cfg = dict(lab=intake.digest(lab), seat=intake.digest(seat), receiver=intake.PIN,
               manifests={key: pin[:16] for key, pin in MANIFESTS.items()}, images=intake.kit.school_grader.IMAGES)
    js = "\n".join(['"use strict";', '(() => {', 'const cfg = ' + json.dumps(cfg, sort_keys=True) + ";",
                    *parts, _read(ROOT / "scripts/opening/readiness.js", 64 << 10).decode(), _logic(), "})();"])
    body = _prior("review.html")
    for before, after in (
        ("<li>서버 연결", "<li>사전 검수</li><li>서버 연결"),
        ('<button id="restart"', '<button id="returnPractice">사전 검수로 돌아가기</button> <button id="restart"'),
        ('발급 자료는 유지했습니다.', '발급 자료와 사전 검수 표시는 유지했습니다.'),
        ("서버 점검으로", "수업 검수로"),
        ('<section id="server" hidden>', _file("lesson.html") + '<section id="server" hidden>'),
        ('id="orderAgain">수령 자료로 돌아가기', 'id="orderAgain">사전 검수로 돌아가기'),
        ('<div id="manual"></div>', '<div class="row"><span id="practiceState"></span>'
         '<button id="editLesson">사전 검수 수정</button></div><div id="manual"></div>'),
        ('서버 점검이 끝나면 좌석과 수업 확인을 15분 안에 마쳐야 합니다. 백업 복원 연습과 모의 수업을 미리 진행하세요.',
         '사전 검수에서 수업과 복원을 먼저 확인하세요. 15분 제한은 서버 연결 결과의 점검 시각부터 적용됩니다.'),
    ):
        body = _once(body, before, after)
    for key, raw in (("JS", js), ("CSS", _prior("review.css") + "\n" + _file("lesson.css"))):
        pin = b64encode(sha256(raw.encode()).digest()).decode()
        body = _once(_once(body, "@" + key + "_PIN@", pin), "@" + key + "@", raw)
    _require(body.count("<script>") == body.count("</script>") == 1 and intake.PREVIOUS not in body, ERROR)
    return body.encode()


def build(media, output, *, check=False):
    """Keep the signed receiver executable byte-identical when adding the lab guide."""
    _require(RELEASE == site.VERSION == "3d1ca87cd4ba", ERROR)
    package = _private(frozen, "2c695242ce7f35f24d774f59f65b1c3fad9ba66c98305da7427762a29d660216")
    package.ZIP, package.SCHOOL, package.PIN = ZIP, intake.school.ARCHIVE, intake._index()["zip_sha256"]
    package.intake = SimpleNamespace(RELEASE=RELEASE, ZIP=intake.ZIP, NAME=intake.TOOL, gate=intake.gate)
    package.kit, package.page, package.tools = intake.kit, page, tools
    return package.build(media, output, check=check)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        intake.order.intake.environment()
        result = build(args.media, args.output or args.media / ZIP, check=args.check)
    except (OSError, ValueError, BadZipFile, KeyError, RuntimeError):
        parser.error(ERROR)
    print(json.dumps(result, indent=2, sort_keys=True))
