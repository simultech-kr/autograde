"""Rebuild the offline grading review from the nine reviewed aggregate files.

python3.12 -ISB scripts/build_python_grading_review.py \
    build/python-professor-check/cap25/results ../output/Autograde-Python-Grading-Review

The first argument can also be the extracted review itself. Use a new output path.
"""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
from string import Template
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ubuntu_rehearsal_report as reports

# Only aggregate records and synthetic screenshots from this specific trial are distributable.
INPUTS = {
    "std.json": "8aea7511548755fff10296496d359acb0ee5b7dcbf31b3d98a03860a76e5eecf",
    "four.json": "58ee126e0e6dfc1b387a003396abb3b9aa79ca1d820052317d7bdb58e33dee38",
    "google.json": "3bdc6c3a902aa040b0d333b26e17729e1126a7e350972a13f9bd975d7dc0fceb",
    "mac-new-std.json": "1618b4538ad47af9dcb21f6a55c76a81030ef0facd970aa5584c5bf274778225",
    "mac-new-google.json": "c83e6de2a20a19d0310277aae8bde0c3daef522c5a999044fd239100d4e4e4ca",
    "feedback.json": "689eeb68d23650a395860182b1f8c81f8fdc72f4557a4d8a9016e545d4d1417e",
    "ubuntu-web.json": "71c7fb702a15145917a33730e93a3811773d9def5cfced8b1456e268278ae32c",
    "workers.png": "4227e5393151ecfda071d21b41c6f69f62d405d56c411d4d1a56b8d99726d95e",
    "health.png": "dfe5fb0cc268b7152f7c88e6751845d63dc8b37555fd4592497115622f54fabf",
}
RUNS = [
    ("std", "표준판", 8, "첫 점검"),
    ("four", "표준판", 4, "첫 점검"),
    ("google", "Google 선택판", 4, "첫 점검"),
    ("mac-new-std", "표준판", 8, "추가 점검"),
    ("mac-new-google", "Google 선택판", 8, "추가 점검"),
]
LINKS = """
a{display:inline-flex;align-items:center;min-height:44px;font-weight:650;color:var(--blue,#195ab0);
text-underline-offset:.24em}a:focus-visible{outline:3px solid currentColor;outline-offset:2px}
nav{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 16px;margin-bottom:12px}
@media screen and (prefers-color-scheme:dark){a{color:#9fcdff}}
@media print{nav,a[download]{display:none}}
"""


def download(name, files, text):
    # Local file: links with download can open raw JSON instead in Chromium.
    data = b64encode(files[name]).decode("ascii")
    return f'<a download="{name}" href="data:application/octet-stream;base64,{data}">{text} (JSON)</a>'


def detail(document, files, source=None):
    nav = '<nav><a href="START.html">← 모의 수업 결과</a>'
    if source:
        nav += download(source, files, "설치 시험 기록 받기")
    return document.replace("</style>", LINKS + "</style>").replace("<main>", "<main>" + nav + "</nav>")


