"""Bind the reviewed classroom workflow to an update without relabelling a school receipt."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _read, _require

HERE = Path(__file__).resolve().parent
PREVIOUS = "3d1ca87cd4ba"
SOURCE_ZIP = f"Autograde-School-Lab-{PREVIOUS}.zip"
SOURCE_DIGEST = "077bdcec6a38a16b5b3c46bc3f901dd9bbd0e1c351b09c85919741663a1f29c8"
ERROR = "수령 도구와 갱신 점검 화면의 원본을 확인하세요."
TASKS = {
    "transition": ["갱신 전후 접수와 백업", "전환 전후 점검기로 같은 서버의 접수 집계를 비교하고, 최신 백업의 복원 연습과 개별 제출 대조를 마쳤습니다."],
    "attachment": ["연습 ZIP 수신", "두 학생이 각자 과제 화면에서 연습 ZIP을 받아 압축을 풀고 필요한 파일을 열었습니다. 재시도 안내가 남아 있지 않습니다."],
    "unresolved": ["중단된 채점 확인", "관리자와 담당 교수자가 분반별 미해결 건을 대조했습니다. 복구한 경우 새 접수 없이 원래 접수의 공개 점수를 확인했습니다."],
}


def fragment(suffix):
    return _read(HERE / ("order." + suffix), 32 << 10).decode().replace("\r\n", "\n")


def previous(media):
    raw = _read(media / SOURCE_ZIP, 1 << 20)
    _require(sha256(raw).hexdigest() == SOURCE_DIGEST, ERROR)
    with ZipFile(BytesIO(raw)) as shipping:
        return shipping.read("tool/lab/START.html").decode()


def _between(text, start, end):
    _require(text.count(start) == 1 and text.count(end) == 1, ERROR)
    return text[text.index(start) + len(start):text.index(end)]


def _program(js, release, kits, tools, manifests):
    # Use only the archived intake's exact receiver and grader identities. Its
    # release and unpacked file counts still describe the original order.
    line = next(s for s in js.splitlines() if s.startswith("const cfg = "))
    config = json.loads(line[len("const cfg = "):-1])
    config.update(source=PREVIOUS, kits=kits, lab=tools["Lab.pyz"], seat=tools["Seat.pyz"],
                  manifests={key: value[:16] for key, value in manifests.items()})
    js = replace_once(js, line, "const cfg = " + json.dumps(config, sort_keys=True) + ";")
    original = _between(js, "function match() {", "function orderInputs(){")
    js = replace_once(js, "function match() {" + original, fragment("js"))
    insert = json.dumps(list(TASKS.values()), ensure_ascii=False)
    for old, new in (
        (f'const version = "{PREVIOUS}";', f'const version = "{release}";'),
        ('학생별 마감판 ' + PREVIOUS, '갱신한 설치판 ' + release),
        ('r.release===version && r.action==="prepare"', 'r.release===cfg.source && r.action==="prepare"'),
        ('이번 버전의 verified/classroom/receipt.json', '갱신 전 학교판의 verified/classroom/receipt.json'),
        ('clearServer();match();', 'clearServer();resetKit();'),
        ('"restore","google"', '"restore",' + json.dumps(list(TASKS))[1:-1] + ',"google"'),
        ('if (edition==="google") practice.push', f'practice.push(...{insert});\n    if (edition==="google") practice.push'),
        ('edition==="google"?15:14', 'edition==="google"?18:17'),
        ('14:"외부 계정 연동"', '14:"갱신 후 확인",17:"외부 계정 연동"'),
        ('const row = {schema:"autograde.classroom-practice.v1"', 'const row = {...kitIdentity(),schema:"autograde.service-practice.v1"'),
        ('"schema release edition target dispatch_sha256', '"source_release kit_sha256 schema release edition target dispatch_sha256'),
        ('row.schema==="autograde.classroom-practice.v1"', 'row.schema==="autograde.service-practice.v1" && row.source_release===cfg.source && row.kit_sha256===cfg.kits[edition].sha256'),
        ('record={schema:"autograde.classroom-review.v2"', 'record={...kitIdentity(),schema:"autograde.service-review.v1"'),
        ('"서버 내부·HTTPS 각 8/8', 'cfg.source+" → "+version+" · "+names[edition], "서버 내부·HTTPS 각 8/8'),
    ):
        js = replace_once(js, old, new)
    _require('r.prepared_server_files===(r.edition==="standard"?505:506)' in js and
             'r.release === version' in js and js.count(PREVIOUS) == 1, ERROR)
    return js


def render(media, release, kits, tools, manifests):
    original = previous(media)
    body = original.replace("실습실 인수 점검", "갱신 후 실습실 점검").replace("tool/lab", "lab")
    body = replace_once(body, '<a href="../START.html" id="back">← 설치 안내</a>',
                        '<a href="Review.html" target="_blank" rel="noopener" id="back">전환 전후 비교 ↗</a>')
    body = replace_once(body, "전산 담당자와 교수자가 함께 진행합니다. 파일은 이 창에서만 읽습니다.",
                        "전산 담당자와 교수자가 함께 점검합니다. 파일은 이 창에서만 읽습니다.")
    body = replace_once(body, '<li>수령 자료</li>', '<li>수령과 갱신</li>')
    order = _between(body, '<section id="order">', '<section id="lesson" hidden>')
    body = replace_once(body, '<section id="order">' + order, fragment("html"))
    for tag in ("script", "style"):
        before = _between(body, "<" + tag + ">", "</" + tag + ">")
        after = (_program(before, release, kits, tools, manifests) if tag == "script"
                 else before + "\n" + fragment("css"))
        def pin(text):
            return b64encode(sha256(text.encode()).digest()).decode()
        body = replace_once(replace_once(body, pin(before), pin(after)), before, after)
    _require(body.count("<script>") == body.count("</script>") == 1 and
             body.count("<style>") == body.count("</style>") == 1 and 'href="../' not in body, ERROR)
    return body.encode()
