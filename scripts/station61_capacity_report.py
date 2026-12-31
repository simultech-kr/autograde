"""Offline visual report for one independently validated R10.49.61 capacity exercise."""
from base64 import b64encode
from hashlib import sha256
from math import ceil


_EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
_CPUS = {"ubuntu-arm64": "ARM64", "ubuntu-amd64": "x86-64"}
_WAVES = {"first": "첫 제출", "final": "재제출"}


def _need(ok):
    if not ok:
        raise ValueError("동시 제출 시험 결과와 설치판을 확인하세요.")


def _count(value):
    _need(type(value) is int and 0 <= value < 10**9)
    return value


def _seconds(value):
    _need(type(value) in (float, int) and 0 <= value < 86400)
    return value


def _pair(pair):
    _need(_seconds(pair["p95"]) <= _seconds(pair["max"]))
    return pair


def _intervals(key, wave, metrics):
    rows = (
        metrics[key + "_receipt_seconds"], wave["receipt_to_running_seconds"],
        wave["running_to_graded_seconds"], wave["graded_to_publication_seconds"],
        wave["receipt_to_publication_seconds"], metrics[key + "_visible_seconds"],
    )
    _need(wave["receipt_to_publication_seconds"] == metrics[key + "_result_seconds"])
    return [_pair(row) for row in rows]


def _chart(label, wave, students, limit):
    """Plot observed steps on common axes, without interpolating unobserved queue counts."""
    timeline = wave["timeline"]
    _need(2 <= len(timeline) <= 2000 and wave["submissions"] == students)
    elapsed = observed = published = 0
    peak, running = _count(wave["queue_peak"]), _count(wave["running_peak"])
    for at, waiting, busy, graded, done in timeline:
        total = sum(map(_count, (waiting, busy, graded, done)))
        _need(elapsed <= _seconds(at) <= limit and observed <= total <= students
              and published <= done and busy <= 4)
        elapsed, observed, published = at, total, done
    _need(published == students and elapsed > 0)
    _need(peak == max(row[1] for row in timeline) and running == max(row[2] for row in timeline))

    def path(index):
        points, previous = [], None
        for row in timeline:
            if previous != row[index]:
                x = row[0] * 300 / limit
                y = 100 - row[index] * 100 / students
                points.append(f"H{x:.2f}V{y:g}" if points else f"M{x:.2f} {y:g}")
                previous = row[index]
        return "".join(points) + f"H{elapsed * 300 / limit:.2f}"

    return f"""<figure>
<figcaption><b>{label}</b>최대 대기 {peak}건 · 채점 중 최대 {running}건</figcaption>
<div class="plot"><div class="scale"><span>{students}</span><span>{students // 2}</span><span>0</span></div>
<svg viewBox="0 0 300 100" preserveAspectRatio="none" aria-hidden="true">
<path class="guides" d="M0 0H300M0 50H300M0 100H300M150 0V100"/>
<path class="queue" d="{path(1)}"/><path class="running" d="{path(2)}"/>
</svg>
<div class="axis"><span>0초</span><span>{limit // 2}초</span><span>{limit}초</span></div></div>
</figure>"""


def _timing(pairs):
    labels = ("요청 → 접수", "접수 → 채점 시작", "채점 시작 → 완료", "채점 완료 → 공개",
              "접수 → 공개", "요청 → 점수 응답")
    lines = []
    for label, a, b in zip(labels, *pairs, strict=True):
        cells = "".join(f'<td><b>{x["p95"]:.3f}</b><span>{x["max"]:.3f}</span></td>' for x in (a, b))
        lines.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    cols = "".join(f'<th scope="col">{name}<div><b>P95</b><span>최대</span></div></th>'
                   for name in _WAVES.values())
    return f"""<table aria-label="회차별 처리 시간, 단위 초"><thead><tr>
<th scope="col">측정 구간<small>단위 초</small></th>{cols}</tr></thead><tbody>{"".join(lines)}</tbody></table>"""