def home(files, data):
    metrics = data["std"]["runs"][0]["web_capacity"]
    feedback = data["feedback"]["metrics"]
    ubuntu = data["ubuntu-web"]
    events = ubuntu["first_wave_events"]
    rows = ""
    for key, edition, workers, group in RUNS:
        m = data[key]["runs"][0]["web_capacity"]
        rows += f"""<tr><th scope="row"><a href="{key}.html" aria-label="{edition} · {workers}개 · {group}">{edition} · {workers}개</a><small>{group}</small></th>
<td>{m['first_visible_seconds']['p95']:.2f}초</td><td>{m['final_visible_seconds']['p95']:.2f}초</td></tr>"""
    times = "".join(
        f'<tr><th scope="row">{label}</th><td>{metrics[phase+"_receipt_seconds"]["p95"]:.2f}초</td>'
        f'<td>{metrics[phase+"_visible_seconds"]["p95"]:.2f}초</td></tr>'
        for phase, label in (("first", "첫 제출"), ("final", "재제출"))
    )
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; form-action 'none'; base-uri 'none'">
<title>Python 모의 수업 결과 · Autograde</title>
<style>{reports.capacity.STYLE}{LINKS}
img{{display:block;max-width:100%;height:auto;border:1px solid var(--line);margin-top:12px}}
strong{{font-size:1.72rem;color:var(--good)}}article h2{{font-size:1.22rem}}
table{{margin:16px 0 8px}}th small{{display:block;color:var(--muted)}}
th a{{display:flex}} h1,h2{{text-wrap:balance}}.runs th:first-child{{width:44%}}.runs th{{padding-block:5px}}
.warning{{border-left:4px solid var(--warn);padding-left:16px}}
@media(max-width:440px){{.runs th:first-child{{width:42%}}table{{font-size:13px}}}}
</style></head><body>
<header><div class="flex"><b>Autograde</b><span>Python 수업 · 합성 데이터 · 내부 평가</span></div></header>
<main>
<h1>20명이 동시에 제출하면 어떻게 될까요?</h1>
<p>자전거 대여료 과제 · Apple Silicon Mac · 표준판 첫 점검 · 채점 작업자 8개</p>
<div class="grid"><article><h2>첫 제출과 재제출을 모두 확인했습니다</h2>
<strong>점수 조회 {metrics['portal_results']} / {metrics['submissions']}건</strong>
<p>먼저 접수번호를 받고 채점 후 같은 답안의 점수를 확인했습니다.</p>
<table aria-label="제출 요청부터 확인까지"><thead><tr><th scope="col">구분</th>
<th scope="col">접수 응답</th><th scope="col">점수 확인</th></tr></thead><tbody>{times}</tbody></table>
<p class="foot">각 열은 20명의 소요 시간을 짧은 순으로 정렬한 19번째 기록입니다.</p>
<a href="std.html">표준판 첫 점검 상세 보기</a></article>
<article><h2>교수자 피드백 후 다시 제출했습니다</h2><strong>60점 → 100점</strong>
<p>별도 모의 수업에서 교수자가 같은 항목을 틀린 {feedback['recipients']}명에게 한 번에 안내했습니다.
{feedback['acknowledgements']}명 모두 확인 후 준비된 수정 답안을 냈습니다. 교수자가 코드와 점수 변화 {feedback['followup_compared']}건을 대조했습니다.</p>
<p class="foot">자동화한 수업 절차입니다. 실제 학습 효과는 측정하지 않았습니다.</p>
<details><summary>피드백 확인 기록 보기</summary>
<p>중복 발송 요청 1건을 막았습니다. 다른 학생의 피드백 열람과 대리 확인 요청을 각각 20건 거절했습니다.</p>
{download("feedback.json", files, "집계 데이터 받기")}</details></article></div>
<p class="hint"><b>최신 점수와 이전 최고점</b>　첫 점검에서 10명의 점수가 오르고 10명은 내려갔습니다.
20명 모두 최신 제출본을 복원하고 이전 최고점과 대조했습니다.</p>
<section><h2>설치별로 점수를 확인하기까지</h2>
<p>각 행은 같은 Mac에 새로 설치해 시험한 별개 수업입니다. 수업마다 20명이 40건을 제출했습니다. 시간은 각 회차의 19번째 기록입니다.
추가 점검에서는 실패 단계를 더 자세히 기록하는 도구를 사용했습니다. 설치판을 선택하면 각 수업의 기록을 확인할 수 있습니다.</p>
<table class="runs" aria-label="학생 20명 중 19번째 점수 확인 시간"><thead><tr>
<th scope="col">설치판 · 작업자</th><th scope="col">첫 제출</th><th scope="col">재제출</th></tr></thead><tbody>{rows}</tbody></table>
<a href="compare.html">첫 점검에서 표준판 작업자 4개와 8개 비교</a>
<p class="foot">시험 중에 다른 작업도 실행했습니다. Google 선택판은 합성 계정으로 점검했습니다.
실제 Google 로그인과 Classroom 권한은 수업에 쓸 계정으로 확인해야 합니다.</p></section>
<section class="warning"><h2>Ubuntu 모의 시험은 시간 기준을 넘겼습니다</h2>
<p>Apple Silicon에서 x86-64를 에뮬레이션한 Ubuntu 24.04.5 서버에서 첫 제출 결과를 {ubuntu['threshold_seconds']}초 안에 모두 확인하지 못했습니다.
재제출은 진행하지 않았습니다. 실물 서버의 성능은 같은 과제로 별도 확인해야 합니다.</p>
<p>CPU {ubuntu['cpu']}개와 작업자 {ubuntu['workers']}개를 사용했습니다. 동시에 최대 {events['max_parallel']}건을 처리했습니다.
첫 제출 구간에 만든 채점 컨테이너 {events['counts']['create']}개는 모두 정리했습니다. 이 수치는 채점이 끝난 학생 수를 뜻하지 않습니다.</p>
{download("ubuntu-web.json", files, "Ubuntu 시험 기록 받기")}</section>
<details><summary>교수자 화면에서 채점 대기와 장애를 구별하는 방법</summary>
<p>아래는 운영 화면 예시입니다. 작업자 8개가 모두 정상이며 채점은 최대 4건씩 처리합니다.
대기 중인 3건은 자리가 비면 시작합니다. 접수번호를 받은 학생은 같은 답안을 다시 낼 필요가 없습니다.</p>
<img src="workers.png" alt="작업자 8개 가동, 동시 채점 4건, 실행 대기 3건">
<img src="health.png" alt="운영 상태 화면의 채점 작업자와 동시 채점 현황"></details>
<footer><p>실제 교내망과 실습실 좌석은 별도 검증이 필요합니다. 이번 결과는 기관의 운영 승인이나 품질 인증을 의미하지 않습니다.</p></footer>
</main></body></html>"""


def render(source):
    files = {}
    for name, digest in INPUTS.items():
        path = source / name
        if not path.exists():
            path = source / "summary" / name
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"점검한 파일과 일치하지 않습니다. {name}")
        files[name] = raw
    data = {name[:-5]: json.loads(raw) for name, raw in files.items() if name.endswith(".json")}
    template = (HERE / "ubuntu_rehearsal_report.html").read_text(encoding="utf-8")
    for key, edition, workers, group in RUNS:
        record = data[key]
        profile = {k: record[k] for k in reports.capacity.HASHES}
        profile.update(arch="arm64", image_platform="linux/arm64", workers=workers, require_stages=True,
                       require_restore=True, require_guidance=True)
        passed, summary = reports._summary(record, profile, 0)
        if not passed:
            raise ValueError(key)
        document = Template(template).substitute(
            title="모의 수업 통과", environment="Apple Silicon Mac", status="pass",
            release=f"{edition} · {group} · 작업자 {workers}개", summary=summary,
            action="기관의 Ubuntu 시험 서버와 실제 학생 좌석에서 같은 수업을 확인하세요.")
        files[key + ".html"] = detail(document, files, key + ".json").encode()
    comparison = reports.capacity.render_comparison(data["four"], data["std"])
    files["compare.html"] = detail(comparison, files).encode()
    files["START.html"] = home(files, data).encode()
    files["SHA256SUMS"] = "".join(
        f"{sha256(raw).hexdigest()}  {name}\n" for name, raw in sorted(files.items())
    ).encode()
    return files


def build(source, target):
    files = render(source)
    archive = target.with_name(target.name + ".zip")
    if archive.exists() or archive.is_symlink():
        raise FileExistsError(archive)
    target.mkdir()
    with ZipFile(archive, "x") as package:
        for name, raw in sorted(files.items()):
            with (target / name).open("xb") as output:
                output.write(raw)
            package.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    print(sha256(archive.read_bytes()).hexdigest(), archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    build(args.source, args.target)
