"""A first-install shipment containing the current portal, support desk and Linux grader."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from scripts import build_service_order as order, build_service_opening as school
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.deadlines_school import distribution as previous
from scripts.service_school import components
from scripts.qa_files import _read, _require

ENGINE = "f784edc28f2459798dfc3b6f7d0c8e254994aeeb624eed41a47933fa28d9895a"
VERSION = RELEASE = order.intake.RELEASE
PREVIOUS = previous.VERSION
FOLDER = "Autograde-School-Intake-" + VERSION
ZIP = FOLDER + ".zip"
TOOL = previous.TOOL
INDEX = previous.ROOT / "docs/testing/assets/grade229/school.json"
INDEX_SHA = "f62af5c4a1453adaada534c4d74063dffc4754cab1d644e4f59b0e6714c1196b"
ERROR = "최초 설치 수령 도구와 발급 대장용 명세, 새 설치판과 채점기를 대조하세요."
digest = order.digest

# The audited reader has a fixed module namespace. Each release owns a
# different copy, including the code used for the issuer's in-process check.
_engine = _private(previous, ENGINE)
kit, receipt = _engine.kit, _engine.receipt
_engine.VERSION, _engine.PREVIOUS, _engine.RELEASE = VERSION, PREVIOUS, RELEASE
_engine.FOLDER, _engine.ZIP, _engine.order = FOLDER, ZIP, order
_engine.INDEX, _engine.INDEX_SHA, _engine.ERROR = INDEX, INDEX_SHA, ERROR
receipt.VERSION, receipt.DESK = VERSION, "Autograde-School-" + VERSION
receipt.offline, receipt.io, receipt.trust, receipt.need = order.offline, order.io, order.trust, order.offline.need
kit.order, kit.offline, kit.FOLDER, kit.TOOL, kit.ERROR = order, order.offline, FOLDER, TOOL, ERROR
_require(VERSION == "81c570880dc0" and PREVIOUS == "3d1ca87cd4ba" and previous.receipt is not receipt
         and kit.receipt is receipt and previous.kit is not kit, ERROR)


def _templates():
    landing = _read(kit.SOURCES / "start.html", 64 << 10).decode()
    landing = replace_once(landing, "서명 3개 확인 완료", "서명 4개 확인 완료")
    landing = replace_once(landing, "수령 시 서버 목록, 오프라인 목록, 기관별 발급 명세의 서명과 파일을 대조했습니다.",
        f"기관 평가판 {VERSION} · 설치 목록 2개와 발급 명세, 이번 상태 응답을 확인했습니다. "
        "아래 시점 이후 교체·취소 통지를 받았다면 설치를 멈추세요.")
    landing = replace_once(landing, "<dt>설치판</dt>",
        '<dt>상태 확인 시각 (UTC)</dt><dd id="issued">@@STATUS_AT@@</dd><dt>설치판</dt>')
    landing = replace_once(landing, '<a href="receipt.json">인수 기록 열기</a>',
        '<a href="../status.json">이번 상태 응답</a><a href="receipt.json">자료 수령 기록</a>')
    landing = replace_once(landing, "설정 안내서 1~2단계에 따라",
        '<a href="school/START.html#setup">장비별 안내</a>에서 Mac 또는 Ubuntu 명령을 확인한 뒤')
    landing = replace_once(landing, "설치 도우미에서 <b>설치 후 수업 준비</b>를 선택하고 서버 상태를 대조하세요.",
        "새 설치가 끝났으면 장비별 안내에서 첫 관리자 상태와 서버·학생 좌석을 점검하세요.")
    landing = replace_once(landing, '<a href="school/START.html">설치 도우미 열기', '<a href="school/START.html#admin">설치와 실습실 점검 열기')
    path = Path(previous.desk.__file__).with_name("START.html")
    welcome = _read(path, 128 << 10).decode()
    welcome = replace_once(welcome, "학교 전산 담당자가 발급 상태를 확인하고 시험 서버에 설치할 자료를 준비합니다.",
        f"기관 평가판 {VERSION} · 새 시험 장비에서 수령할 때 사용합니다. 기존 수업이 있으면 갱신 절차로 이동하세요.")
    welcome = replace_once(welcome, "학교에서 확인 요청 만들기", "이 장비에서 확인 요청 만들기")
    welcome = replace_once(welcome, "같은 작업 폴더에서 다음 명령을 실행하세요.",
        "전달 폴더 안의 파일을 변경하지 마세요. Mac에서 Finder로 폴더를 열면 숨김 파일이 추가될 수 있습니다. "
        "같은 작업 폴더에서 다음 명령을 실행하세요.")
    return landing, welcome


def _contents(media, config):
    """Add the time from the verified status to the landing page in the private stage."""
    files, base, extra = _original_contents(media, config)
    with ZipFile(BytesIO(files[TOOL])) as app:
        parts = {k: app.read(k) for k in app.namelist()}
    gate = parts["gate.py"]
    _require(digest(gate) == "5bc6b071bf05c8ab7ac35b6a3e72d1f617eabd63285286e4f6ada6324f0549c9", ERROR)
    text = replace_once(gate.decode(), "    active = snapshot[\"state\"] == \"active\"",
        '    active = snapshot["state"] == "active"\n'
        '    base, extra, profile, template, tool = inputs\n'
        '    receipt.need(template.count("@@STATUS_AT@@") == 1, ADVICE["changed"])\n'
        '    template = template.replace("@@STATUS_AT@@", snapshot["issued_at"])\n'
        '    inputs = base, extra, profile, template, tool')
    compile(text, "gate.py", "exec", dont_inherit=True)
    parts["gate.py"] = text.encode()
    tool = previous._bundle(parts)
    _require(len(tool) <= 512 << 10, ERROR)
    files["START.html"] = replace_once(files["START.html"].decode(), digest(files[TOOL]), digest(tool)).encode()
    files[TOOL] = tool
    files["SHA256SUMS"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files) if k != "SHA256SUMS").encode()
    return files, base, extra


_require(school.RELEASE == VERSION and school.FOLDER == receipt.DESK, ERROR)
_engine.school = kit.school = school
_engine.disclosure = kit.disclosure = components
_engine.review_pages = components.pages
_original_contents = _engine._contents
_engine._templates, _engine._contents = _templates, _contents
PIN = _engine.PIN = _engine._index()["tool_sha256"]
review_sources, reviewed = _engine.review_sources, _engine.reviewed
build, inputs, payload = _engine.build, _engine.inputs, _engine.payload
