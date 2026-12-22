"""Turn one published Python exercise into an offline, student-only attachment.

The host supplies a fixed, reviewed four-lesson browser lab. Course downloads
replace its JSON lesson array, append five notices and update two IDE-only
messages. The original notices, runtime, worker, bridge and styles are unchanged.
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


def availability_details(admin, store, key, assignment) -> tuple[str, int | None]:
    """Inspect the public bundle once for ZIP availability and normalized starter bytes."""
    from .instructor_assignment_downloads import AssignmentDownloadUnavailable
    from .python_lab_export import public_lesson

    try:
        _template(admin)
    except LabUnavailable:
        if _release(admin) is not None or (admin.paths.root / "python-lab" / PAGE).exists():
            return "unavailable", None
        return "disabled", None
    try:
        lesson = public_lesson(admin, store, key, assignment)
    except PlatformNotFound:
        return "disabled", None
    except AssignmentDownloadUnavailable:
        return "unsupported", None
    return "available", len(lesson["starter"].encode("utf-8"))


_COURSE_GUIDANCE = (
    ("공개 연습 예제를 모두 통과했습니다. main.py를 저장한 뒤 수업 IDE에서 공식 제출하세요.",
     "공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 학생 포털에서 제출 방법을 확인하세요."),
    ("이 연습은 서버에 제출되지 않습니다. 공식 제출과 성적 확인은 수업 IDE에서 진행하세요.",
     "이 파일에서 실행한 결과는 성적에 반영되지 않습니다. ‘저장 → 파일 저장’으로 main.py를 받으세요. "
     "학생 포털에서 같은 과제를 열어 ‘웹에서 공식 제출’ 또는 ‘웹에서 다시 제출’이 보이면 main.py를 선택하고 "
     "미리보기와 본인 작성 여부를 확인한 뒤 ‘이 코드로 공식 제출’을 누르세요. "
     "IDE로 제출하는 수업은 해당 과제 폴더에 main.py를 옮겨 IDE에서 공식 제출하세요. "
     "제출 후 접수번호와 학생 포털의 ‘내 점수’를 확인하세요."),
)


def _course_guide(head: bytes, script: bytes) -> tuple[bytes, bytes]:
    """Edit only static UI bytes from the verified template, never lesson text."""
    pin = b"sha256-" + b64encode(hashlib.sha256(script).digest())
    if head.count(pin) != 1:
        raise LabUnavailable()
    for old, new in _COURSE_GUIDANCE:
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


def attachment(admin, store, key, assignment, reauthorize, *, classroom=False):
    from .platform_service import PlatformAPIError, PlatformBinaryResponse
    from .python_lab_export import public_lesson

    if not classroom and not _SLOTS.acquire(blocking=False):
        raise PlatformAPIError(503, "lab_busy", "연습 ZIP을 준비하는 중입니다. 잠시 후 다시 시도하세요.")
    try:
        lesson = public_lesson(admin, store, key, assignment)
        page = _template(admin)
        payload = _class_zip(page, lesson) if classroom else _render_zip(page, lesson, course=True)
        # A concurrent hide, deadline, edit or session expiry must take effect
        # even while the ZIP is being compressed.
        if lesson != public_lesson(admin, store, key, assignment):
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
