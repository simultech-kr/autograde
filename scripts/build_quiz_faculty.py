"""One self-contained instructor handout. No installer, account or service needed."""
from base64 import b64encode
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import classroom_quiz_policy as policy, pack_quiz_classroom as tour
from scripts.python_source_4930 import read, require

NAME = "Autograde-Python-Faculty-R10.49.44.html"
ASSETS = Path(__file__).resolve().parent / "quiz_handoff"


def _timings(base):
    """Read only the four immutable trials already reviewed by the Ubuntu release builder."""
    editions = ("standard", "google")
    require(sorted(policy.MEASUREMENTS.values()) == [4, 8], "작업자 4개와 8개 기록이 필요합니다.")
    approved = {}
    for pins, workers in policy.MEASUREMENTS.items():
        for edition, pin in zip(editions, pins, strict=True):
            raw = read(base / f"workers{workers}" / edition / "report.json", 65536)
            require(sha256(raw).hexdigest() == pin, "점수 조회 시간의 원본 기록을 확인하세요.")
            approved[edition, workers] = raw
    # Verify every digest before parsing even the first report. Reusing fixed
    # receipts avoids shipping the VM and distribution toolchain with this page.
    timings = {}
    for (edition, workers), raw in approved.items():
        record = json.loads(raw)
        run, = record["runs"]
        data = run["web_capacity"]
        require(record["kit_sha256"] == policy.QUIZ[edition] == tour.ARCHIVES[edition][1]
                and record["synthetic"] is True and record["production_approved"] is False
                and record["arch"] == "aarch64" and record["passed"] is True and run["passed"] is True
                and data["workers"] == workers and data["students"] == data["previous_verified"] == 20
                and data["portal_results"] == data["submissions"] == 40 and data["replays"] == 8,
                "시험한 서버 판과 작업자 수, 점수 조회 건수를 확인하세요.")
        timings[(edition, workers)] = [data[w + "_visible_seconds"]["max"] for w in ("first", "final")]
    return timings


def measurements():
    timings = _timings(ASSETS.parent / "distribution_inputs/classroom-4944")
    rows = []
    for edition, label in (("standard", "표준판"), ("google", "Google 연동판")):
        for workers in (4, 8):
            first, final = timings[(edition, workers)]
            rows.append(f'<tr><th scope="row">{label}</th><td>{workers}개</td>'
                        f'<td>{first:.3f}초</td><td>{final:.3f}초</td></tr>')
    return """<section id="measurement" aria-labelledby="timing-title">
<p class="kicker">수업 규모 · 개발팀 측정</p>
<h2 id="timing-title">20명이 동시에 제출하면 얼마나 기다리나요?</h2>
<p>모의 학생이 한 번씩 제출한 뒤 다시 제출했습니다. 네 가지 조건에서 각각 40건 모두 점수를 확인했습니다.
아래는 <strong>가장 오래 기다린 학생</strong>이 웹에서 점수를 조회할 때까지 걸린 시간입니다.</p>
<table><thead><tr><th scope="col">서버</th><th scope="col">작업자</th>
<th scope="col">첫 제출</th><th scope="col">재제출</th></tr></thead>
<tbody>""" + "".join(rows) + """</tbody></table>
<p>위 수업 화면과 별도로 진행한 서버 성능 시험입니다. 같은 학생의 최신 점수와 이전 최고점을 대조했습니다.
같은 요청을 조건별로 8번 다시 보내도 중복 접수가 없었습니다.</p>
<p class="muted">Ubuntu 24.04 ARM64 가상 머신 1대 · 8 vCPU · 메모리 8 GiB · 조건별 1회.
교내망 지연과 화면 표시 시간은 제외했습니다. 실제 수업 전에는 실습실에서 다시 확인하세요.
Google 연동판도 모의 계정으로 시험했습니다.</p>
<p><a href="#explore">예제로 돌아가기 ↑</a></p></section>"""


def faculty(table):
    page = tour.walkthrough()

    def replace(old, new):
        nonlocal page
        if page.count(old) != 1:
            raise ValueError("교수자 안내의 화면 구성을 확인하세요.")
        page = page.replace(old, new)

    def content(ext):
        return (ASSETS / ("explore." + ext)).read_text(encoding="utf-8")

    replace('<a href="START.html#course">수업 진행 순서로 돌아가기</a>',
            '<div class="row"><a href="#explore">예제 실행</a><a href="#class-tour">수업 시연</a>'
            '<a href="#measurement">20명 제출 결과</a></div>')
    replace('<a href="START.html#course">실습 점수 공개와 수업 종료 절차 보기 →</a>',
            '<a href="#measurement">20명 모의 수업 결과 확인 →</a>')
    replace('아래 코드로 바꾸세요.', '아래 코드로 바꾸세요. 시작 파일에 선언된 '
            '<code>THRESHOLD = 70</code>과 함수 선언은 그대로 두세요.')
    replace('<p>모의 수업을 캡처한 화면입니다. 실제 과제 등록과 제출은 시험 서버의 포털에서 진행하세요.</p>',
            content("html") + '<h2 id="class-tour">출제부터 코드 비교까지</h2>'
            '<p class="tour-note">모의 수업 화면 6장입니다. 실제 제출은 수업 포털에서 진행합니다. '
            '아래에 강사용 풀이가 있습니다. 학생 대상 화면 공유를 멈추고 확인하세요.</p>')
    replace('<footer>', table + '<footer>')
    for ext, key in (("js", "script"), ("css", "style")):
        original = tour.asset("tour.js" if ext == "js" else "style.css")
        combined = original + "\n" + content(ext)
        if ext == "js":
            combined = combined.replace("e.target.closest('textarea')", "e.target.closest('textarea,#explore')")
        replace(f"<{key}>{original}</{key}>", f"<{key}>{combined}</{key}>")
        old = ("'unsafe-inline'" if ext == "css" else
               "'sha256-" + b64encode(sha256(original.encode()).digest()).decode() + "'")
        new = "'sha256-" + b64encode(sha256(combined.encode()).digest()).decode() + "'"
        replace(f"{key}-src {old}", f"{key}-src {new}")
    return page.encode()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New HTML file")
    args = parser.parse_args()
    result = faculty(measurements())
    with args.output.open("xb") as fh:
        fh.write(result)
    print(sha256(result).hexdigest(), args.output.name, sep="  ")
