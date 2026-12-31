"""Offline, aggregate-only view of two previously validated Ubuntu classroom reports.

The evidence reader must run login_update_proof.validate before calling render.
Never interpolate a free-form value from a report, including its boot identifier.
"""

_LABELS = {"standard": "표준판", "google": "Google 연동판"}
_ERROR = "두 설치판의 수업 시험 결과를 먼저 대조하세요."


def _number(group, key, low, high):
    value = group.get(key) if type(group) is dict else None
    if type(value) is not int or not low <= value <= high:
        raise ValueError(_ERROR)
    return value


def _edition(report, edition):
    # Guard against mixing up releases or accidentally displaying an unfinished run.
    if (type(report) is not dict or report.get("operator_zip") != edition
            or report.get("platform") != "ubuntu" or report.get("production_approved") is not False
            or not all(report.get(key) is True for key in ("passed", "synthetic", "scratch_removed",
                                                           "originals_matched", "stopped"))
            or report.get("login_successes") != [40, 40, 40]
            or report.get("instructor_exports") != ["latest", "best"]):
        raise ValueError(_ERROR)
    for key, total in (("worker_count", 2), ("students", 40), ("submissions", 80),
                       ("final_backup_receipts", 80), ("improved", 20), ("regressed", 20),
                       ("student_source_downloads", 120), ("cross_student_denials", 40)):
        _number(report, key, total, total)
    for step, status, receipts in (("upgrade", "upgraded", 40), ("rollback", "rolled-back", 80)):
        result = report.get(step)
        _number(result, "receipts", receipts, receipts)
        _number(result, "backup_checks", 2, 2)
        if result.get("status") != status or result.get("configuration_and_databases_unchanged") is not True:
            raise ValueError(_ERROR)

    burst = report.get("overlap")
    for key, total in (("login_successes", 40), ("retries", 0), ("results_verified", 40),
                       ("operations_successes", 80)):
        _number(burst, key, total, total)
    longest = _number(burst, "max_ms", 1, 60_000)
    p95 = _number(burst, "p95_ms", 1, longest)
    running = _number(burst.get("before"), "running", 1, 2)
    pending = _number(burst["before"], "pending", running + 1, 40)
    active = _number(burst.get("after"), "running", 0, 2)
    left = _number(burst["after"], "pending", active, pending)
    return f"""<article data-edition="{edition}">
<h3>{_LABELS[edition]}<span>40건 모두 성공</span></h3>
<dl class="times">
<div><dt>로그인 응답 p95</dt><dd data-metric="p95_ms">{p95:,} ms</dd></div>
<div><dt>최장 응답</dt><dd data-metric="max_ms">{longest:,} ms</dd></div>
</dl>
<table>
<caption>재제출 40건의 처리 상황</caption>
<thead><tr><th scope="col">시점</th><th scope="col">미공개</th><th scope="col">그중 실행 중</th></tr></thead>
<tbody><tr data-metric="before"><th scope="row">로그인 직전</th><td>{pending}건</td><td>{running}건</td></tr>
<tr data-metric="after"><th scope="row">응답 직후</th><td>{left}건</td><td>{active}건</td></tr>
<tr><th scope="row">최종 확인</th><td>0건</td><td>0건</td></tr></tbody>
</table></article>"""


def render(standard, google):
    """Return a standalone UTF-8 HTML report for a verified pair of editions."""
    cards = _edition(standard, "standard") + _edition(google, "google")
    return (_HEAD + _INTRO + cards + _DETAILS).encode("utf-8")


