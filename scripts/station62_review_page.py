"""Render a static, printable comparison of the two .62 synthetic submission waves."""
from base64 import b64encode
from hashlib import sha256
import re


_STYLE = """
:root{color-scheme:light;--bg:#fff;--ink:#18283e;--muted:#445b73;--line:#d4deea;--soft:#f1f6fe;
--accent:#1656bd;--note:#804200;--warm:#fff5e6}
@media (prefers-color-scheme:dark){
:root{color-scheme:dark;--bg:#111b2b;--ink:#eef4fe;--muted:#b7c8dc;--line:#374b65;--soft:#1a2b44;
--accent:#98c1ff;--note:#ffda9d;--warm:#382a1c}}
*{box-sizing:border-box}
body{margin:0 auto;width:min(60rem,100% - 2rem);color:var(--ink);background:var(--bg);
font:1rem/1.6 system-ui,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
header,.brand,.heading{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center}
header,.heading{justify-content:space-between}
header,footer{padding:1rem 0;color:var(--muted);font-size:.9rem}
header{border-bottom:1px solid var(--line)}
.brand{gap:.625rem;font-size:1.25rem;font-weight:750;letter-spacing:-.03em;color:var(--ink)}
.brand i{font-style:normal;text-align:center;color:var(--bg);background:var(--accent);
border-radius:.45rem;width:1.7em;line-height:1.7}
h1,h2,p,dl,dd{margin:0}
h1,h2{letter-spacing:-.035em;line-height:1.4}
h1{font-size:1.75rem}
h2,caption{font-size:1.15rem;letter-spacing:-.025em;font-weight:700;margin-bottom:.45rem}
.heading{margin:1.375rem 0 .4rem}
section{margin-top:1.35rem}
p,dt,thead{color:var(--muted)}
p+p{margin-top:.4rem}
.badge{font-size:1.06rem;border:1px solid;border-radius:.5rem;padding:.25rem .8rem;
color:var(--accent);background:var(--soft)}
.over{color:var(--note);background:var(--warm)}
table{border-collapse:collapse;width:100%;table-layout:fixed}
caption,th:first-child{text-align:left}
th,td{padding:.6rem .8rem;text-align:right;border-bottom:1px solid var(--line)}
thead{background:var(--soft);font-size:.93rem}
td{vertical-align:top;font-size:1.12rem;font-weight:650}
td small{display:block;font-size:.88rem;color:var(--muted);font-weight:500}
.over small{color:inherit;font-weight:700}
table+p{font-size:.93rem;margin-top:.5rem}
.next{border-left:.24rem solid var(--accent);padding:.8rem 1rem;background:var(--soft)}
.next.over{background:var(--warm);border-color:var(--note)}
.next p{color:var(--ink)}
dl{margin-top:.6rem}
dl>div{display:grid;grid-template-columns:8rem minmax(0,1fr);gap:.5rem;align-items:center;
padding:.34rem 0;border-top:1px solid var(--line);font-size:.92rem}
code{font:.92em/1.5 ui-monospace,"SFMono-Regular",Consolas,monospace;word-break:break-all;user-select:all}
footer{border-top:1px solid var(--line);margin-top:1.1rem}
@media screen and (max-width:45rem){
dl>div{grid-template-columns:minmax(0,1fr);gap:.125rem}
th,td{padding:.5rem .3rem}
td{font-size:1rem}}
@media screen and (max-width:31rem){
body{width:calc(100% - 1.5rem)}
header{padding:.75rem 0;font-size:.8rem}
.heading{margin-top:1rem}
h1{font-size:1.45rem}
.badge{font-size:.95rem;padding:.15rem .5rem}
th,td{font-size:clamp(.75rem,3.7vw,.9rem);padding:.5rem .15rem}
th:first-child{width:17%}
td small{font-size:clamp(.75rem,3.7vw,.82rem)}
.next{padding:.65rem .7rem}}
@page{size:A4;margin:14mm}
@media print{
:root{color-scheme:light;--bg:#fff;--ink:#000;--muted:#222;--line:#888;--accent:#000;
--note:#000;--warm:#fff;--soft:#fff;font-size:10pt}
body{width:100%}
.brand i{display:none}
header,footer{padding:.6rem 0}
.heading,section,footer{margin-top:.85rem}
th,td{padding:.35rem .6rem}
.over small{text-decoration:underline}
dl>div{padding:.2rem 0}
section,footer{break-inside:avoid}}
"""

_PINS = (("plan", "사전 기준"), ("station", "점검 도구"), ("classroom", "통합 설치 ZIP"),
         ("rehearsal", "복원 기록"), ("capacity", "동시 제출 기록"))
_METRICS = (("p95", "p95"), ("max", "최장"))
_WAVES = ("first", "final")
_INVALID = "모의 수업 시험 기록과 시간 기준을 확인하세요."


def _seconds(ms):
    return f"{ms // 1000}.{ms % 1000:03d}초"


