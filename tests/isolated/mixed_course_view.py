"""Render the mixed-deadline test output, not a verdict about an institution."""
from html import escape


_STAGES = (
    ("received_to_dispatch", "접수 → 배정"),
    ("dispatch_to_running", "배정 → 실행"),
    ("running_to_graded", "실행 → 채점 완료"),
    ("graded_to_published", "채점 완료 → 공개"),
    ("published_to_visible", "공개 → 응답 확인"),
)
_CSS = """
:root{color-scheme:light dark;--bg:#f6f8fb;--card:white;--ink:#172a43;--mute:#465d76;--line:#ced8e5;
--py:#1a57ba;--c:#00716b;--alert:#a13521}
@media(prefers-color-scheme:dark){:root{--bg:#101824;--card:#1b293a;--ink:#eff5ff;--mute:#becce1;
--line:#44556e;--py:#99bdff;--c:#68dbc9;--alert:#ffb7a9}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,sans-serif;
word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}main{max-width:1040px;margin:auto;padding:30px clamp(16px,4vw,48px)}
h1,h2,h3,p,dl,dd{margin:0}h1{font-size:clamp(25px,4vw,34px);line-height:1.25;margin-top:23px}
h2{font-size:20px;margin:24px 0 10px}h3{font-size:17px}p{margin:7px 0}
header,footer,small,.note,dt{font-size:14px;color:var(--mute)}header,footer{padding:12px 0;border-bottom:1px solid var(--line)}
footer{border-top:1px solid var(--line);border-bottom:0;margin-top:25px}strong{color:var(--ink)}
.courses,.facts{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}
article,.chart,.facts{padding:18px;border:1px solid var(--line);background:var(--card);break-inside:avoid}
article dl,.facts{display:grid;grid-template-columns:1fr 1fr;gap:12px}article dl{margin:12px 0}dd{font-size:20px;font-weight:680}
.py{color:var(--py)}.c{color:var(--c)}.miss{color:var(--alert)}
.row{display:grid;gap:16px;grid-template-columns:minmax(145px,1fr) 2fr 2fr;align-items:center}
.row+.row{border-top:1px solid var(--line);padding:9px 0}
.row>span{display:grid;grid-template-columns:1fr 6em;align-items:center;text-align:right}
i{display:block;background:currentColor;height:10px;border-left:1px solid currentColor;print-color-adjust:exact}
@media(max-width:720px){.courses{grid-template-columns:1fr}.chart{padding:12px}.row{grid-template-columns:1fr 1fr;gap:5px 14px}
.row>:first-child{grid-column:1/-1}.row>span{display:flex;flex-direction:column-reverse;align-items:flex-start;gap:4px}}
@media(max-width:400px){.facts{grid-template-columns:1fr}}
@media print{body{font-size:10pt;background:white;color:black}main{padding:0}
h1{font-size:18pt;margin-top:8px}h2{font-size:14pt;margin-top:10px;break-after:avoid}
header,footer,dt,.note,small{font-size:9pt;color:#333}
.courses,.facts{grid-template-columns:1fr 1fr;margin:10px 0}.chart,.facts,article{padding:9px 13px;background:white}
.row{grid-template-columns:1fr 2fr 2fr}.row>:first-child{grid-column:auto}.row+.row{padding:5px 0}
.row>span{display:grid}.py{color:#1748a4}.c{color:#00615b}}
"""


def _pair(label, value):
    return f"<div><dt>{label}</dt><dd>{value}</dd></div>"


def _seconds(value):
    return "&lt;0.001초" if 0 < value < .001 else f"{value:.3f}초"


