"""Turn one published Python exercise into an offline, student-only attachment.

The host supplies a fixed, reviewed four-lesson browser lab. Course downloads
replace its JSON lesson array, append five notices and add course submission guidance
and in-memory save protection. The original notices, runtime, worker, bridge and styles are unchanged.
"""
from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys
import threading
import time
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

from .platform_state import PlatformConflict, PlatformNotFound

PAGE = "Autograde-Python-Lab.html"
# Review script, styles, CSP and embedded Python before changing this pin.
PAGE_SHA256 = "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c"
PACKAGE = "Autograde-Python-Lab.zip"
PACKAGE_SHA256 = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
_COURSE_NOTICES_SHA256 = "e21a0edd2a59c036d092af3c136c38dc2999345fabb1ff0e41a1ef5ba004b6de"
_MAX_PAGE = 24 * 1024 * 1024
_MAX_PACKAGE = 8 * 1024 * 1024
_PREFIX = b'<script type="application/json" id="data">{"lessons":'
_SUFFIX = b',"worker":'
_SLOTS = threading.BoundedSemaphore(2)
_CLASS_LOCK = threading.Lock()
_CLASS_ZIPS = {}


class LabUnavailable(Exception):
    """No supported browser runtime is installed on this server."""


def validate_template(page: bytes) -> bytes:
    if (hashlib.sha256(page).hexdigest() != PAGE_SHA256 or page.count(_PREFIX) != 1
            or page.count(_SUFFIX) != 1 or page.index(_PREFIX) >= page.index(_SUFFIX)):
        raise LabUnavailable()
    return page


@lru_cache(maxsize=1)
def _verified_bytes(path: Path, version: tuple[int, ...], packaged: bool) -> bytes:
    # This cache stores only the pinned, identical public runtime.
    with path.open("rb") as stream:
        if not packaged:
            return validate_template(stream.read(_MAX_PAGE + 1))
        data = stream.read(_MAX_PACKAGE + 1)
    # Authenticate the entire distribution before parsing any archive metadata.
    if hashlib.sha256(data).hexdigest() != PACKAGE_SHA256:
        raise LabUnavailable()
    with ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist() != [PAGE] or not 0 < archive.getinfo(PAGE).file_size <= _MAX_PAGE:
            raise LabUnavailable()
        with archive.open(PAGE) as entry:
            return validate_template(entry.read(_MAX_PAGE + 1))


