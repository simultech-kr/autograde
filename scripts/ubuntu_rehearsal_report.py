"""An offline, instructor-readable summary of an institutional web rehearsal."""
from datetime import datetime, timedelta, timezone
from html import escape
import json
import os
from pathlib import Path
import re
from string import Template
import sys
from zipfile import ZipFile

if __package__:
    from . import python_capacity_review as capacity
else:
    import python_capacity_review as capacity


# Includes the teaching and handoff checks that are optional in older or IDE runs.
REQUIRED = set("""teaching practice case_resolved cafe_fresh term_fresh term_schedule_fresh semester_checker
    table_authoring precheck_lesson portal_practice browser_practice web_submission receipt_feedback
    grading_progress workshop_catalog web_results_scope direct_claim_route grade_withdrawn access_review
    tls_portal student_attempts""".split())
RETRY = "같은 버전의 시험 묶음에서 3단계를 다시 실행하세요. 새 결과 폴더에 점검 기록이 생성되는지 확인하세요."


def _verified(data, profile):
    route, m, _ = capacity._validate(data)
    if not (route == "web_capacity" and m["students"] == 20 and m["workers"] == profile["workers"]
            and REQUIRED <= data["runs"][0]["checks"].keys()
            and all(data[k] == profile[k] for k in (*capacity.HASHES, "image_platform", "arch"))):
        raise ValueError
    if profile["arch"] == "x86_64":
        if not re.fullmatch(r"Ubuntu 24\.04(?:\.\d+)? LTS", data["os"]):
            raise ValueError
    elif data["os"] != "Darwin":
        raise ValueError
    return m


def _summary(data, profile, status):
    if isinstance(data, dict) and data.get("passed") is False and data.get("synthetic") is True:
        stage = data.get("failed_stage")
        if isinstance(stage, str) and stage in profile["guidance"]:
            return False, "<h2>담당자 확인 사항</h2><p>" + escape(profile["guidance"][stage]) + "</p>"
    if status != 0:
        raise ValueError
    m = _verified(data, profile)
    start = datetime.fromisoformat(data["started_utc"]).astimezone(timezone(timedelta(hours=9)))
    timings = ""
    for wave, title in capacity.WAVES.items():
        seconds = m[wave + "_visible_seconds"]
        timings += f"""<tr><th scope="row">{title}</th>
<td>{seconds['p95']:.2f}초</td><td>{seconds['max']:.2f}초</td></tr>"""
    # Copy only constrained numeric values. Do not echo input text, including failure logs.
    return True, f"""
<p>시험 시작 {start:%Y.%m.%d %H:%M} KST · 채점 작업자 {m['workers']}개</p>
<dl>
<div><dt>모의 학생</dt><dd>{m['students']}명</dd></div>
<div><dt>공식 제출</dt><dd>{m['web_submissions']}건</dd></div>
<div><dt>점수 조회</dt><dd>{m['portal_results']}건</dd></div>
</dl>
<section><h2>학생이 점수를 확인하기까지</h2>
<p>제출 요청을 보낸 순간부터 학생 포털에서 결과를 읽을 때까지 측정했습니다.</p>
<table><thead><tr><th scope="col">제출 순서</th><th scope="col">19번째 학생</th>
<th scope="col">마지막 학생</th></tr></thead><tbody>{timings}</tbody></table>
<p>각 회차에서 대기 시간이 짧은 순서로 19번째와 20번째 기록을 표시합니다.
요청 제한이나 서버 혼잡으로 자동 재시도한 횟수는 총 {sum(m['retries'].values())}회입니다.</p></section>
<section><h2>과제와 성적 확인</h2>
<ul><li>학기 과제 가져오기와 주간 일정을 확인하고 {m['practice_downloads']}명이 실습을 받았습니다.</li>
<li>재제출 후 점수가 오른 {m['improved']}명과 내려간 {m['regressed']}명의 이전 점수를 대조했습니다.</li>
<li>최신 점수와 최고점 기준으로 각각 성적표와 제출 코드를 확인했습니다.</li>
<li>다른 학생의 결과 조회가 거부됐고 {m['verified_logouts']}명 모두 로그아웃했습니다.</li></ul></section>"""


def render(path, profile, template, status):
    try:
        passed, summary = _summary(capacity._load(path), profile, status)
    except (OSError, ValueError, TypeError, OverflowError):
        passed = False
        summary = ("<h2>점검 결과를 확인할 수 없습니다</h2><p>실행 종료 상태, 설치본과 장비 종류, "
                   "제출 건수 또는 필수 시험 기록을 확인하세요.</p>")
    mac = profile["arch"] == "arm64"
    env = "Apple Silicon Mac · 시연용 임시 서버" if mac else "Ubuntu 24.04 · x86-64 시험 대상"
    action = ("기관의 Ubuntu 시험 서버와 실제 학생 좌석에서 같은 수업을 확인하세요." if mac
              else "설치 안내서로 시험 서버를 준비하고 실제 좌석에서 모의 계정으로 과제 수령과 제출을 확인하세요.")
    html = Template(template).substitute(
        release=escape(profile["release"]), environment=env, status="pass" if passed else "check",
        title="모의 수업 통과" if passed else "확인 필요", summary=summary,
        action=action if passed else RETRY)
    return passed, html


def main():
    if len(sys.argv) != 3:
        sys.exit("START.html의 모의 수업 실행 명령을 사용하세요.")
    folder = Path(sys.argv[1]).absolute()
    try:
        if folder.resolve(strict=True) != folder:
            raise ValueError
        with ZipFile(sys.argv[0]) as archive:
            passed, html = render(folder / "result.json", json.loads(archive.read("profile.json")),
                                  archive.read("report.html").decode(), int(sys.argv[2]))
        target = folder / "result.html"
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(html)
    except (OSError, ValueError):
        sys.exit("결과 화면을 저장하지 못했습니다. 새 결과 폴더와 쓰기 권한을 확인하세요.")
    print(("모의 수업 통과" if passed else "확인 필요") + " · " + str(target))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
