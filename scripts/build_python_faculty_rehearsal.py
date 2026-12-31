"""Prepare one *private* teaching PC from three pinned, separate handouts."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom_receiving as receiving, faculty_delivery
from scripts import build_professor_demonstration_4929 as demo
from scripts import build_python_score_walkthrough as scores
from scripts import build_python_acceptance as archive
from scripts.build_cohort_portable import _manifest
from scripts.build_professor_workshop import publish
from scripts.institution_packages import digest, require

RELEASE = demo.RELEASE
SCORES = "Python-Score-Review.html"
# Only the five reviewed synthetic captures from this installation may be projected.
REVIEWED = "c774924e108eac5b892ab4e341e163250407d0d03e4a1a0f7cf62dfadf1c26a4"
PANELS = Path(__file__).resolve().parents[1] / "docs/operations/python-review-1049-29"
GUIDE = Path(__file__).with_name("python_faculty_rehearsal.html")
TASKS = (
    ("점수 기준을 바꿔 보세요", "예시 화면에서 ‘교수자 정산’을 여세요. 최신 제출은 3차 코드와 60점, "
     "최고 점수는 2차 코드와 120점이 함께 선택되는지 비교하세요.", "점수 화면 열기", SCORES),
    ("학생처럼 코드를 고쳐 보세요", "화면 공유를 멈추고 ‘5분 모의 수업 시작’을 여세요. 예제만 실행한 뒤 모의 제출하고 "
     "‘한 줄 수정 적용’ 후 다시 제출하세요. 31분 요금과 점수가 어떻게 달라졌나요?",
     "교수자 실습 열기 · 정답 포함", "professor/START.html"),
    ("내 수업의 배점을 정하세요", "‘내 과제 만들기’에서 두 정수의 합을 고르세요. 배점을 70점과 30점으로 바꾼 뒤 "
     "‘모의 채점 열기 → 세 코드 실행’을 누르세요. 예시 오답의 예상 점수를 70점으로 바꾸고 다시 실행하세요.",
     "교수자 실습 열기 · 정답 포함", "professor/START.html"),
    ("학생에게 보낼 파일을 확인하세요", "두 정수의 합은 직접 만든 학생용 ZIP을 같은 편집기의 ‘배포 전 파일 확인’에서 대조하세요. "
     "아래 도구는 자전거 과제의 student 폴더에 있는 연습 ZIP 전용입니다. 미서명 시연본은 ‘파일 내용만 대조’를 선택하세요.",
     "자전거 과제 파일 확인", "VERIFY.html#student"),
)

# Use the same reviewed handouts. Exercise the student-facing practice and the
# instructor's editor directly, retaining the editor tab for the fourth task.
FACILITATED_TASKS = (
    TASKS[0],
    (TASKS[1][0], "화면 공유를 멈추세요. ‘예제만 실행’ 후 모의 제출하고 ‘한 줄 수정 적용’ 후 다시 제출하세요. "
     "31분 요금과 점수가 어떻게 달라졌나요?", "자전거 실습 열기 · 정답 포함", "professor/lab/practice.html"),
    (TASKS[2][0], "두 정수의 합을 고르고 배점을 70점과 30점으로 바꾸세요. ‘모의 채점 열기 → 세 코드 실행’ 후 "
     "예시 오답의 예상 점수를 70점으로 고쳐 다시 실행하세요. 다음 단계를 위해 편집기 탭을 열어 두세요.",
     "과제 편집기 열기 · 정답 포함", "professor/lab/MAKE-LESSON.html"),
    (TASKS[3][0], "3단계 편집기에서 ‘학생용 문제 미리보기’ 후 학생용 ZIP을 받아 ‘배포 전 파일 확인’으로 대조하세요. "
     "아래 도구는 student 폴더의 자전거 ZIP 전용입니다. 미서명 파일은 ‘파일 내용만 대조’를 선택하세요.",
     "기본 자전거 ZIP 확인", "VERIFY.html#student"),
)
DELIVERY_TASKS = (
    *FACILITATED_TASKS[:2],
    (TASKS[2][0], "두 정수의 합을 고르고 배점을 70점과 30점으로 바꾸세요. ‘모의 채점 열기 → 세 코드 실행’ 후 "
     "예시 오답의 예상 점수를 70점으로 고쳐 다시 실행하세요. 학생용 문제를 미리 보고 확인란을 선택한 뒤 "
     "교수자용 ZIP과 학생용 연습 ZIP을 모두 받으세요.", *FACILITATED_TASKS[2][2:]),
    (TASKS[3][0], "방금 받은 교수자용 ZIP과 학생용 ZIP을 차례로 고르세요. 문제와 시작 코드를 검토하고 "
     "‘학생용 파일 일치’가 보이면 학생용 파일만 저장해 전달하세요.",
     "저장한 ZIP 두 개 대조", "professor/lab/MAKE-LESSON.html#delivery"),
)
OUTCOMES = ("혼자 완료", "안내 후 완료", "다시 점검", "미확인")


def _controls(facilitated):
    if not facilitated:
        return dict(policy="", extra="", hint="", summary='<strong class="tally">항목 기록</strong>', controller="")
    css = GUIDE.with_suffix(".css").read_text(encoding="utf-8")
    script = GUIDE.with_suffix(".js").read_text(encoding="utf-8")
    pin = b64encode(sha256(script.encode()).digest()).decode()
    counts = "".join(f'<span>{label} <b data-count="{index}"></b></span>' for index, label in enumerate(OUTCOMES))
    summary = (
        '<section aria-labelledby="summary"><h2 id="summary">교수자 실습 기록</h2>'
        '<div role="status" aria-atomic="true" hidden>'
        f'<div class="counts">{counts}</div><p id="followup"></p></div>'
        '<noscript>자동 집계가 꺼져 있습니다. 각 단계의 표시를 확인하세요.</noscript>'
        '<p>교수자 연습 기록입니다. 실제 수업 환경 점검과 기관 도입 승인은 별도로 진행하세요.</p></section>'
        '<button type="button" id="print" hidden>기록 인쇄</button>')
    return dict(policy=f"script-src 'sha256-{pin}'; ", extra=css, summary=summary,
                hint='<span>화면 안내만 보고 진행했다면 ‘혼자 완료’, 진행자가 도왔다면 ‘안내 후 완료’를 고르세요.</span>',
                controller=f"<script>{script}</script>")


def landing(*, facilitated=False, visit=False, delivery=False) -> bytes:
    tasks = []
    outcomes = OUTCOMES if facilitated else OUTCOMES[:3]
    require(not delivery or visit, "저장한 파일 대조는 교수자 시연판에서 사용하세요.")
    steps = DELIVERY_TASKS if delivery else FACILITATED_TASKS if facilitated else TASKS
    for i, (title, help_text, link, href) in enumerate(steps, 1):
        choices = "".join(f'<label><input type="radio" name="task{i}" value="{n}"'
                          f'{" checked" if n == 3 else ""}>{option}</label>' for n, option in enumerate(outcomes))
        tasks.append(
            f'<article class="task" aria-labelledby="t{i}"><div><h2 id="t{i}">'
            f'<span class="number">{i:02d}</span>{escape(title)}</h2><p>{escape(help_text)}</p>'
            f'<a href="{escape(href)}" target="_blank" rel="noopener noreferrer">{escape(link)} ↗</a></div>'
            f'<fieldset><legend>{i}단계 진행 결과</legend><div class="choices">{choices}</div></fieldset></article>')
    release = faculty_delivery.RELEASE if delivery else RELEASE
    page = GUIDE.read_text(encoding="utf-8").replace("@@release@@", release).replace("@@tasks@@", "\n".join(tasks))
    if visit:
        require(facilitated and page.count("</header>") == 1, "교수자용 실습 화면을 확인하세요.")
        page = page.replace("</header>", '<a href="REPORT.html" target="_blank" rel="noopener noreferrer">'
                            '20명 동시 제출 결과 ↗</a></header>')
        page = page.replace("</style>", "header a{color:var(--accent);font-weight:700;text-underline-offset:.25em}"
                            "@media print{header a{display:none}}</style>")
    for name, value in _controls(facilitated).items():
        slot = f"@@{name}@@"
        require(page.count(slot) == 1, "교수자 기록 화면 구성 항목을 확인하세요.")
        page = page.replace(slot, value)
    style, = re.findall(r"<style>(.*?)</style>", page, re.S)
    page = page.replace("@@style@@", b64encode(sha256(style.encode()).digest()).decode())
    require("@@" not in page and page.count("<script") == int(facilitated) and len(tasks) == 4,
            "리허설 화면을 확인하세요.")
    return page.encode()


def approved_scores(folder):
    data = scores.render(folder, trial=True)
    require(digest(data) == REVIEWED, "검토한 합성 분반의 다섯 화면을 확인하세요.")
    return data


def _visit(files, output, check, *, delivery=False):
    """Hand only classroom materials to the professor, never the server installer."""
    from scripts import field_briefing

    selected = {k: v for k, v in files.items() if k.startswith("professor/") or
                k in {"student/" + receiving.STUDENT, "VERIFY.html", SCORES}}
    selected["START.html"] = landing(facilitated=True, visit=True, delivery=delivery)
    selected["REPORT.html"] = field_briefing.faculty_report()
    selected["README.md"] = (
        "# Autograde · Python 교수자용 시연 R10.49.29\n\n"
        "압축을 모두 풀고 [START.html](START.html)을 Chrome에서 여세요. 서버나 Python 설치 없이 실행됩니다. "
        "정답이 있으므로 교수자용 폴더 전체를 학생에게 보내지 마세요.\n\n"
        "1. 화면 공유는 [점수 비교](Python-Score-Review.html) 탭에서 시작하세요. "
        "자전거 요금 문제의 3차 60점과 2차 최고 120점은 시험용 학생의 예시입니다.\n"
        "2. 공유를 중지하고 시작 화면의 실습과 과제 편집을 진행하세요. "
        "표시한 결과는 탭을 닫기 전 시작 화면에서 인쇄하거나 PDF로 저장합니다.\n"
        "3. 기본 연습을 나눠 줄 때는 [내용 확인](VERIFY.html#student) 후 "
        "student/Autograde-Python-Lab.zip 한 파일만 전달하세요. "
        "직접 만든 과제는 편집기의 배포 전 파일 확인을 사용하세요.\n"
        "4. [20명 동시 제출 결과](REPORT.html)는 별도의 100점 과제로 학교 밖 시험 장비에서 측정한 결과입니다. "
        "학교 실습실 시험과 기관 승인은 별도입니다.\n\n"
        "공식 성적은 변경되지 않습니다. 이 폴더는 기관 내부 평가용 미서명 시연본입니다.\n"
    ).encode()
    if delivery:
        faculty_delivery.apply(selected)
    selected["SHA256SUMS"] = _manifest(selected)
    payload = archive._archive(selected)
    dest = output.with_name(output.name + ".zip")
    if not check:
        dest = demo.local._new(dest)
    publish(output, selected, check)
    if check:
        require(demo.local.local(dest, len(payload)) == payload, "교수자 시연 ZIP과 폴더를 대조하세요.")
    else:
        with TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "visit.zip"
            stage.write_bytes(payload)
            os.link(stage, dest)
    return dict(release=faculty_delivery.RELEASE if delivery else RELEASE,
                files=len(selected), sha256=digest(selected["SHA256SUMS"]),
                archive_sha256=digest(payload), signed=False, production_approved=False)


def build(source, panels, output, *, check=False, facilitated=False, visit=False, delivery=False):
    visit = visit or delivery
    facilitated = facilitated or visit
    spec = receiving.catalog(RELEASE)
    packages = receiving.kit.snapshot(source, spec.packages)
    files = {str(Path(spec.packages[name][1]) / name): data for name, data in packages.items()}
    with ZipFile(BytesIO(packages[spec.instructor])) as original:
        for item in original.infolist():
            if not item.is_dir():
                files["professor/" + item.filename] = original.read(item)
    require(files["professor/lab/bicycle-120/student/" + receiving.STUDENT] == packages[receiving.STUDENT],
            "학생용 실습 파일이 교수자용과 다릅니다.")
    with TemporaryDirectory() as temporary:
        folder = Path(temporary).resolve() / "verify"
        receiving.prepare(source, folder, edition=RELEASE)
        for name in ("VERIFY.html", spec.tool):
            files[name] = (folder / name).read_bytes()
    files["START.html"] = landing(facilitated=facilitated)
    files[SCORES] = approved_scores(panels)
    if facilitated:
        require(all(task[3].split("#")[0] in files for task in FACILITATED_TASKS),
                "교수자 기록 화면에 연결할 실습 파일을 확인하세요.")
    if visit:
        return _visit(files, output, check, delivery=delivery)
    files["README.md"] = ("# Python 교수자 리허설\n\n"
                          "이 폴더 전체는 교수자 전용입니다. [수업 리허설](START.html)에서 시작하세요. "
                          "[점수 비교](Python-Score-Review.html)는 인터넷 연결 없이 단독으로 열립니다.\n\n"
                          "기관 설치와 갱신은 전산 담당자용 [안내서](INSTALL.md)를 참고하세요. "
                          "파일 대조에는 별도 경로로 받은 같은 버전의 검증 도구를 사용하세요. "
                          "이 폴더의 검증 화면은 연습용이며 발행자 신원을 보장하지 않습니다.\n\n"
                          + demo.previous.asset("solution-review.md")).encode()
    with ZipFile(BytesIO(packages[receiving.UPDATE])) as update:
        files["INSTALL.md"] = update.read("README.md")
    files["SHA256SUMS"] = _manifest(files)
    publish(output, files, check)
    return dict(release=RELEASE, files=len(files), sha256=digest(files["SHA256SUMS"]),
                signed=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", required=True, type=Path, help="교수자·기관 ZIP 및 student 폴더")
    parser.add_argument("--panels", default=PANELS, type=Path, help="검토한 합성 화면 5개")
    parser.add_argument("--output", required=True, type=Path, help="교수자 전용 PC의 새 폴더")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--facilitated", action="store_true", help="교수자 진행 결과별 집계와 인쇄를 지원하는 관찰 화면 사용")
    parser.add_argument("--visit", action="store_true", help="실습과 20명 시험 결과를 담은 교수자 전용 폴더와 ZIP 생성")
    parser.add_argument("--delivery", action="store_true", help="교수자·학생용 ZIP 대조와 예제 표 검사를 포함한 시연판")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.panels, args.output, check=args.check,
                               facilitated=args.facilitated, visit=args.visit, delivery=args.delivery)))
    except (OSError, ValueError, demo.local.Stop) as exc:
        parser.error(str(exc))
