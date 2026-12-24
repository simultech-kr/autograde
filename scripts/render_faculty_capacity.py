"""Render a verified, release-specific synthetic web classroom without account data."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys

if __package__:
    from .installation_review.kit import _read
    from .build_installation_review import _publish
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from installation_review.kit import _read
    from build_installation_review import _publish


CAPACITY = runpy.run_path(str(Path(__file__).resolve().with_name("render_python_capacity.py")))
KIT = "cef5def4adee5cd9b5d2c7044144f8666de25ab6f17fd2f0299919781a5f7493"
RUNNER = "b4a4fd3abb7bbd82738c691c45cf35426a900f6ed631658bb828f431260f6d64"
REPORT = "aea7e5ba22ef4aa166a0094479a4e851e1a8d34d9ccc10d967763849cbff2b5f"
IMAGE = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
DRAFT_KIT = "1a2da37fb68813e0bf3aca106abd97f89368747287b4a96f9c98094e83a0330e"
DRAFT_RUNNER = "c094cc80abf22c4041778d3c11d3a4e3060c2ca94dd8bbbb4dfae99b9aae6c81"
DRAFT_REPORT = "6a18f2ad8aa76c4290b020d629db04d671a9f644a750eb38b3ce66a20c34898d"
STOP_KIT = "39c34287dd8ad88161106f0cde92162e1e6559a6078dffe1eab47c97629e8948"
STOP_RUNNER = "9efce4dce12dd4e6af1814d6f0c5af64d3bfe9a4649a0b7cf16793778e61acaf"
STOP_REPORT = "eab5ed613bb23ce3a06c010b389497bd994788adaacf49fedde095a0cfe5fdfc"
STUDIO_KIT = "0a1dbed2e923d268f9ef8adba9c71b2365a0b52f468279689aa6599c7bbdfd24"
STUDIO_RUNNER = "7ca800c110a46ea562e3a7d26f1937f2378ce5a7e1c021c7c01e6d3edf227512"
STUDIO_REPORT = "2c5337fe0bea6f062fe3b3084088826913bd4c1b4dd8034759bcf17a66550903"
SEMESTER_KIT = CAPACITY["SEMESTER_KIT"]
SEMESTER_RUNNER = CAPACITY["SEMESTER_RUNNER"]
SEMESTER_REPORT = "2f0698f283f985bf0c885929caa7a608b53734357c162fe6115c3bb836118b19"
RECOVERY_KIT = CAPACITY["RECOVERY_KIT"]
RECOVERY_RUNNER = CAPACITY["RECOVERY_RUNNER"]
RECOVERY_REPORT = "eca3b70eeb065e3bef6ba7a5a35ca1db3cb98ee2b19ab5dbcfd4e83d8b1a7e53"
RESUME_KIT = CAPACITY["RESUME_KIT"]
RESUME_RUNNER = CAPACITY["RESUME_RUNNER"]
RESUME_REPORT = "c887dbc9e03b0d8a2ebac5b2eb6ce7e784bb832377b5ee0052befb9855fb2c26"


def _profile(data):
    digest = sha256(data).hexdigest()
    if digest == RESUME_REPORT:
        return "R10.41", RESUME_KIT, RESUME_RUNNER, digest
    if digest == RECOVERY_REPORT:
        return "R10.40", RECOVERY_KIT, RECOVERY_RUNNER, digest
    if digest == SEMESTER_REPORT:
        return "R10.39", SEMESTER_KIT, SEMESTER_RUNNER, digest
    if digest == STUDIO_REPORT:
        return "R10.38", STUDIO_KIT, STUDIO_RUNNER, digest
    if digest == STOP_REPORT:
        return "R10.37", STOP_KIT, STOP_RUNNER, digest
    if digest == DRAFT_REPORT:
        return "R10.36", DRAFT_KIT, DRAFT_RUNNER, digest
    if digest == REPORT:
        return "R10.35", KIT, RUNNER, digest
    raise ValueError("검증된 웹 제출 시험 원본을 선택하세요.")


def render(data: bytes) -> bytes:
    # Verify the exact report and independently check the closed aggregate schema.
    release, kit, runner, digest = _profile(data)
    record, m, local = CAPACITY["validate"](data, kit, runner)
    checks = record["runs"][0]["checks"]
    required = CAPACITY["WEB_CHECKS"] | {"browser_practice"}
    semester = ""
    if release in ("R10.39", "R10.40", "R10.41"):
        required.add("semester_checker")
        semester = "<li>정산 기준별로 파일 대조 도구를 내려받아 성적표와 제출물에 연결된 검증값을 확인했습니다.</li>\n"
    if (record["image_sha256"] != IMAGE
            or record["os"] != "Darwin" or record["arch"] != "arm64" or m["students"] != 60
            or set(checks) != required):
        raise ValueError(f"{release} 웹 제출 시험 원본을 확인하세요.")
    rows = []
    for key, label, stage in CAPACITY["WEB_TIMES"]:
        timing = m[key]
        rows.append(f'<tr><th scope="row">{label} · {stage}</th>'
                    f'<td>{timing["p95"]:.3f}초</td><td>{timing["max"]:.3f}초</td></tr>')
    timings = []
    for stage, label in (("first", "첫 제출"), ("final", "재제출")):
        received, visible = (m[f"{stage}_{metric}_seconds"]["p95"] for metric in ("receipt", "visible"))
        timings.append(f'<div class="timing"><b>{label}</b><div><span>접수까지</span>'
                       f'<strong>{received:.3f}초</strong></div><div><span>점수 확인까지</span>'
                       f'<strong>{visible:.3f}초</strong></div></div>')
    css_hash = b64encode(sha256(CSS.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{css_hash}'; base-uri 'none'; form-action 'none'">
<title>Python 수업 동시 제출 결과 · Autograde {release}</title><style>{CSS}</style></head>
<body><main><header><strong><mark aria-hidden="true">&gt;_</mark>Autograde</strong><span>Python 수업 · 교수자용<br>기관 평가판 {release}</span></header>
<span class="tag">모의 수업 · {len(checks)}개 항목 통과</span>
<h1>모의 학생 {m["students"]}명의 웹 제출 {m["web_submissions"]}건을 모두 채점했습니다</h1>
<p>같은 과제에 모의 학생들이 동시에 답안을 냈습니다. 첫 점수를 확인한 뒤 모두 다시 제출했고,
각 계정에서 최신 점수와 이전 최고점을 대조했습니다.</p>
<h2>제출하면 점수는 언제 확인할 수 있나요?</h2>
<div class="sheet">{''.join(timings)}</div>
<p class="small">각 단계에서 60명 중 57명 이상이 표시한 시간 안에 응답을 받았습니다(P95).
두 시간 모두 답안 전송부터 측정했습니다. 점수 확인 시간에는 접수와 채점, 학생 포털의 조회 간격이 포함됩니다.</p>

<h2>다시 제출해서 점수가 내려가면 어떻게 되나요?</h2>
<div class="sheet"><table aria-label="재제출 후 학생 점수와 정산 기준">
<thead><tr><th scope="col">모의 학생</th><th scope="col">첫 제출</th><th scope="col">최신 점수</th><th scope="col">최고점</th></tr></thead>
<tbody><tr><th scope="row">상승 {m["improved"]}명</th><td>60점</td><td>100점</td><td><b>100점</b></td></tr>
<tr><th scope="row">하락 {m["regressed"]}명</th><td>100점</td><td>60점</td><td><b>100점</b></td></tr></tbody></table></div>
<p class="small">교수자는 학기 정산에서 최신 점수와 최고점 중 하나를 선택할 수 있습니다.
두 기준으로 각각 성적표 CSV와 제출 코드 ZIP을 받아 선택한 점수와 코드가 일치하는지 확인했습니다.</p>

<h2>함께 확인한 항목</h2>
<ul><li>모의 학생 {m["practice_downloads"]}명이 받은 연습 ZIP이 교수자가 배포한 파일과 일치했습니다.</li>
{semester}<li>같은 요청을 {m["replays"]}번 다시 보내도 중복 접수되지 않았습니다.</li>
<li>다른 학생의 결과를 요청한 {m["cross_student_denials"]}건이 거절됐고, 참여자 {m["verified_logouts"]}명 모두 로그아웃했습니다.</li></ul>

<details><summary>단계별 응답 시간과 최대 대기 시간 보기</summary>
<table aria-label="단계별 응답 시간"><thead><tr><th scope="col">단계</th><th scope="col">P95</th><th scope="col">최대</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="small">접수는 전송부터 접수 응답까지, 결과 공개는 서버 접수부터 점수 공개까지,
점수 확인은 전송부터 학생용 API가 점수를 반환할 때까지 측정했습니다. 최대는 가장 오래 걸린 한 명의 기록입니다.
웹 요청 제한에 따른 재시도 {m["retries"]["web_429"]}회, 제출 서버 응답 지연에 따른 재시도 {m["retries"]["web_busy"]}회가 있었습니다.</p></details>
<footer><p><b>시험 범위</b> · 한 대의 Mac에서 모의 계정의 HTTPS 요청을 재현한 결과입니다.
실제 학생 PC의 화면 표시 시간과 교내망 지연은 포함되지 않습니다. 수업 전 학교 장비와 네트워크에서
다시 확인하세요. 수용 인원과 응답 시간 보장, 운영 승인은 별도입니다.</p>
<p>{local:%Y. %m. %d. %H:%M} 한국 시각 · macOS arm64 · Python {record["python"]} · 채점기 Linux arm64 · 작업자 {m["workers"]}개</p>
<details><summary>시험 기록과 설치 파일 대조용 SHA-256</summary>
시험 기록<code>{digest}</code>기관 설치본<code>{kit}</code>점검 도구<code>{runner}</code>채점 이미지<code>{IMAGE}</code>
</details></footer></main></body></html>
""".encode()


