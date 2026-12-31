"""Assemble the reviewed instructor-only studio from the installed public lab."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
import threading

from . import python_faculty
from .python_lab_browser import (
    _DRAFT_SAFEGUARDS, _EDITOR_PENDING, _EDITOR_READY, _INDEPENDENT_EXAMPLES, _save_changes,
)

STUDIO_SHA256 = "7857b49867c79997d98f31cd9243e4b71efe4522801243b9834d2ecddf8873f0"
BULK_STUDIO_SHA256 = "44cb995fb1b44dfe73623fe93d578c3ac5fba467000f891c0ae82c7396462ead"
LEGACY_STUDIO_SHA256 = "8d2a232ba82f9ae7cb22b853133e5698d4fb96e14262e38e7d80c1b8f13281dc"
EDITOR = "509c3ecf324fb343c73fd1974d0c211ee8bbad67b4b42fc78395536da724827c"
ARCHIVED_DRAFT_EDITOR = "4d326b66d35c7fc8fb0bc225ef12fbb16d2d93069ef5e6398d7eae6e504def01"
DRAFT_EDITOR = "8f40372ba5922fa027194f6aff50964883081aeaa7a47662d58a15f501220194"
SEPARATOR = b'<script type="application/json" id="data">'


def _hash(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode("ascii")


def _edit(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"교수자 편집기에서 수정 위치를 확인하세요. {old[:32]}")
    return source.replace(old, new, 1)


def _panel(page, *, delivery_check):
    controls = """<button id="studio-check">모의 채점 열기</button>
<p id="studio-summary" class="small" role="status"></p>"""
    student = """<div class="stack tight" id="student-area">
<h3>학생용 실습</h3>
<p id="student-next" class="small"></p>
<button id="student-export" disabled>학생용 연습 ZIP 받기</button>
<p id="student-saved" class="small" role="status"></p>
</div>"""
    if delivery_check:
        student = student.removesuffix("</div>") + """<div class="stack tight">
