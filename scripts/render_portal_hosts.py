"""Compare two reviewed R10.35 web-class reports without copying student data."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import runpy


_faculty = runpy.run_path(str(Path(__file__).resolve().with_name("render_faculty_capacity.py")))
CAPACITY = _faculty["CAPACITY"]
KIT, RUNNER, IMAGE, MAC_REPORT = (_faculty[key] for key in ("KIT", "RUNNER", "IMAGE", "REPORT"))


def _checked(data: bytes, digest: str, *, mac: bool):
    if len(data) > 32768 or sha256(data).hexdigest() != digest:
        raise ValueError("시험 기록의 SHA-256을 확인하세요.")
    record, metrics, local = CAPACITY["validate"](data, KIT, RUNNER)
    trial = record["runs"][0]
    # The verifier already restricts Linux to Ubuntu 24.04.x LTS. Deployment
    # as a VM is attested by the caller's reviewed digest, not the OS string.
    if (record["arch"] != ("arm64" if mac else "aarch64")
            or record["image_sha256"] != IMAGE or metrics["students"] != 60
            or set(trial["checks"]) != CAPACITY["WEB_CHECKS"] | {"browser_practice"}
            or any(metrics[k]["max"] > trial["seconds"] for k, *_ in CAPACITY["WEB_TIMES"])
            or any(metrics[f"{phase}_visible_seconds"][stat] < metrics[f"{phase}_receipt_seconds"][stat]
                   for phase in ("first", "final") for stat in ("p95", "max"))):
        raise ValueError("R10.35의 두 환경에서 60명씩 완료한 웹 제출 시험이 필요합니다.")
    return record, metrics, local


def _host(name, record, m, local):
    os_name = "macOS" if record["os"] == "Darwin" else record["os"]
    retry = m["retries"]
    return f"""<article><h2>{name} <span>arm64</span></h2>
<dl><div><dt>첫 제출</dt><dd>{m["first_visible_seconds"]["p95"]:.3f}초</dd></div>
<div><dt>재제출</dt><dd>{m["final_visible_seconds"]["p95"]:.3f}초</dd></div></dl>
<p>{os_name} · Python {record["python"]}<br>{local:%Y. %m. %d. %H:%M} 시작 (한국 시각)</p>
<p>재시도 &nbsp; 요청 제한 {retry["web_429"]}회 · 서버 지연 {retry["web_busy"]}회</p></article>"""


def render(mac: bytes, ubuntu: bytes, ubuntu_sha256: str) -> bytes:
    left = _checked(mac, MAC_REPORT, mac=True)
    right = _checked(ubuntu, ubuntu_sha256, mac=False)
    # Both records must match the verifier's exact counts for the same class size.
    m = left[1]
    rows = []
    for key, phase, step in CAPACITY["WEB_TIMES"]:
        cells = "".join(f'<td>{t["p95"]:.3f}초 <small>최대 {t["max"]:.3f}초</small></td>'
                        for t in (m[key], right[1][key]))
        attr = ' class="focus"' if key.endswith("_visible_seconds") else ""
        rows.append(f'<tr{attr}><th scope="row"><span>{phase}</span>{step}</th>{cells}</tr>')
    hashes = "".join(f"<p>{label}<code>{pin}</code></p>" for label, pin in (
        ("Mac 시험 기록", MAC_REPORT), ("Ubuntu VM 시험 기록", ubuntu_sha256),
        ("기관 설치본", KIT), ("점검 도구", RUNNER), ("채점 이미지", IMAGE)))
    style_hash = b64encode(sha256(CSS.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{style_hash}'; base-uri 'none'; form-action 'none'">
<title>Python 수업 웹 제출 · Mac과 Ubuntu VM 시험 기록 · Autograde R10.35</title><style>{CSS}</style></head>
<body><main><header><b><mark aria-hidden="true">&gt;_</mark>Autograde</b><span>기관 평가판 R10.35<br>Python 수업 · 모의 시험</span></header>
<h1>60명이 동시에 제출하면 언제 점수를 볼 수 있나요?</h1>
<p>각 환경에서 모의 학생 60명이 같은 과제를 두 번 제출했습니다. 학생 포털에서 환경별로
<b>{m["portal_results"]}건</b>의 공개 점수와 제출 이력을 모두 확인했습니다.</p>
<h2>답안 전송부터 점수 확인까지 · P95</h2>
<div class="hosts">{_host("Mac", *left)}{_host("Ubuntu VM", *right)}</div>
<p class="note">P95는 각 단계에서 60명 중 57명 이상이 응답을 받은 시간입니다. 점수 확인에는 접수, 채점,
학생 포털의 조회 간격이 포함됩니다. 실제 브라우저의 화면 표시 시간은 측정하지 않았습니다.</p>
<h2>로그인부터 재제출까지</h2>
<table aria-label="각 단계의 P95와 최대 응답 시간"><thead><tr><th scope="col">학생이 한 일</th>
<th scope="col">Mac · P95</th><th scope="col">Ubuntu VM · P95</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="note">접수와 점수 확인은 답안을 보낸 순간부터, 결과 공개는 서버가 접수한 순간부터 측정했습니다.
단계별 시간을 더하면 중복됩니다. 각 환경에서 {m["practice_downloads"]}명이 내려받은 연습 ZIP이 배포 원본과 일치했습니다.</p>
<h2>다시 낸 답안의 점수가 내려가면 어떻게 정산하나요?</h2>
<p>각 환경에서 {m["regressed"]}명은 100점에서 60점으로, 나머지 {m["improved"]}명은 60점에서 100점으로 바뀌었습니다.
첫 그룹의 <b>최신 점수는 60점, 최고점은 100점</b>입니다. 교수자가 두 기준으로 각각 받은 성적표 CSV와
제출 코드 ZIP에서 선택한 점수와 답안이 일치했습니다.</p>
<aside><h2>실제 수업 전 확인할 사항</h2>
<p>서버별로 로컬 HTTPS 요청을 한 차례씩 재현했습니다. 채점 이미지는 Linux arm64이며 작업자는 각각 {m["workers"]}개입니다.
가상화와 장비 조건이 달라 운영체제의 성능 순위나 수용 인원을 판단할 수 없습니다. 운영 승인은 별도입니다.</p>
<p><b>교내망에서</b> 실제 좌석으로 로그인해 ZIP을 열고, 동시 제출 시 접수와 점수 표시가 수업 시간에 맞는지 확인하세요.
학기 정산 전에는 최신 점수와 최고점 중 적용할 기준을 공지하세요.</p></aside>
<details><summary>원본 대조용 SHA-256</summary>{hashes}</details>
</main></body></html>
""".encode()