def read_template(path: Path, *, packaged: bool = False) -> bytes:
    try:
        info = path.lstat()
        if (path.parent.is_symlink() or (packaged and path.parent.parent.is_symlink())
                or not stat.S_ISREG(info.st_mode)
                or not 0 < info.st_size <= (_MAX_PACKAGE if packaged else _MAX_PAGE)):
            raise LabUnavailable()
        stamp = (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
        return _verified_bytes(path, stamp, packaged)
    except (OSError, BadZipFile) as exc:
        raise LabUnavailable() from exc


def _release(admin):
    # The institutional installer swaps source and .venv together on rollback.
    # Never select a file from mutable course data for a packaged installation.
    root = admin.paths.root
    if root.name == "data" and Path(sys.prefix) == root.parent / ".venv":
        release = root.parent / "source" / "release"
        if (release / "server-requirements.txt").exists() or (release / PACKAGE).exists():
            return release
    return None


@lru_cache(maxsize=1)
def _notice_append(raw: bytes) -> bytes:
    if hashlib.sha256(raw).hexdigest() != _COURSE_NOTICES_SHA256:
        raise LabUnavailable()
    extra = json.dumps(json.loads(raw), ensure_ascii=False, separators=(",", ":"))
    return b"," + extra[1:-1].replace("<", r"\u003c").encode()


def _course_notices() -> bytes:
    """Check the same five pinned source notices used by the faculty studio."""
    from . import python_faculty

    try:
        with (python_faculty._assets() / "studio_notices.json").open("rb") as stream:
            return _notice_append(stream.read(64 << 10).replace(b"\r\n", b"\n"))
    except OSError as exc:
        raise LabUnavailable() from exc


def _template(admin):
    # Check even on a classroom cache hit or a readiness-only request.
    _course_notices()
    release = _release(admin)
    if release is not None:
        return read_template(release / PACKAGE, packaged=True)
    return read_template(admin.paths.root / "python-lab" / PAGE)


def availability(admin, store, key, assignment):
    """A repairable web editor size warning must not disable offline ZIPs."""
    return availability_details(admin, store, key, assignment)[0]


def availability_details(admin, store, key, assignment, *, upcoming=False) -> tuple[str, int | None]:
    """Inspect the public bundle once for ZIP availability and normalized starter bytes."""
    from .instructor_assignment_downloads import AssignmentDownloadUnavailable
    from .python_lab_export import _lesson, public_lesson

    try:
        _template(admin)
    except LabUnavailable:
        if _release(admin) is not None or (admin.paths.root / "python-lab" / PAGE).exists():
            return "unavailable", None
        return "disabled", None
    try:
        lesson = (_lesson(admin, store, key, assignment, upcoming=True) if upcoming
                  else public_lesson(admin, store, key, assignment))
    except PlatformNotFound:
        return "disabled", None
    except AssignmentDownloadUnavailable:
        return "unsupported", None
    return "available", len(lesson["starter"].encode("utf-8"))


# Keep this patch shared by the installed course, the multi-lesson classroom
# and the instructor's offline ZIP export. Do not persist drafts on shared PCs.
_DRAFT_SAFEGUARDS = (
    ('window.addEventListener("pagehide",reset);', r'''// Native maxlength silently clips a long paste. Reject the whole edit first.
function guardInsertion(event) {
  const box = event.target;
  if (!(box instanceof HTMLTextAreaElement) || box.maxLength < 0 || box.readOnly || !event.cancelable) return;
  const text = (event.clipboardData ?? event.dataTransfer)?.getData("text/plain") ?? event.data;
  if (!text) return;
  const remaining = box.maxLength - box.value.length + box.selectionEnd - box.selectionStart;
  if (text.replace(/\r\n?/g,"\n").length <= remaining) return;
  event.preventDefault();
  const notice = box === source ? $("status") : $("body").querySelector('[role="status"]');
  notice.textContent = "24,000자를 넘어 입력하지 않았습니다. 기존 내용은 그대로입니다. 길이를 줄여 다시 시도하세요.";
  notice.scrollIntoView({block:"nearest"});
}
document.addEventListener("paste",guardInsertion);
document.addEventListener("beforeinput",guardInsertion);
window.addEventListener("beforeunload", event => {
  // Check inactive tabs as well. A download request alone does not prove a save.
  if (!drafts?.some((draft,i) => hasUnsavedCode(draft, data.lessons[i]) ||
                                draft.input !== data.lessons[i].cases[0].input)) return;
  event.preventDefault();
  event.returnValue = true;
});
window.addEventListener("pagehide",reset);'''),
    ('()=>{modal.close();changeCode(entry.code);}', '''()=>{
        if (state.code !== lesson.starter && !state.history.some(item => item.code === state.code)) {
          confirm("실행 기록을 가져올까요?","아직 실행하지 않은 편집 내용이 사라집니다. 필요한 경우 먼저 main.py를 저장하세요.",
            "기록으로 바꾸기",()=>changeCode(entry.code));
        } else {modal.close();changeCode(entry.code);}
      }'''),
    ('PC에 저장한 파일은 남습니다.', '필요한 코드는 취소 후 과제별로 먼저 저장하세요. PC에 저장한 파일은 남습니다.'),
)


# The verified public shell sends one array to a fresh worker. Split calls at
# the UI boundary so imports, decimal context and module globals cannot carry
# into a later case. executeOne owns the stop button and timeout until dispose.
_INDEPENDENT_EXAMPLES = (
    "function execute(inputs,callback) {",
    """function execute(inputs,callback) {
  const rows = [];
  const next = () => executeOne([inputs[rows.length]], (results,error) => {
    if (!results) return callback(null,error);
    rows.push(results[0]);
    if (rows.length === inputs.length) return callback(rows);
    $("status").textContent = "예제 실행 중 · " + rows.length + " / " + inputs.length + " 완료";
    next();
  });
  next();
}
function executeOne(inputs,callback) {""",
)

# Keep one reviewed download handler for server ZIPs, the faculty studio and
# the portable handout. These edits run only on the authenticated outer script.
# Match the entire old handler so an upstream change cannot leave two listeners.
_LEARNER_SAVE = r'''// Included inside the assigned offline lab's existing application closure.
// Editing, downloading, checking a copy and officially submitting are distinct.
const saveBar = element("div", "", "toolbar");
const saveNote = element("small");
saveNote.id = "saveNote";
saveNote.setAttribute("role", "status");
const saveKey = navigator.platform.includes("Mac") ? "⌘ + S" : "Ctrl + S";
const acknowledge = button("파일 확인했어요", () => {
  if (active || state.requested !== source.value || state.code !== source.value) return;
  state.confirmedCopy = state.code;
  delete state.requested;
  refreshSave();
  source.focus();
}, "solid");
acknowledge.id = "ackDownload";
acknowledge.style.whiteSpace = "nowrap";
saveBar.append(saveNote, acknowledge);
source.closest(".code").before(saveBar);
$("export").title = "main.py 저장 · " + saveKey;
$("export").setAttribute("aria-keyshortcuts", "Control+S Meta+S");
$("export").setAttribute("aria-haspopup", "dialog");
source.setAttribute("aria-describedby", "shortcut saveNote");

function hasUnsavedCode(draft, item) {
  return draft.code !== item.starter && draft.code !== draft.importedCode && draft.code !== draft.confirmedCopy;
}

function refreshSave() {
  if (state.requested !== state.code) delete state.requested;
  const pending = state.requested === state.code;
  const checked = state.confirmedCopy === state.code;
  const imported = state.importedCode === state.code;
  const dirty = hasUnsavedCode(state, lesson);
  acknowledge.hidden = !pending;
  const note = pending ? "main.py를 받았는지 확인하세요. 취소했다면 다시 저장하세요." :
    checked ? "main.py 확인 · 공식 제출은 수업 안내를 따르세요." :
    imported ? "파일에서 불러왔습니다. 수정한 코드는 다시 저장하세요." :
    dirty ? "이 탭에만 있는 변경사항 · " + saveKey + "로 main.py 저장" :
    "시작 코드 · " + saveKey + "로 main.py 저장";
  if (saveNote.textContent !== note) tone(saveNote, pending || dirty ? "warn" : "", note);
}

const pendingURLs = new Set();
function revokeDownload(url) {
  if (pendingURLs.delete(url)) URL.revokeObjectURL(url);
}
function releaseDownloads() {
  pendingURLs.forEach(revokeDownload);
}

function requestDownload() {
  if (active || source.readOnly || source.value !== state.code) return;
  const link = document.createElement("a");
  let url;
  try {
    url = URL.createObjectURL(new Blob([source.value], {type:"text/plain;charset=utf-8"}));
    pendingURLs.add(url);
    link.href = url;
    link.download = "main.py";
    link.click();
    // The browser does not report whether a download was completed or cancelled.
    state.requested = state.code;
    refreshSave();
    saveNote.scrollIntoView({block:"nearest"});
  } catch {
    delete state.requested;
    refreshSave();
    tone(saveNote, "warn", "파일을 받을 수 없습니다. 브라우저의 다운로드 설정을 확인하고 다시 저장하세요.");
  } finally {
    if (url) setTimeout(() => revokeDownload(url), 1000);
  }
}

$("export").onclick = () => confirm("main.py 저장",
  "공용 PC에서는 다음 사용자가 저장한 코드를 볼 수 있습니다. 개인 저장 장치를 선택하고, 다운로드 폴더에 남은 복사본을 확인하세요. 파일을 받아도 과제가 제출되지는 않습니다.",
  "파일 저장", requestDownload);

document.addEventListener("keydown", event => {
  if (event.defaultPrevented || event.altKey || event.shiftKey ||
      !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
  event.preventDefault();
  if (event.isComposing || event.repeat || modal.open) return;
  if (active || source.readOnly) {
    tone(saveNote, "warn", "실행이 끝나거나 실행을 중지한 뒤 저장하세요.");
    return;
  }
  $("export").click();
});
'''
_STOCK_DOWNLOAD = r'''$("export").onclick = () => confirm("main.py 저장",
  "공용 PC에서는 다음 사용자가 저장한 코드를 볼 수 있습니다. 개인 저장 장치를 선택하고, 다운로드 폴더에 남은 복사본을 확인하세요.",
  "파일 저장",()=>{
    const file = new Blob([source.value],{type:"text/plain;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "main.py";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  });
'''


def _save_changes(save: str = _LEARNER_SAVE) -> tuple[tuple[str, str], ...]:
    if not save.strip() or "</script" in save.lower() or "\r" in save:
        raise ValueError("학생 실습 저장 코드를 확인하세요.")
    guide = 'element("h3","4. 저장한 코드 이어서 풀기"),'
    return (
        (_STOCK_DOWNLOAD, save.rstrip() + "\n"),
        ("function render() {", "function render() {\n  refreshSave();"),
        ("function busy(value) {", "function busy(value) {\n  acknowledge.disabled = value;\n  if (!value) refreshSave();"),
        ("function reset() {", "function reset() {\n  releaseDownloads();"),
        ("draft.beforeImport = original;", "draft.beforeImport = original;\n      draft.importedCode = preview.textContent;"),
        (guide, guide + 'paragraph("저장 버튼 또는 "+saveKey+"로 main.py를 받으세요. 다운로드한 파일을 확인한 뒤 ‘파일 확인했어요’를 누르세요. 창을 닫을 때 브라우저가 항상 경고하지는 않습니다."),'),
    )


_COURSE_GUIDANCE = (
    _INDEPENDENT_EXAMPLES,
    *_DRAFT_SAFEGUARDS,
    *_save_changes(),
    ("공개 연습 예제를 모두 통과했습니다. main.py를 저장한 뒤 수업 IDE에서 공식 제출하세요.",
     "공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 학생 포털에서 제출 방법을 확인하세요."),
    ("이 연습은 서버에 제출되지 않습니다. 공식 제출과 성적 확인은 수업 IDE에서 진행하세요.",
     "이 파일에서 실행한 결과는 성적에 반영되지 않습니다. ‘저장 → 파일 저장’으로 main.py를 받으세요. "
     "학생 포털에서 같은 과제를 열어 ‘웹에서 공식 제출’ 또는 ‘웹에서 다시 제출’이 보이면 main.py를 선택하고 "
     "미리보기와 본인 작성 여부를 확인한 뒤 ‘이 코드로 공식 제출’을 누르세요. "
     "IDE로 제출하는 수업은 해당 과제 폴더에 main.py를 옮겨 IDE에서 공식 제출하세요. "
     "제출 후 접수번호와 학생 포털의 ‘내 점수’를 확인하세요."),
)


# A large inline runtime separates the visible editor from the initial reset.
# A paste during streaming must never be accepted and then silently discarded.
_EDITOR_PENDING = (
    ('<textarea id="source" ', '<textarea id="source" disabled placeholder="시작 코드를 준비하고 있습니다…" '),
    ('<button class="solid" id="run">', '<button class="solid" id="run" disabled>'),
)
_EDITOR_READY = (
    '\nreset();\n})();',
    '\nreset();\nsource.removeAttribute("placeholder");\nsource.disabled = false;\n$("run").disabled = false;\n})();',
)


def _course_guide(head: bytes, script: bytes) -> tuple[bytes, bytes]:
    """Edit only static UI bytes from the verified template, never lesson text."""
    pin = b"sha256-" + b64encode(hashlib.sha256(script).digest())
    if head.count(pin) != 1:
        raise LabUnavailable()
    for old, new in _EDITOR_PENDING:
        if head.count(old.encode()) != 1:
            raise LabUnavailable()
        head = head.replace(old.encode(), new.encode())
    for old, new in (*_COURSE_GUIDANCE, _EDITOR_READY):
        if script.count(old.encode()) != 1:
            raise LabUnavailable()
        script = script.replace(old.encode(), new.encode())
    return head.replace(pin, b"sha256-" + b64encode(hashlib.sha256(script).digest())), script


def _render_zip(page: bytes, lesson: dict, *, course=False) -> bytes:
    # JSON is a script data block. Escape every '<' including those in string
    # literals in main.py; never interpolate a title or source into executable JS.
    lessons = json.dumps([lesson], ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    data = lessons.replace("<", r"\u003c").encode("utf-8")
    start = page.index(_PREFIX) + len(_PREFIX)
    end = page.index(_SUFFIX, start)
    head, stop, tail = page[:start], len(page), b""
    if course:
        opening = page.rfind(b"<script>", end)
        closing = page.rfind(b"</script>", end)
        if opening < end or closing <= opening:
            raise LabUnavailable()
        script_start = opening + len(b"<script>")
        head, script = _course_guide(head, page[script_start:closing])
        # Only the small JSON tail is copied. The runtime and nine original
        # notices are streamed verbatim, independently of user-authored text.
        field = b',"notices":'
        notices = page.rfind(field, end, opening)
        stop = page.rfind(b'],"version":', end, opening)
        if notices < end or stop <= notices:
            raise LabUnavailable()
        try:
            original = json.loads(page[notices + len(field):stop + 1])
        except (ValueError, RecursionError) as exc:
            raise LabUnavailable() from exc
        if not isinstance(original, list) or len(original) != 9:
            raise LabUnavailable()
        tail = _course_notices() + page[stop:script_start] + script + page[closing:]
    output = io.BytesIO()
    entry = ZipInfo(PAGE)
    entry.create_system = 3
    entry.external_attr = 0o100644 << 16
    entry.compress_type = ZIP_DEFLATED
    with ZipFile(output, "w") as archive, archive.open(entry, "w") as target:
        target.write(head)
        target.write(data)
        for offset in range(end, stop, 256 * 1024):
            target.write(memoryview(page)[offset:min(stop, offset + 256 * 1024)])
        target.write(tail)
    return output.getvalue()


def _class_zip(page, lesson):
    """Compress once per classroom burst, without caching identity or authorization."""
    from .platform_service import PlatformAPIError

    # Page contents have already been checked against PAGE_SHA256. Use every
    # public field, including amended instructions, as part of the cache key.
    fingerprint = (PAGE_SHA256, hashlib.sha256(json.dumps(lesson, sort_keys=True).encode()).digest())
    with _CLASS_LOCK:
        now = time.monotonic()
        for key in list(_CLASS_ZIPS):
            if _CLASS_ZIPS[key][0] <= now:
                del _CLASS_ZIPS[key]
        if fingerprint not in _CLASS_ZIPS:
            if not _SLOTS.acquire(blocking=False):
                raise PlatformAPIError(503, "lab_busy", "연습 ZIP을 준비하는 중입니다. 잠시 후 다시 시도하세요.")
            try:
                payload = _render_zip(page, lesson, course=True)
            finally:
                _SLOTS.release()
            if len(_CLASS_ZIPS) >= 2:
                del _CLASS_ZIPS[next(iter(_CLASS_ZIPS))]
            _CLASS_ZIPS[fingerprint] = (now + 60, payload)
        return _CLASS_ZIPS[fingerprint][1]


def attachment(admin, store, key, assignment, reauthorize, *, classroom=False, student_id=None):
    from .platform_service import PlatformAPIError, PlatformBinaryResponse
    from .python_lab_export import public_lesson

    if not classroom and not _SLOTS.acquire(blocking=False):
        raise PlatformAPIError(503, "lab_busy", "연습 ZIP을 준비하는 중입니다. 잠시 후 다시 시도하세요.")
    try:
        lesson = public_lesson(admin, store, key, assignment, student_id)
        page = _template(admin)
        payload = _class_zip(page, lesson) if classroom else _render_zip(page, lesson, course=True)
        # A concurrent hide, deadline, edit or session expiry must take effect
        # even while the ZIP is being compressed.
        if lesson != public_lesson(admin, store, key, assignment, student_id):
            raise PlatformConflict("과제 내용이 바뀌었습니다. 새로고침 후 연습 ZIP을 다시 받으세요.")
        reauthorize()
    finally:
        if not classroom:
            _SLOTS.release()
    title = re.sub(r"[^가-힣A-Za-z0-9 _-]", "_", lesson["title"])[:64].strip() or "Python"
    return PlatformBinaryResponse(200, payload, {
        "Content-Type": "application/zip",
        "Content-Disposition": 'attachment; filename="Autograde-Python-Practice.zip"; '
                               "filename*=UTF-8''" + quote("Autograde-" + title + "-연습.zip", safe=""),
    })
