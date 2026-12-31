"""Adapt the fixed operations desk, preserving its issuer checks and classroom review."""
from hashlib import sha256
from pathlib import Path

from scripts.field_review.desk_site import _hash, _once
from scripts.qa_files import _read, _require

HERE = Path(__file__).resolve().parent
ISSUE = "원본 화면의 버전 또는 점검 안내를 확인하세요."


def _between(text, start, end, replacement):
    _require(text.count(start) == text.count(end) == 1 and text.index(start) < text.index(end), ISSUE)
    return text[:text.index(start)] + replacement + "\n" + text[text.index(end):]


def _asset(name):
    return _read(HERE / name, 64 << 10).decode("utf-8").replace("\r\n", "\n")


def _logic():
    # Keep the field and single-purpose portal tool in agreement on every reason code.
    js = _read(HERE.parent / "portal_health/view.js", 32 << 10)
    _require(sha256(js).hexdigest() == "cec5b56c32c0f15b75b571613d02c04a49b760af0c4c5bbbdea5ef3b715bd6db", ISSUE)
    body = js.decode()
    return _once(_asset("field.js"), "@HEALTH@", body[body.index("  const phases ="):body.index("  function add(")])


def _desk(text):
    text = _once(text, "기관 설치 도우미</title>", "기관 설치 도우미 2판</title>")
    text = _once(text, "전산 담당자용 · 시험 서버에서 진행할 작업을 선택하세요.",
                 "전산 담당자용 · 2판 · 설치 후에는 현장 점검에서 패키지와 실제 접속을 확인하세요.")
    text = _once(text, "site 폴더에서 파일 일치, 내부·HTTPS 연결, 두 좌석 교대, 보고서 작성과 코드 접수, 점검 이력를 순서대로 확인하세요.",
                 "설치 파일과 패키지, 포털 응답과 내부·HTTPS 경로를 한 번에 확인하고 시험 계정으로 수업을 검수하세요.")
    return _once(text, " Ubuntu는 인수 자료 준비만 검증했습니다. 설치와 갱신은 시험 장비에서만 진행하세요.",
                 " Ubuntu ARM64는 가상 서버에서 확인했습니다. AMD64는 실제 설치와 갱신 검증이 남았습니다.")


def _field(text, pin):
    text = _once(text, "</style>", _asset("style.css") + "</style>")
    text = _once(text, "설치 상태와 접속 경로를 대조하고, 실습실에서 확인한 항목을 기록합니다.",
                 "설치 파일과 패키지, 포털과 IDE 연결을 확인한 뒤 실습실에서 수업을 검수하세요.")
    text = _once(text, '<div><span>내부 연결</span>', '''<div><span>설치 패키지</span><strong id="packageStatus">미점검</strong></div>
<div><span>포털 화면</span><strong id="portalStatus">미점검</strong></div>
<div><span>내부 연결</span>''')
    text = _between(text, '<section id="start"', '<section id="result"', _once(_asset("start.html"), "@PIN@", pin))
    text = _once(text, '<div class="outcome">', '<small id="observed"></small><small id="inventory"></small>\n<div class="outcome">')
    text = _once(text, "  const fixes = {", '''  const fixes = {
    timeout: ["파일 점검 시간 초과", "설치 경로와 저장 장치 상태를 확인하고 서버 부하가 줄어들면 다시 시도하세요."],''')
    text = _between(text, "  function configure() {", "    const rows = [...routine];", "  function configure() {\n    issue();")
    text = _between(text, "  function parse(raw) {", "// Each diagnostic result", _logic())
    text = _between(text, '  function inspect() {\n    const raw = $("input").value.trim();\n    resetInput();\n    const reject',
                    "  function renderRoutes(row) {", "")
    text = _once(text, '    set("fileStatus", "확인 전");', '''    readId++;
    $("reportFile").value = "";
    for (const id of ["observed", "inventory"]) set(id, "");
    for (const id of ["packageStatus", "portalStatus"]) set(id, "미점검");
    set("fileStatus", "확인 전");''')
    text = _once(text, '  $("input").oninput = () => {', '  $("input").oninput = () => {\n    readId++;')
    text = _once(text, '    return scope === "live" && result?.ok &&', '''    return scope === "live" && result?.ok && result.ticket === ticket &&
      result.packages === "verified" && result.portal === "ok" &&''')
    text = _once(text, '    forgetReference();\n    scope = "local";',
                 '    forgetReference();\n    $("keepFiles").checked = false;\n    scope = "local";')
    return _once(text, "설치 파일과 접속 경로가 정상입니다.", "파일·패키지와 접속 경로가 모두 일치합니다.")


def adapt(page, body, pin):
    original = body.decode()
    text = _desk(original) if page == "START.html" else _field(original, pin)
    for tag in ("style", "script"):
        text = _once(text, _hash(original, tag), _hash(text, tag))
    return text.encode("utf-8")