CSS = """
*{box-sizing:border-box}body{margin:0;color:#172c3d;background:#f5f8fa;font:16px/1.65 system-ui,sans-serif;
word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:940px;background:white;margin:auto;padding:28px clamp(14px,5vw,56px)}
header{display:flex;align-items:center;justify-content:space-between;padding-bottom:18px;border-bottom:2px solid #12685b}
header b{font-size:1.26em;letter-spacing:-.03em}header span{text-align:right;color:#42586a;font-size:.81em}
mark{background:#096053;color:white;padding:3px 6px;margin-right:8px;border-radius:5px;font:700 1em monospace}
h1,h2{line-height:1.36;letter-spacing:-.035em;margin:1.2em 0 .52em}h1{font-size:clamp(1.55em,3.3vw,2em)}
h2{font-size:1.23em}p{margin:.42em 0}.hosts{display:grid;grid-template-columns:1fr 1fr;gap:14px}
article{border:1px solid #c8d8e0;border-radius:10px;padding:16px}article h2,aside h2{margin:0}
article span{font-size:.72em;color:#415669}dl{display:flex;gap:18px;margin:.55em 0}
dd{font-weight:720;color:#006458;font-size:1.48em;line-height:1.22;margin:0;white-space:nowrap}
.note,dt,article p,details,small{font-size:.88em;color:#415669}.note{margin:.8em 0}
table{width:100%;border-collapse:collapse;text-align:right;font-size:.94em}
th,td{padding:7px 10px;border-bottom:1px solid #d1dfe4}th:first-child{text-align:left}
thead{background:#243e50;color:white}th span{display:inline-block;width:5.5em;color:#42586a;font-weight:500}
small{font-weight:400;display:inline-block;margin-left:10px}.focus{background:#e5f6f1;color:#084f46;font-weight:700}
aside{margin-top:24px;background:#f1f6fa;border-left:4px solid #17628e;padding:16px;font-size:.94em}
details{margin-top:15px}summary{cursor:pointer;padding:.4em 0;font-weight:650}code{display:block;word-break:break-all}
@media screen and (max-width:760px){body{font-size:15px}.hosts{grid-template-columns:1fr}article{padding:13px}
dl{gap:30px}th span,small{display:block;width:auto;margin:0}th,td{padding:7px 4px}table{table-layout:fixed}
th:first-child{width:36%}header b{font-size:1.06em}header span{font-size:.76em}}
@page{size:A4;margin:12mm}
@media print{body{font-size:10pt;background:white;line-height:1.4}main{padding:0}header{padding-bottom:6px}
h1,h2{margin:.7em 0 .32em;break-after:avoid}h1{font-size:1.55em}.hosts,table,aside,article,tr{break-inside:avoid}
article,aside{padding:9px}aside{margin-top:12px}th,td{padding:4px 6px}thead,mark{background:white;color:#172c3d}
details:not([open]){display:none}details[open]{break-before:page}small{margin-left:5px}}
"""


def build(mac: Path, ubuntu: Path, ubuntu_sha256: str, output: Path):
    if output.suffix != ".html":
        raise ValueError("새 HTML 경로를 지정하세요.")
    read = _faculty["_read"]
    content = render(read(mac, 32768), read(ubuntu, 32768), ubuntu_sha256)
    _faculty["_publish"](output.absolute(), content)
    return dict(sha256=sha256(content).hexdigest(), release="R10.35", synthetic=True, production_approved=False)


if __name__ == "__main__":
    parser = CAPACITY["Arguments"](allow_abbrev=False, description="R10.35 Mac과 Ubuntu VM의 웹 제출 기록을 비교합니다.")
    parser.add_argument("--mac", type=Path, required=True, help="검증한 Mac arm64 시험 기록 JSON")
    parser.add_argument("--ubuntu", type=Path, required=True, help="검증한 Ubuntu arm64 가상 머신 시험 기록 JSON")
    parser.add_argument("--ubuntu-sha256", required=True, help="별도로 검토한 Ubuntu VM 기록의 SHA-256")
    parser.add_argument("--output", type=Path, required=True, help="새 HTML 파일 경로")
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (ValueError, OSError):
        parser.error("invalid input")