_HEAD = """<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Autograde · 수업 서버 갱신·복귀 시험 결과</title>
<style>
*{box-sizing:border-box}
:root{--bg:#f3f6fa;--ink:#17243c;--paper:white;--muted:#405470;--edge:#ced9ea;
--accent:#204fa9;--tint:#edf4ff;--good:#10654e;--warn:#fff4dc;--amber:#754009}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
header{background:var(--paper);border-bottom:1px solid var(--edge)}
header div,main{width:min(948px,92%);margin:auto}
header div,header strong,h3,footer{display:flex;gap:10px;align-items:center;justify-content:space-between}
header div{padding:14px 0}header strong{font-size:19px}
header b{display:grid;place-items:center;background:#2454af;color:white;width:34px;height:34px;border-radius:6px}
header span{font-size:14px;color:var(--muted);text-align:right}
h1,h2,h3,p,dl,dd{margin:0}h1,h2,h3{line-height:1.35;letter-spacing:-.025em}
h1{font-size:clamp(26px,4vw,36px)}h2{font-size:22px;margin-bottom:12px}h3{font-size:19px}
h3 span{font-size:14px;color:var(--good);font-weight:650;letter-spacing:normal}
p{color:var(--muted);margin-top:8px}.eyebrow{font-weight:650;color:var(--accent);margin:26px 0 6px}
section{margin:24px 0}.pair,.checks,.roles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
article,.block{padding:clamp(14px,2vw,24px);background:var(--paper);border:1px solid var(--edge);border-radius:10px}
.times{display:grid;grid-template-columns:1fr 1fr;padding:14px 10px;background:var(--tint);
border-radius:6px;margin:16px 0;text-align:center}.times div+div{border-left:1px solid var(--edge)}
dt,caption,th{font-weight:550;color:var(--muted);font-size:14px}
dd{color:var(--accent);font-size:clamp(18px,3.8vw,26px);line-height:1.4;font-weight:700}
table{width:100%;border-collapse:collapse;text-align:right;font-size:15px}
th,td{padding:7px 0;border-bottom:1px solid var(--edge)}th:first-child,caption{text-align:left}
caption{color:var(--ink);font-weight:650}tbody tr:last-child>*{border:none}
.note,footer{font-size:14px;color:var(--muted)}.checks{gap:14px 24px}.checks p,.roles p{margin-top:3px;font-size:15px}
aside{margin-top:14px;padding:14px 18px;border-left:4px solid var(--amber);color:var(--amber);background:var(--warn)}
footer{flex-wrap:wrap;border-top:1px solid var(--edge);padding:16px 0 28px}
@media(max-width:700px){.pair,.checks,.roles{grid-template-columns:1fr}header span{max-width:8em}h3{font-size:17px}
h3 span{font-size:13px}th,td{font-size:14px}.times{padding-inline:2px}}
@media screen and (prefers-color-scheme:dark){
:root{--bg:#101b2c;--ink:#f3f6fc;--paper:#182841;--muted:#cfddf3;--edge:#435772;
--accent:#a8cbff;--tint:#213d65;--good:#86e4ca;--warn:#3e321d;--amber:#ffda98}}
@page{size:A4;margin:13mm}
@media print{
:root{--ink:#111;--muted:#333;--paper:white;--bg:white;--amber:#312100;--accent:#15396d;--good:#124d39}
body{font-size:10pt;line-height:1.4}header div,main{width:100%}header div,footer{padding:6px 0}
header b{display:none}.eyebrow{margin:12px 0 4px}h1{font-size:19pt}h2{font-size:13pt;margin-bottom:8px}
h3{font-size:11pt}dd{font-size:15pt}dt,th,td,caption,h3 span,.note,.checks p,.roles p,header span,footer{font-size:9pt}
section{margin:14px 0;break-inside:avoid}article,.block,aside,.times{padding:9px}
.pair,.checks,.roles{grid-template-columns:1fr 1fr;gap:10px}.times,aside{margin:8px 0}th,td{padding:3px 0}}
</style></head>"""


_INTRO = """<body>
<header><div><strong><b aria-hidden="true">A</b>Autograde</strong><span>공급사 검증 · Python 수업 평가판</span></div></header>
<main>
<p class="eyebrow">수업 서버 갱신·복귀 시험</p>
<h1>두 설치판 모두 복귀 후 제출 80건을 유지했습니다</h1>
<p>표준판과 Google 연동판을 각각 시험했습니다. 각 판에서 가상 학생 40명이 갱신 전에 한 번, 갱신 후에 한 번 제출했습니다.</p>
<section aria-labelledby="concurrent"><h2 id="concurrent">채점 중 동시 로그인</h2>
<div class="pair">"""


_DETAILS = """</div>
<p class="note">각 판에서 재제출을 채점하는 중에 로그인 요청 40건을 동시에 보냈습니다. 재시도는 0건입니다.
p95는 40건 중 38번째로 빠른 응답 시간이며, 단위는 밀리초(ms)입니다.</p>
<p class="note">미공개는 아직 결과를 공개하지 않은 제출 건수입니다. 실행 중인 건도 포함합니다.
운영 화면의 성공 80건은 갱신 직후 40건과 채점 중 40건을 합친 요청 수입니다.</p></section>
<section class="block" id="preservation"><h2>각 설치판에서 확인한 항목</h2>
<div class="checks">
<div><strong>최신 점수와 이전 최고점</strong><p>20명은 점수가 오르고 20명은 낮아졌습니다. 학생별 이력과 교수자용 최신·최고점 내보내기 결과를 대조했습니다.</p></div>
<div><strong>답안과 접근 권한</strong><p>본인 답안 다운로드 120건이 원본과 일치했습니다. 다른 학생의 답안 요청 40건과 일반 교수자의 운영 상태 조회를 차단했습니다.</p></div>
<div><strong>로그인과 운영 화면</strong><p>갱신 전, 갱신 후, 복귀 후 각각 40명이 로그인했습니다. 운영자용 로그인 집계는 갱신한 버전에서만 표시됐습니다.</p></div>
<div><strong>백업과 프로그램 복귀</strong><p>이전 백업을 사용한 갱신을 거부했습니다. 프로그램 복귀 후 받은 최종 백업에서 첫 제출과 재제출 80건을 확인했습니다.</p></div>
</div></section>
<section id="field"><h2>수업 시작 전 기관에서 확인할 사항</h2>
<div class="roles"><div><strong>전산 담당자</strong><p>시험 장비에서 최신 백업으로 복원을 연습하세요. 교내망의 실제 PC로 동시 로그인과 채점을 점검하세요.</p></div>
<div><strong>교수자</strong><p>모의 과제에 두 번 제출한 뒤 원본과 최신 점수, 이전 최고점을 확인하세요. 결과가 다르면 접수를 중지하고 담당자에게 알리세요.</p></div></div>
<aside><strong>시험 범위</strong> · Mac 한 대의 격리된 Ubuntu 24.04 ARM64 가상 머신에서 채점 작업자 2개와 합성 학번·비밀번호를 사용했습니다.
실제 Google 인증과 외부 실습실 PC 접속은 시험하지 않았습니다. 학교별 성능과 운영 승인 여부는 별도로 확인하세요.</aside></section>
<footer><span>갱신 전·복귀 후 98d4db2c0858</span><span>갱신판 d833beb51633</span></footer>
</main></body></html>
"""