_STYLE = """
:root{color-scheme:light;--bg:#fff;--ink:#18283e;--muted:#445b73;--line:#d4deea;--soft:#f1f6fe;
--accent:#1656bd;--alt:#08725d;--bar:#b4d3fa}
@media screen and (prefers-color-scheme:dark){
:root{color-scheme:dark;--bg:#111b2b;--ink:#eef4fe;--muted:#b7c8dc;--line:#415674;--soft:#1a2b44;
--accent:#98c1ff;--alt:#93e6bb;--bar:#2859a1}}
*{box-sizing:border-box}
body{margin:0 auto;width:min(68rem,100% - 2rem);color:var(--ink);background:var(--bg);
font:1rem/1.55 system-ui,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
header,.heading,.brand,figcaption,.legend{display:flex;align-items:center;flex-wrap:wrap;gap:.5rem 1rem}
header,.heading,figcaption{justify-content:space-between}
header,footer{color:var(--muted);font-size:.9rem;padding:1.25rem 0}
header{border-bottom:1px solid var(--line)}
.brand{gap:.625rem;font-size:1.25rem;font-weight:750;letter-spacing:-.03em;color:var(--ink)}
.brand i{font-style:normal;text-align:center;color:var(--bg);background:var(--accent);
border-radius:.45rem;width:1.7em;line-height:1.7}
h1,h2,p,dl,dd,figure,ol{margin:0;padding:0}
h1,h2{letter-spacing:-.035em;line-height:1.35}
h1{font-size:1.75rem}h2{font-size:1.18rem}
.heading{margin:1.5rem 0 .5rem}
.heading strong{color:var(--alt);font-size:1.04rem}
p,li,dt,small,figcaption,.legend,.plot,td span,th span{color:var(--muted)}
dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));background:var(--soft);
border-left:.25rem solid var(--accent);margin:1.25rem 0 1.5rem;padding:1.125rem 0}
dl div{padding:0 1.25rem}
dl div+div{border-left:1px solid var(--line)}
dt{font-size:.94rem}
dd{font-size:1.6rem;font-weight:740;line-height:1.35;margin-top:.25rem}
dl div:first-child dd,td b,.steps li::marker{color:var(--accent)}
.cols{display:grid;grid-template-columns:1.35fr 1fr;gap:1.5rem 2rem}
.cols section{min-width:0}
.cols h2{border-bottom:2px solid var(--ink);padding-bottom:.625rem}
table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:.94rem;text-align:right}
th,td{padding:.625rem .35rem;border-bottom:1px solid var(--line)}
th:first-child{width:32%;text-align:left;padding-left:0}
td:last-child,th:last-child{padding-right:0}
thead th{text-align:center}
th div{font-weight:500;text-align:right}
small,th div{display:block;font-size:.88rem;margin-top:.25rem}
th div>*,td>*{display:inline-block;width:50%}
tbody th{font-weight:550}
tbody tr:nth-last-child(2){border-top:2px solid var(--ink)}
tbody tr:nth-last-child(-n+2){background:var(--soft)}
tbody tr:nth-last-child(-n+2) th{font-weight:730;padding-left:.4rem}
.note,.legend,figcaption,.plot{font-size:.9rem}
.note,.legend{margin-top:.75rem}
figcaption b{color:var(--ink);font-size:1rem}
.legend span:before{display:inline-block;width:1.3rem;content:"";vertical-align:middle;
border-top:3px solid var(--accent);margin-right:.375rem}
.legend span+span:before{border-color:var(--alt);border-top-style:dashed}
figure{margin-top:.875rem}
.plot{position:relative;padding:0 .65rem 0 1.8rem;margin-top:.625rem}
.scale{position:absolute;inset:0 auto 1.4rem 0;line-height:0;display:flex;flex-direction:column;
justify-content:space-between;text-align:right}
.axis{display:grid;grid-template-columns:repeat(3,1fr);line-height:1.4rem}
.axis span:nth-child(2){text-align:center}.axis span:last-child{text-align:right}
svg{display:block;width:100%;height:5.4rem;overflow:visible}
path{fill:none;vector-effect:non-scaling-stroke}
.guides{stroke:var(--line)}.queue{stroke:var(--accent);stroke-width:2.25;fill:var(--bar);fill-opacity:.4}
.running{stroke:var(--alt);stroke-width:2;stroke-dasharray:5 3}
.summary{margin:1.25rem 0;border-block:1px solid var(--line);padding:1rem 0}
.summary p+p{margin-top:.375rem}
b{color:var(--ink)}
.steps{margin:.625rem 0 1.25rem;padding-left:1.625rem}
.steps li{padding-left:.25rem;margin:.375rem 0}
.steps li::marker{font-weight:700}
footer{border-top:1px solid var(--line)}
@media screen and (max-width:60rem){.cols{grid-template-columns:1fr}dl div{padding:0 .875rem}svg{height:7rem}}
@media screen and (max-width:44rem){
dl{grid-template-columns:1fr;padding:.25rem 1rem}
dl div{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.25rem .5rem;padding:.6rem 0}
dl div+div{border-left:none;border-top:1px solid var(--line)}dd{font-size:1.25rem;margin:0}
th div>*,td>*{display:block;width:100%}td b:before{content:"P95 "}td span:before{content:"최대 "}
th div{display:none}th,td{padding:.45rem .15rem}table{font-size:.875rem}
header{align-items:flex-start;flex-direction:column;padding:.875rem 0}h1{font-size:1.5rem}}
@page{size:A4;margin:12mm}
@media print{
:root{font-size:10pt;--ink:#000;--muted:#282828;--line:#aaa;--accent:#124899;--alt:#111}
body{width:100%}header,footer{padding:.5rem 0}.brand i{display:none}
dl{border:1px solid;margin:.75rem 0 1rem}dl div{padding:0 .6rem}dd{font-size:1.32rem}
.heading{margin-top:1rem}.cols{gap:1rem}table,.note,.plot,figcaption,.legend{font-size:.875rem}
th,td{padding:.55rem .1rem}svg{height:5rem}
.summary{margin:1rem 0;padding:.675rem 0}.steps{margin-bottom:1rem}
section,table,li,footer{break-inside:avoid}}
"""