CSS = """
:root{color-scheme:light dark;--ink:#172539;--sub:#485e73;--line:#d0dde4;--paper:#fff;--bg:#f1f5f8;
--mark:#036454;--pad:#e0f4ed;--blue:#214db2}
@media(prefers-color-scheme:dark){:root{--ink:#edf5fc;--sub:#b3c4d5;--line:#39495c;--paper:#172437;
--bg:#0e1928;--mark:#76dbc5;--pad:#133e3b;--blue:#a0beff}}
*{box-sizing:border-box}
body{margin:0;font:16px/1.6 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;
color:var(--ink);background:var(--bg);word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:940px;margin:0 auto;padding:0 24px 32px}
header,.timing{display:flex;gap:12px;align-items:center}
header{padding:20px 0;border-bottom:1px solid var(--line);justify-content:space-between;color:var(--sub);font-size:.88rem}
header strong{font-size:1.18rem;color:var(--ink)}
header span{text-align:right}
mark{background:var(--blue);color:var(--paper);font:bold 1rem monospace;display:inline-block;margin-right:7px;
padding:6px;border-radius:5px}
h1,h2,p{margin:0}
h1{font-size:clamp(1.6rem,4vw,2.4rem);letter-spacing:-.06em;line-height:1.3;margin-bottom:9px}
h2{font-size:1.18rem;letter-spacing:-.035em;margin:24px 0 8px}
p,.timing span{color:var(--sub)}
.tag{display:inline-block;background:var(--pad);color:var(--mark);font-weight:700;border-radius:5px;
font-size:.88rem;padding:3px 10px;margin:24px 0 10px}
.sheet{border:1px solid var(--line);border-radius:12px;background:var(--paper);padding:0 20px;margin-bottom:10px}
.timing{padding:15px 0}
.timing+.timing{border-top:1px solid var(--line)}
.timing b{flex:1}
.timing div{flex:2}
.timing strong{font-size:clamp(1.2rem,3vw,1.75rem);display:block;color:var(--blue);line-height:1.35}
.timing div:last-child strong{color:var(--mark)}
.timing span,.small,footer,summary{font-size:.9rem}
table{width:100%;border-collapse:collapse;text-align:right}
th,td{padding:9px 4px}
th:first-child{text-align:left}
td,tbody th{border-top:1px solid var(--line)}
td{white-space:nowrap}
thead{color:var(--sub);font-size:.9rem}
ul{margin:0;padding:0 0 0 1.2rem}
li{margin:5px 0}
details,footer{border-top:1px solid var(--line);margin-top:18px;padding-top:14px}
summary{cursor:pointer;font-weight:700;color:var(--blue)}
summary:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
details table{font-size:.92rem;margin-top:10px}
code{word-break:break-all;display:block;margin:0 0 8px;color:var(--sub)}
footer b{color:var(--ink)}
@media(max-width:520px){main{padding-inline:14px}.sheet{padding:0 9px}
.timing{gap:4px}.timing b{font-size:.86rem}.timing span,thead,details table{font-size:.78rem}
.timing strong{font-size:1.02rem}table{font-size:.89rem}th,td{padding:8px 3px}header{font-size:.77rem}
header strong{white-space:nowrap;font-size:1rem}}
@media print{body{font-size:11pt;background:white;color:black;--ink:black;--sub:#222;--paper:white;
--mark:#004437;--blue:#1a3580;--line:#aaa}main{padding:0}header{padding:0 0 6px}.tag{margin:8px 0}
.sheet,footer,h2{break-inside:avoid}h2{break-after:avoid;margin-top:12px}details:not([open]){display:none}}
"""


def build(report: Path, output: Path):
    output = output.absolute()
    if output.suffix != ".html" or os.path.lexists(output):
        raise ValueError("새 HTML 경로를 지정하세요.")
    data = _read(report, 32768)
    content = render(data)
    _publish(output, content)
    return dict(sha256=sha256(content).hexdigest(), release=_profile(data)[0], synthetic=True, production_approved=False)


if __name__ == "__main__":
    parser = CAPACITY["Arguments"](allow_abbrev=False, description="검증된 웹 동시 제출 시험을 교수자용 HTML로 저장합니다.")
    parser.add_argument("--report", type=Path, required=True, help="검증한 웹 동시 제출 시험 JSON")
    parser.add_argument("--output", type=Path, required=True, help="새 HTML 파일 경로")
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (ValueError, OSError):
        parser.error("invalid input")