def _card(name, color, data):
    duration = data["durations_seconds"]["received_to_visible"]
    stats = _pair("95백분위", _seconds(duration["p95"])) + _pair("최장", _seconds(duration["max"]))
    return (f'<article><h3 class="{color}">{name} · {data["students"]:d}명</h3><dl>{stats}</dl>'
            f'<p>마감 전 채점 {data["graded_before_cutoff"]:d}건 · 마감 전 공개 {data["published_before_cutoff"]:d}건</p>'
            f'<small>처음 배정된 순서 {data["first_dispatch_position"]:d}번째</small></article>')


def _plot(python, c):
    def samples(stage):
        return tuple(d["durations_seconds"][stage]["p95"] for d in (python, c))

    peak = max(.001, max(max(samples(key)) for key, _ in _STAGES))
    rows = ['<div class="row"><b>구간</b><b class="py">Python</b><b class="c">C</b></div>']
    for key, name in _STAGES:
        bars = "".join(f'<span class="{color}"><i aria-hidden="true" style="width:{value / peak * 100:.3f}%"></i>'
                       f'{_seconds(value)}</span>' for value, color in zip(samples(key), ("py", "c")))
        rows.append(f'<div class="row"><div>{name}</div>{bars}</div>')
    return "".join(rows)


def render(data):
    if (data["schema"] != "autograde.mixed-deadline.v1" or data["synthetic"] is not True
            or data["production_approved"] is not False):
        raise ValueError("Expected a synthetic mixed-course result")
    python, c = data["python_after_deadline"], data["c_immediate"]
    target = data["target_seconds"]
    if target is None:
        verdict = "목표 시간 미지정 · 실측값만 표시"
    else:
        state = "목표 충족" if data["met_target"] else "목표 초과"
        verdict = f'{state} · 학생별 최대 {target:g}초 기준 · {data["over_target"]:d}명 초과'
    facts = "".join(_pair(label, f"{data[key]:d}건") for label, key in (
        ("교수자 점수 일치", "dashboard_matches"), ("마감 후 재시도 시 기존 접수증 반환", "replay_matches"),
        ("마감 후 신규 제출 거절", "new_attempts_refused_after_deadline"), ("다른 학생의 결과 조회 거절", "other_student_denied")))
    color = "miss" if data["met_target"] is False else ""
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>마감 직전 채점 시험 · Autograde</title><style>{_CSS}</style></head><body><main>
<header>Autograde　/　수업 준비　/　합성 수업 2개 · 작업자 {data['workers']:d}개</header>
<h1>마감 직전 {data['unique_receipts']:d}명 제출</h1>
<p><strong class="{color}">{verdict}</strong></p>
<p>접수 {data['unique_receipts']:d}건 · 채점 {data['grade_calls']:d}건 · 공개 {data['published']:d}건</p>
<h2>접수부터 첫 점수 응답까지</h2><div class="courses">
{_card("Python · 마감 후 공개", "py", python)}{_card("C · 즉시 공개", "c", c)}</div>
<p class="note">95백분위는 한 분반 20명의 시간을 짧은 순으로 정렬한 19번째 값입니다. 목표 시간은 가장 오래 기다린 학생까지 포함해 판정합니다.</p>
<h2>어느 구간에서 기다렸나요?</h2><div class="chart">{_plot(python,c)}</div>
<p class="note">구간별 95백분위는 서로 다른 학생에게서 나올 수 있어 더하지 않습니다. 모든 막대는 같은 초 단위를 사용합니다.</p>
<p>접수부터 배정까지 길면 채점 작업자와 서버 여유를 확인하세요. Python은 마감 전에 채점이 끝나도 공개 시각까지 기다립니다.</p>
<h2>접수와 권한 확인</h2><dl class="facts">{facts}</dl>
<footer>시험 종료 {escape(data["completed_at"])} · {escape(data["http_server"])} · Docker {escape(data["docker"]["version"])}<br>
합성 계정으로 로컬 HTTP를 {data["result_poll_seconds"]:g}초마다 조회했습니다. 학교망·프록시·학생 IDE에서의 대기 시간은 별도로 확인하세요.</footer>
</main></body></html>
"""