def _page(data):
    n, workers = _count(data["students"]), _count(data["workers"])
    edition, cpu = _EDITIONS[data["edition"]], _CPUS[data["target"]]
    _need(n in (20, 40) and workers == 4 and data["release"] == "R10.49.61" and data["clean_stop"] is True
          and data["synthetic"] is True and data["physical_seats"] is False and data["production_approved"] is False
          and data["https"] is True and data["loopback"] is True and data["external_google_account_tested"] is False)
    metrics, refresh, waves = data["metrics"], data["refresh"], data["waves"]
    total = n * 2
    _need(metrics["students"] == n and metrics["workers"] == workers and metrics["previous_verified"] == n
          and metrics["submissions"] == metrics["web_submissions"] == metrics["portal_results"] == refresh["samples"] == total)
    late = _count(refresh["published_after_minute"])
    _need(late <= total and (late == 0) == (refresh["late_publication_to_visible_seconds"] is None))
    lag = _pair(refresh["publication_to_visible_seconds"])
    slices = [_intervals(key, waves[key], metrics) for key in _WAVES]
    end = max(row[-1]["max"] for row in slices)
    _need(lag["max"] <= end)
    upper = [row[-2]["max"] for row in slices]
    _need(sum(v > 60 for v in upper) <= late <= n * sum(v >= 60 for v in upper))
    limit = ceil(max(_seconds(waves[key]["timeline"][-1][0]) for key in _WAVES) / 10) * 10
    charts = "".join(_chart(label, waves[key], n, limit) for key, label in _WAVES.items())
    busy = _count(metrics["retries"]["web_busy"])
    limited = _count(metrics["retries"]["web_429"])
    finding = "각 회차 시작부터 관측한 제출 건수입니다."
    if all(row[1]["p95"] > max(row[k]["p95"] for k in (0, 2, 3)) for row in slices):
        finding = "두 회차 모두 채점 시작 전 대기 구간의 P95가 가장 컸습니다."
    tail = ""
    if late:
        slow = _pair(refresh["late_publication_to_visible_seconds"])
        _need(slow["max"] <= lag["max"])
        tail = f' 접수 후 공개까지 60초 이상 걸린 {late}건은 공개 후 P95 {slow["p95"]:.3f}초, 최대 {slow["max"]:.3f}초가 걸렸습니다.'
    google = " 실제 Google 로그인은 별도 확인이 필요합니다." if data["edition"] == "google" else ""
    policy = b64encode(sha256(_STYLE.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{policy}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{n}명 모의 동시 제출 · {edition} · {cpu} | Autograde</title>
<style>{_STYLE}</style></head>
<body>
<header><span class="brand"><i aria-hidden="true">A</i>Autograde</span>
<span>R10.49.61 · {edition} · Ubuntu 24.04 {cpu}</span></header>
<main>
<div class="heading"><h1>{n}명 모의 동시 제출 결과</h1><strong>점수 응답 {total} / {total}건 확인</strong></div>
<p>모의 학생 {n}명이 웹에서 Python 과제를 두 차례 제출했습니다. 채점 작업자는 {workers}개이고, 재제출 후 {n}명의 이전 점수도 확인했습니다.</p>
<dl>
<div><dt>요청 → 점수 응답 · 최장</dt><dd>{end:.3f}초</dd></div>
<div><dt>접수 → 공개 · 60초 이상</dt><dd>{late} / {total}건</dd></div>
<div><dt>공개 → 점수 응답 · P95</dt><dd>{lag["p95"]:.3f}초</dd></div>
</dl>
<div class="cols">
<section><h2>제출부터 점수 응답까지</h2>
{_timing(slices)}
<p class="note">P95는 짧은 시간부터 정렬해 회차별 {n}건 중 {n * 95 // 100}번째, 전체 {total}건 중 {total * 95 // 100}번째 값입니다. 구간별 P95나 최댓값은 더하지 않습니다.</p></section>
<section><h2>채점 대기열 변화</h2>
<div class="legend"><span>채점 대기</span><span>채점 중</span></div>
{charts}
<p class="note">{finding} 각 회차 마지막 관측에서 대기 0건, 채점 중 0건을 확인했습니다.</p>
</section></div>
<div class="summary">
<p><b>공개 후 점수 응답</b> 전체 {total}건의 P95는 {lag["p95"]:.3f}초, 최대는 {lag["max"]:.3f}초입니다.{tail}</p>
<p><b>웹 요청 재시도</b> 서버 혼잡 응답 후 {busy}회, 요청 제한 응답 후 {limited}회 다시 요청했습니다. 한 명이 여러 번 재시도할 수 있습니다.</p>
</div>
<section><h2>수업 전에 확인할 일</h2>
<ol class="steps">
<li>마감 직전과 비슷한 조건에서 실제 좌석과 대표 과제로 다시 시험하세요. 접수와 점수 확인에 필요한 시간을 각각 기록하세요.</li>
<li>점수가 늦으면 교수자 화면에서 접수번호와 채점 대기열을 확인하세요. 이미 접수된 답안은 다시 제출할 필요가 없습니다.</li>
</ol></section>
</main>
<footer>같은 장비에서 모의 계정으로 측정했습니다. 점수 응답은 점수가 담긴 첫 HTTPS 응답까지이며 화면 표시 시간은 제외합니다.{google} 이 결과는 정원·응답 시간을 보장하거나 운영을 승인하지 않습니다.</footer>
</body></html>
""".encode("utf-8")


def render(data: dict) -> bytes:
    """Only formatted measurements and allowlisted labels may enter the page."""
    try:
        return _page(data)
    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
        raise ValueError("동시 제출 시험 결과와 설치판을 확인하세요.") from None
