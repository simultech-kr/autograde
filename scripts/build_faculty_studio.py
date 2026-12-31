"""Build the offline instructor studio from the reviewed public Python lab and instructor editor."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import build_portal_delivery as delivery
    import portal_labs
    import render_faculty_capacity as capacity
finally:
    sys.path.pop(0)

sys.path.insert(0, str(HERE.parent / "src"))
try:
    from autograde.python_faculty_studio import (
        DRAFT_EDITOR, EDITOR, SEPARATOR, LEGACY_STUDIO_SHA256 as STUDIO_SHA256, _edit, _hash, compose,
    )
finally:
    sys.path.pop(0)

VERSION = "R10.35"
STUDIO_TOUR = "8d4d6b1b7a59084b830400afb7c9518d19688373edb914288532a825dbfd6700"


def _runtime(raw: bytes):
    # Only a reviewed, public student package supplies the runtime and the student shell.
    delivery._entry("student", raw, VERSION)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        page = archive.read(portal_labs.PAGE)
    page = portal_labs._amend(page, (
        ("공개 예제 3개를 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 학생 포털에서 이 과제를 여세요.",
         "공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 수업의 제출 안내를 확인하세요."),
        ("3. 학생 포털에서 공식 제출하기", "3. 공식 제출이 필요한 수업"),
        ("학생 포털에서 해당 과제의", "교수자가 웹 제출을 허용했다면 학생 포털에서 해당 과제의"),
        ("이 탭을 닫기 전 실습 종료를 누르세요.", "이 탭을 닫기 전 실습 종료를 누르세요. 공용 PC에서 학생 포털을 이용했다면 포털에서도 로그아웃하세요."),
    ))
    head, body = page.split(SEPARATOR)
    payload, tail = body.split(b"</script>", 1)
    data = json.loads(payload)
    del data["lessons"]
    if set(data) != {"version", "worker", "notices", "assets", "bridge", "pyodide"}:
        raise ValueError("공개 실습 환경 필드를 확인하세요.")
    data["studentShell"] = [b64encode(part).decode("ascii") for part in (head, tail)]
    return data


def render(editor: bytes, student: bytes) -> bytes:
    if sha256(editor).hexdigest() not in {EDITOR, DRAFT_EDITOR}:
        raise ValueError("검토한 원본 편집기를 선택하세요.")
    return compose(editor, _runtime(student), legacy=True)


def from_teacher(teacher: Path):
    raw = delivery._read(teacher.absolute(), delivery.RELEASES[VERSION]["instructor"][1])
    delivery._entry("instructor", raw, VERSION)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return render(archive.read("MAKE-LESSON.html"), archive.read("student/Autograde-Python-Lab.zip"))


def build(teacher: Path, output: Path):
    output = output.absolute()
    if output.suffix.lower() != ".html" or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("새 HTML 파일 경로를 지정하세요.")
    result = from_teacher(teacher)
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(result)
    return dict(sha256=sha256(result).hexdigest(), bytes=len(result), instructor_only=True)


def _home(page):
    page = _edit(page, "예제 12개 중 하나를 골라 문제와 힌트, 공개·비공개 테스트 배점을 바꾸세요.",
                 "예제 12개 중 하나를 고르거나 새 문제를 작성하세요. <strong>모의 채점 열기 → 세 코드 실행</strong>에서 "
                 "정답과 오답, 시작 코드를 확인하세요. 학생에게 공개할 내용을 미리 보고 확인한 후 "
                 "<strong>학생용 연습 ZIP 받기</strong>를 누르면 이 과제의 공개 예제만 배포할 수 있습니다. ")
    page = _edit(page, "과제 편집기에는 정답이 있습니다.",
                 "과제 편집기에서 내 문제를 만들고 모의 채점할 수 있습니다. 정답이 포함됩니다.")
    page = _edit(page, "같은 IP에서 60개 계정으로 실습 ZIP을 받고 두 번씩 제출했습니다. 접수, 채점 결과 공개, 학생 포털에서 점수를 확인하기까지의 시간을 따로 측정했습니다.",
                 "R10.35 시험 서버에서 모의 학생 60명이 두 번씩 제출했습니다. 한 대의 Mac에서 실습 ZIP 수령부터 "
                 "점수 조회까지 HTTPS 요청 시간을 측정했습니다. 실제 학교망과 학생 기기의 화면 표시 시간은 제외했습니다.")
    page = _edit(page, "학생용 실습 ZIP만 받기", "자전거 학생용 ZIP만 받기")
    page = _edit(page, "</main>", '<p class="muted">공용 PC에서 포털을 사용했다면 로그아웃하고 로그인 화면을 확인하세요. '
                 '탭을 닫아도 로그인이 남을 수 있습니다. 내려받은 파일도 직접 정리하세요.</p></main>')
    return page


def _bundle(teacher: Path, report: Path):
    raw = delivery._read(teacher.absolute(), delivery.RELEASES[VERSION]["instructor"][1])
    delivery._entry("instructor", raw, VERSION)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = {key: archive.read(key) for key in delivery.PREVIEWS[VERSION]}
    files["MAKE-LESSON.html"] = render(files["MAKE-LESSON.html"], files["student/Autograde-Python-Lab.zip"])
    files["START-HERE.html"] = _home(files["START-HERE.html"].decode()).encode()
    files["web-class.html"] = capacity.render(delivery._read(report.absolute(), 65536))
    return delivery._pack_preview(files)


def _draft_bundle(teacher: Path):
    """Upgrade only the home and editor of the verified, complete R10.35.1 demo."""
    previous = "R10.35.1"
    raw = delivery._read(teacher.absolute(), delivery.RELEASES[previous]["instructor"][1])
    delivery._entry("instructor", raw, previous)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sorted(archive.namelist()) != sorted(delivery.PREVIEWS[previous]):
            raise ValueError("교수자 시연 ZIP의 파일 구성이 일치하지 않습니다.")
        files = {key: archive.read(key) for key in delivery.PREVIEWS[previous]}
    sys.path.insert(0, str(HERE))
    try:
        import python_faculty_lesson
    finally:
        sys.path.pop(0)
    editor = python_faculty_lesson.render()
    if sha256(editor).hexdigest() != DRAFT_EDITOR:
        raise ValueError("작업본 기능이 포함된 검토 완료 편집기를 확인하세요.")
    files["MAKE-LESSON.html"] = render(editor, files["student/Autograde-Python-Lab.zip"])
    intro = "예제 12개 중 하나를 고르거나 새 문제를 작성하세요."
    files["START-HERE.html"] = _edit(files["START-HERE.html"].decode(), intro, intro +
        " 미완성 과제는 <strong>작업본 저장</strong>으로 암호화하고 <strong>파일 확인</strong>에서 "
        "방금 받은 파일을 선택하세요. 작업본(.agdraft)과 암호는 교수자만 따로 보관하세요.").encode()
    return delivery._pack_preview(files)


def _welcome(raw: bytes) -> bytes:
    """Put the walkthrough first. Retain the interactive exercise and original archive links."""
    page = raw.decode()
    page = _edit(page, 'Python 입문 · 교수자 시연', 'Python 입문 · 교수자 시연 R10.38')
    page = _edit(page, 'R10.35 시험 서버', 'R10.38 시험 서버')
    page = _edit(page, '모의 수업에서 촬영한 실제 포털 화면 · R10.34', '기존 수업 예시 · R10.34 화면')
    page = _edit(page, '<p><a href="PORTAL-TOUR.html">포털 수업 3분 둘러보기</a></p>', '')
    page = _edit(page, '<div class="flex"><a class="btn cta" href="Autograde-Python-Teaching.html">',
                 '<div class="flex start-actions"><a class="btn cta" href="PORTAL-TOUR.html">포털 수업 3분 둘러보기</a>'
                 '<a class="btn" href="Autograde-Python-Teaching.html">')
    page = _edit(page, '과제 편집기에서 내 문제를 만들고 모의 채점할 수 있습니다. 정답이 포함됩니다. 화면 공유를 멈춘 뒤 여세요.',
                 '내 수업 과제 만들기는 정답이 포함된 교수자용 편집기를 엽니다. 화면 공유를 먼저 멈추세요.')
    page = _edit(page, '</style>', '''
.hero .start-actions {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}
.hero .start-actions a.btn {font-size:15px;text-align:center;padding:10px 7px;min-height:46px}
.start-actions a:focus-visible {outline:3px solid var(--brand);outline-offset:4px}
@media(max-width:610px),(min-width:791px) and (max-width:1120px){
  .hero .start-actions{grid-template-columns:repeat(2,minmax(0,1fr))}
  .start-actions a:first-child{grid-column:1/-1}
}
@media(max-width:410px){.hero .start-actions{grid-template-columns:minmax(0,1fr)}}
</style>''')
    for tag in ("script", "style"):
        _, body = page.split(f"<{tag}>")
        inline, _ = body.split(f"</{tag}>")
        page = _edit(page, tag + "-src 'unsafe-inline'", tag + "-src '" + _hash(inline) + "'")
    return page.encode()


def _installed_bundle(teacher: Path, tour: Path, report: Path) -> bytes:
    """Keep the reviewed executable pages, notices and student example untouched."""
    previous = delivery.DRAFT_RELEASE
    raw = delivery._read(teacher.absolute(), delivery.RELEASES[previous]["instructor"][1])
    delivery._entry("instructor", raw, previous)
    view = delivery._read(tour.absolute(), 2 << 20)
    if sha256(view).hexdigest() != STUDIO_TOUR:
        raise ValueError("R10.38 수업 시연 화면을 확인하세요.")
    evidence = delivery._read(report.absolute(), 65536)
    if capacity._profile(evidence)[0] != "R10.38":
        raise ValueError("R10.38 동시 제출 시험 결과를 선택하세요.")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = {name: archive.read(name) for name in delivery.PREVIEWS[previous]}
    if sha256(files["MAKE-LESSON.html"]).hexdigest() != STUDIO_SHA256:
        raise ValueError("포털에서 제공하는 모의 채점 편집기와 다릅니다.")
    files["START-HERE.html"] = _welcome(files["START-HERE.html"])
    files["PORTAL-TOUR.html"] = view
    files["web-class.html"] = capacity.render(evidence)
    return delivery._pack_preview(files)


def bundle(teacher: Path, report: Path | None, output: Path, *, tour: Path | None = None):
    if tour is not None:
        if report is None:
            raise ValueError("R10.38 동시 제출 시험 결과가 필요합니다.")
        result, release = _installed_bundle(teacher, tour, report), "R10.38"
    elif report is None:
        result, release = _draft_bundle(teacher), delivery.DRAFT_RELEASE
    else:
        result, release = _bundle(teacher, report), "R10.35.1"
    entry = delivery._entry("instructor", result, release)
    output = output.absolute()
    if output.name != entry["name"] or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("새 교수자 시연 ZIP의 이름과 경로를 확인하세요.")
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(result)
    return entry


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--teacher", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--report", type=Path, help="60명 웹 제출 시험 기록을 지정하면 교수자 시연 ZIP을 생성합니다.")
    modes.add_argument("--drafts", action="store_true", help="R10.35.1 교수자 ZIP에 암호화 작업본 기능을 추가합니다.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--studio-tour", type=Path, help="R10.38 교수자 안내 화면을 --report와 함께 지정합니다.")
    opts = parser.parse_args()
    if opts.studio_tour and not opts.report:
        parser.error("--studio-tour requires --report")
    try:
        result = (bundle(opts.teacher, opts.report, opts.output, tour=opts.studio_tour) if opts.report is not None or opts.drafts
                  else build(opts.teacher, opts.output))
        print(json.dumps(result))
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