<input type="file" id="student-proof-file" hidden accept=".zip">
<button type="button" id="student-verify" aria-describedby="proof-guide" disabled>배포 전 파일 확인</button>
<p class="small" id="proof-guide">학생에게 보낼 ZIP 하나를 선택하세요. 이 PC에서 현재 과제의 학생용 파일과 대조합니다.</p>
<p class="small" id="student-proof" role="status" data-status=""></p>
</div></div>"""
    return _edit(_edit(page, '<button id="preview"', controls + '\n<button id="preview"'),
                 '<p id="saved" class="small" role="status"></p>',
                 '<p id="saved" class="small" role="status"></p>\n' + student)


def independent_runner(batch: str) -> str:
    """Reuse the checked single-frame bridge and replace the old multi-input scheduler."""
    frame, marker, _ = batch.partition("async function simulate(")
    if not marker:
        raise ValueError("Python 실행기 구성을 확인하세요.")
    frame = _edit(frame, "function runBatch(", "function runOneInput(")
    return frame + (python_faculty._assets() / "case_runner.js").read_text(encoding="utf-8")


def _frame(editor: bytes, bridge: str, *, legacy=False, bulk=False) -> tuple[bytes, bytes]:
    if bulk and legacy:
        raise ValueError("여러 테스트 추가는 최신 모의 채점 편집기에서만 지원합니다.")
    editor_pin = sha256(editor).hexdigest()
    if editor_pin != DRAFT_EDITOR and not (legacy and editor_pin in {EDITOR, ARCHIVED_DRAFT_EDITOR}):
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
    page = _panel(page, delivery_check=not legacy)

    def asset(name):
        return (python_faculty._assets() / name).read_text(encoding="utf-8")

    batch = asset("studio_runner.js")
    controls = asset("faculty_studio.js")
    if legacy:
        # Historical teaching packages predate the file check.
        controls, marker, _ = controls.partition("// Student delivery check")
        if not marker:
            raise ValueError("이전 편집기의 학생용 파일 저장 범위를 확인하세요.")
    else:
        controls = _edit(controls, "function syncPractice(){",
                         "function syncPractice(){\n  syncDelivery();")
    if editor_pin == EDITOR:
        # The archived R10.35 editor pre-dates the shared endingLabel helper.
        controls = _edit(controls, 'name+" · "+endingLabel(value)',
                         r'name+(value===""?" · 빈 문자열":value.endsWith("\n")?" · 마지막 줄바꿈 있음":" · 마지막 줄바꿈 없음")')
    if not legacy:
        batch = independent_runner(batch)
        controls = _edit(controls,
            "const raw=await simulate(before.draft[role],before.draft.tests,op.signal);",
            """const raw=await simulate(before.draft[role],before.draft.tests,op.signal,(done,count)=>{
        if(checking===op && snapshotMatches(before)){
          message.textContent=name+" 실행 중 · 코드 "+(marks.length+1)+" / 3 · 테스트 "+done+" / "+count+" 완료";
        }
      });""")
    extra = "\n".join(['const data=JSON.parse(el("runtime").textContent);', batch,
                       asset("faculty_student_export.js"), controls])
    styles = asset("faculty_studio.css")
    panels = asset("faculty_studio.html")
    if bulk:
        page = python_faculty.with_score_review(page)
        page = _edit(page, "  version++;\n  resetPractice();",
                     "  version++;\n  bulkCases.invalidate();\n  resetPractice();")
        button = '<button id="add">＋ 테스트 추가</button>'
        page = _edit(page, button, '<div class="row">' + button +
                     '<button type="button" id="bulk-open">여러 테스트 추가</button></div>')
        cases = '<div class="stack tight" id="cases"></div>'
        page = _edit(page, cases, '<p id="bulk-note" role="status" class="small" hidden></p>\n' + cases)
        styles += "\n" + asset("bulk_cases.css")
        panels += "\n" + asset("bulk_cases.html")
        extra += "\n" + asset("bulk_cases.js")
    page = _edit(page, "</style>", styles + "\n</style>")
    page = _edit(page, "<script>", panels +
                 '\n<script type="application/json" id="runtime">' + runtime + "</script>\n<script>")
    page = _edit(page, "\nreplace(lessons[0]);\n</script>", "\n"+extra+"\nreplace(lessons[0]);\n</script>")
    if editor_pin in {DRAFT_EDITOR, ARCHIVED_DRAFT_EDITOR}:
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


def compose(editor: bytes, data: dict, *, legacy=False, bulk=False) -> bytes:
    """The portable build uses the very same UI and script hashes as the portal."""
    before, after = _frame(editor, data["bridge"], legacy=legacy, bulk=bulk)
    return b"".join((before, _block(data), after))


# The student shell contains guidance for a single custom assignment. Keep
# the reviewed worker, WebAssembly modules, execution bridge and style intact.
_GUIDANCE = (
    _INDEPENDENT_EXAMPLES,
    _EDITOR_READY,
    *_DRAFT_SAFEGUARDS,
    *_save_changes(),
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
_bulk_ready: bytes | None = None


def _from_lab(page: bytes, *, bulk=False) -> bytes:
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
    for old, new in _EDITOR_PENDING:
        head = _edit(head, old, new)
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
    before, after = _frame(python_faculty.render(), json.loads(page[bridge:assets]), bulk=bulk)
    return b"".join((before, b"{", memoryview(page)[worker:notices + 1], _block(data)[1:], after))


def available(admin) -> bool:
    """Only offer the studio with an authenticated public runtime. No build on GET."""
    from . import python_lab_browser as lab

    try:
        lab._template(admin)
    except lab.LabUnavailable:
        return False
    return True


def render(admin, *, bulk=False) -> bytes:
    """Recheck this installation on every request, including after rollback."""
    from . import python_lab_browser as lab

    global _ready, _bulk_ready
    page = lab._template(admin)
    with _LOCK:
        cached = _bulk_ready if bulk else _ready
        if cached is not None:
            return cached
        output = _from_lab(page, bulk=bulk)
        if sha256(output).hexdigest() != (BULK_STUDIO_SHA256 if bulk else STUDIO_SHA256):
            raise ValueError("설치된 모의 채점 편집기를 확인하세요.")
        if bulk:
            _bulk_ready = output
        else:
            _ready = output
        return output