def _comparison(row):
    """Use integer milliseconds throughout, including the one-millisecond boundary."""
    limits, waves = row["limits_ms"], row["waves"]
    rows = []
    within = True
    for key, label in _METRICS:
        limit = limits[key]
        if type(limit) is not int or not 1 <= limit <= 86_400_000:
            raise ValueError(_INVALID)
        cells = [f'<th scope="row">{label}</th><td>{_seconds(limit)}</td>']
        for wave in _WAVES:
            ms = waves[wave][key]
            if type(ms) is not int or not 0 < ms < 86_400_000:
                raise ValueError(_INVALID)
            if ms > limit:
                within = False
                cells.append(f'<td class="over">{_seconds(ms)}<small>{_seconds(ms - limit)} 초과</small></td>')
            else:
                cells.append(f'<td>{_seconds(ms)}<small>기준 이내</small></td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    if row["within_limits"] is not within or limits["p95"] > limits["max"] or any(
            waves[w]["p95"] > waves[w]["max"] for w in _WAVES):
        raise ValueError(_INVALID)
    return within, "".join(rows)


def render(row: dict) -> bytes:
    """Only render named synthetic values. Do not copy arbitrary fields from the report."""
    try:
        cpu = {"arm64": "arm64", "amd64": "amd64"}[row["cpu"]]
        edition = {"standard": "표준판", "google": "Google 연동판"}[row["edition"]]
        enrollment, students = row["enrollment"], row["students"]
        if not (row["release"] == "R10.49.62" and row["synthetic"] is True
                and row["production_approved"] is False and type(enrollment) is int and 1 <= enrollment <= 40
                and type(students) is int and students == (20 if enrollment <= 20 else 40)):
            raise ValueError(_INVALID)
        within, cells = _comparison(row)
        pins = []
        for key, label in _PINS:
            pin = row["sha256"][key]
            if not re.fullmatch("[0-9a-f]{64}", pin):
                raise ValueError(_INVALID)
            pins.append(f"<div><dt>{label}</dt><dd><code>{pin}</code></dd></div>")
    except (KeyError, TypeError):
        raise ValueError(_INVALID) from None

    status = "기준 이내" if within else "기준 초과"
    tone = "" if within else " over"
    next_step = "현장에서 확인하세요" if within else "초과한 회차를 확인하세요"
    action = ("" if within else
              "<p>동시 제출 시험의 <code>RESULT.html</code>에서 해당 회차의 채점 대기 시간과 작업 시간을 확인하세요. "
              "원인을 해결한 뒤 같은 기준으로 다시 시험하세요.</p>")
    google = (" 외부 Google 계정 로그인은 확인하지 않았습니다." if row["edition"] == "google" else "")
    digest = b64encode(sha256(_STYLE.encode()).digest()).decode("ascii")
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
              f"script-src 'none'; style-src 'sha256-{digest}'")
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{status} · 모의 수업 응답 시간 · Autograde R10.49.62</title>
<style>{_STYLE}</style></head>
<body>
<header><div class="brand"><i aria-hidden="true">A</i>Autograde</div>
<span>Ubuntu 24.04 · R10.49.62 · 기관 내부 시험용</span></header>
<main>
<div class="heading"><h1>모의 수업 응답 시간</h1><strong class="badge{tone}">{status}</strong></div>
<p>{edition} · {cpu} · 수강 예정 {enrollment}명</p>
<p>모의 학생 {students}명 · 1명당 2회 제출 · 채점 작업자 4명</p>
<section>
<table aria-describedby="rule">
<caption>제출 요청부터 포털의 점수 응답까지</caption>
<thead><tr><th scope="col">항목</th><th scope="col">기관 기준</th><th scope="col">첫 제출</th>
<th scope="col">재제출</th></tr></thead>
<tbody>{cells}</tbody></table>
<p id="rule">p95는 제출한 학생의 95%가 점수 응답을 받기까지 걸린 시간입니다.
두 회차에서 p95와 최장이 모두 기관 기준 이하여야 합니다.</p>
</section>
<section class="next{tone}"><h2>{next_step}</h2>{action}
<p>기관의 실제 장비와 교내망에서 시험하고, 실제 수업의 응답 시간도 별도로 확인하세요.{google}</p></section>
<section><h2>시험 기록 대조 · SHA-256</h2>
<p>별도 복원 시험에서 재제출 후 최신 점수 60점과 이전 최고점 100점을 구분해 표시했습니다.</p>
<p>담당자는 시험 전에 합의한 기준인지, 두 시험을 같은 장비에서 수행했는지 확인하세요.
아래 지문을 원본과 대조하세요. 두 시험 기록의 지문은 각 결과 폴더의 <code>receipt.json</code>에 해당합니다.</p>
<dl>{"".join(pins)}</dl></section>
</main>
<footer>이 기록은 결과의 진위나 장비의 동일성을 보증하지 않습니다. 납품과 운영에는 별도 승인이 필요합니다.</footer>
</body></html>
""".encode("utf-8")
