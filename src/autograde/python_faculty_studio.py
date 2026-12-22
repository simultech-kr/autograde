"""Assemble the reviewed instructor-only studio from the installed public lab."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
import threading

from . import python_faculty

STUDIO_SHA256 = "8d2a232ba82f9ae7cb22b853133e5698d4fb96e14262e38e7d80c1b8f13281dc"
EDITOR = "509c3ecf324fb343c73fd1974d0c211ee8bbad67b4b42fc78395536da724827c"
DRAFT_EDITOR = "deebe52c70f1e1051540db5b8ac311227f2fbb7bed77d31a7efacf43c8e710d3"
SEPARATOR = b'<script type="application/json" id="data">'


def _hash(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode("ascii")


def _edit(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"교수자 편집기에서 수정 위치를 확인하세요. {old[:32]}")
    return source.replace(old, new, 1)


def _panel(page):
    controls = """<button id="studio-check">모의 채점 열기</button>
<p id="studio-summary" class="small" role="status"></p>"""
    student = """<div class="stack tight" id="student-area">
<h3>학생용 실습</h3>
<p id="student-next" class="small"></p>
<button id="student-export" disabled>학생용 연습 ZIP 받기</button>
<p id="student-saved" class="small" role="status"></p>
</div>"""
    return _edit(_edit(page, '<button id="preview"', controls + '\n<button id="preview"'),
                 '<p id="saved" class="small" role="status"></p>',
                 '<p id="saved" class="small" role="status"></p>\n' + student)


def _frame(editor: bytes, bridge: str) -> tuple[bytes, bytes]:
    editor_pin = sha256(editor).hexdigest()
    if editor_pin not in {EDITOR, DRAFT_EDITOR}:
        raise ValueError("검토한 원본 편집기를 선택하세요.")
    page = editor.decode()
    original = {kind: page.split("<"+kind+">")[1].split("</"+kind+">")[0] for kind in ("style", "script")}
    runtime = "@@VERIFIED_PUBLIC_RUNTIME@@"
    if not bridge.startswith("<script>") or not bridge.endswith("</script>"):
        raise ValueError("기본 Python 실행 환경을 확인하세요.")
    page = _edit(page, "worker-src 'none'", "frame-src 'self'; worker-src blob:")
    page = _edit(page, "script-src ", "script-src '" + _hash(bridge[8:-9]) + "' 'wasm-unsafe-eval' ")
    page = _edit(page, "예제를 그대로 사용하거나 문제와 채점 기준을 수정하세요. 포털에 가져올 교수자용 ZIP을 만듭니다.",
                 "예제를 선택하고 정답과 오답을 실행해 보세요. 학생용 연습 파일과 포털 등록용 과제를 따로 저장할 수 있습니다.")
    page = _edit(page, "코드는 여기서 실행되지 않습니다.", "작성한 코드는 모의 채점에서만 실행합니다.")
    page = _edit(page, "입력 형식 확인 완료 · 코드 검증은 포털에서 진행합니다.",
                 "입력 형식 확인 완료 · 공식 검증은 포털에서 진행하세요.")
    page = _edit(page, "<h2>교수자용 ZIP</h2>", "<h2>모의 채점과 파일 저장</h2>")
    page = _edit(page, 'const target=correction?el("fix"):el("approve");',
                 'const target=correction?el("fix"):el("studio-check");')
    page = _edit(page, "function resetApproval(){\n  version++;",
                 "function resetApproval(){\n  version++;\n  resetPractice();")
    page = _edit(page, 'el("download").disabled=!!correction||!el("approve").checked;',
                 'el("download").disabled=!!correction||!el("approve").checked;\n  syncPractice();')
    page = _panel(page)

    def asset(name):
        return (python_faculty._assets() / name).read_text(encoding="utf-8")

    batch = asset("studio_runner.js")
    extra = "\n".join(['const data=JSON.parse(el("runtime").textContent);', batch,
                       asset("faculty_student_export.js"), asset("faculty_studio.js")])
    page = _edit(page, "</style>", asset("faculty_studio.css") + "\n</style>")
    page = _edit(page, "<script>", asset("faculty_studio.html") +
                 '\n<script type="application/json" id="runtime">' + runtime + "</script>\n<script>")
    page = _edit(page, "\nreplace(lessons[0]);\n</script>", "\n"+extra+"\nreplace(lessons[0]);\n</script>")
    if editor_pin == DRAFT_EDITOR:
        page = _edit(page, "  checkTests(draft);", "  checkTests(draft);\n  checkDisclosure(draft);")
    if page.lower().count("</script>") != 2 or page.lower().count("</style>") != 1:
        raise ValueError("일부 실행 환경 파일에 문제가 있습니다.")
    for tag, old in original.items():
        updated = page.split("<"+tag+">")[1].split("</"+tag+">")[0]
        page = _edit(page, _hash(old), _hash(updated))
    # Hash only executable code. Insert the large data block once after all
    # static template edits to avoid repeatedly copying the Python VM.
    before, after = page.split(runtime)
    return before.encode(), after.encode()


def _block(data: dict) -> bytes:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return payload.replace("<", r"\u003c").encode()


def compose(editor: bytes, data: dict) -> bytes:
    """The portable build uses the very same UI and script hashes as the portal."""
    before, after = _frame(editor, data["bridge"])
    return b"".join((before, _block(data), after))


# The student shell contains guidance for a single custom assignment. Keep
# the reviewed worker, WebAssembly modules, execution bridge and style intact.
_GUIDANCE = (
    ("공개 연습 예제를 모두 통과했습니다. main.py를 저장한 뒤 수업 IDE에서 공식 제출하세요.",
     "공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 수업의 제출 안내를 확인하세요."),
    ("3. 직접 풀어 보기", "3. 공식 제출이 필요한 수업"),
    ("코드 선택에서 시작 코드를 고르거나 직접 입력으로 다른 값을 시험하세요. 이 연습은 서버에 제출되지 않습니다. "
     "공식 제출과 성적 확인은 수업 IDE에서 진행하세요.",
     "이 파일에서 실행한 결과는 성적에 반영되지 않습니다. ‘저장 → 파일 저장’으로 main.py를 받으세요. "
     "교수자가 웹 제출을 허용했다면 학생 포털에서 해당 과제의 ‘웹에서 공식 제출’ 또는 ‘웹에서 다시 제출’을 선택하세요. "
     "main.py를 골라 미리보기와 본인 작성 여부를 확인하고 ‘이 코드로 공식 제출’을 누르세요. "
     "접수번호와 ‘내 점수’를 확인하세요. 웹 제출 버튼이 없으면 교수자의 제출 안내를 따르세요."),
    ("이 탭을 닫기 전 실습 종료를 누르세요.", "이 탭을 닫기 전 실습 종료를 누르세요. 공용 PC에서 학생 포털을 이용했다면 포털에서도 로그아웃하세요."),
)
_LOCK = threading.Lock()
_ready: bytes | None = None


def _from_lab(page: bytes) -> bytes:
    # lab._template has authenticated this exact file. Do not parse, stringify
    # or copy the 18 MB binary asset strings when adding the instructor UI.
    start = page.index(SEPARATOR)
    worker = page.index(b',"worker":', start) + 1
    bridge = page.index(b',"bridge":', worker) + len(b',"bridge":')
    assets = page.index(b',"assets":', bridge)
    notices = page.index(b',"notices":', assets)
    end = page.index(b"</script>", notices)
    head = page[:start].decode()
    tail = page[end + len(b"</script>"):].decode()
    before, original = tail.split("<script>")
    script, after = original.split("</script>")
    updated = script
    for old, new in _GUIDANCE:
        updated = _edit(updated, old, new)
    head = _edit(head, _hash(script), _hash(updated))
    tail = before + "<script>" + updated + "</script>" + after
    data = json.loads(b"{" + page[notices + 1:end])
    if set(data) != {"notices", "version", "pyodide"}:
        raise ValueError("공개 실습 환경 필드를 확인하세요.")
    extra = python_faculty._assets() / "studio_notices.json"
    data["notices"].extend(json.loads(extra.read_text(encoding="utf-8")))
    data["studentShell"] = [b64encode(part.encode()).decode("ascii") for part in (head, tail)]
    before, after = _frame(python_faculty.render(), json.loads(page[bridge:assets]))
    return b"".join((before, b"{", memoryview(page)[worker:notices + 1], _block(data)[1:], after))


def available(admin) -> bool:
    """Only offer the studio with an authenticated public runtime. No build on GET."""
    from . import python_lab_browser as lab

    try:
        lab._template(admin)
    except lab.LabUnavailable:
        return False
    return True


def render(admin) -> bytes:
    """Recheck this installation on every request, including after rollback."""
    from . import python_lab_browser as lab

    global _ready
    page = lab._template(admin)
    with _LOCK:
        if _ready is None:
            output = _from_lab(page)
            if sha256(output).hexdigest() != STUDIO_SHA256:
                raise ValueError("설치된 모의 채점 편집기를 확인하세요.")
            _ready = output
        return _ready
