"""Korean operator guidance from aggregate counters only. No file or network access."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape


_VERSIONS = ("3d1ca87cd4ba", "7e38d1d20d87")
_EDITION = {"standard": "표준판", "google": "Google 연동판"}
_SYSTEM = {"macos": "macOS", "ubuntu": "Ubuntu"}
_SCOPE = {"institution": "기관 전체", "course": "선택한 수업", "receipt": "접수 한 건"}
_LOG = {
    "not_needed": "이벤트 대조 대상이 없어 로그를 읽지 않았습니다.",
    "unavailable": "작업자 로그를 확인할 수 없습니다. 접수 기록을 기준으로 점검하세요.",
    "complete": "현재 로그 파일 전체를 대조했습니다. 이전 파일의 기록은 포함하지 않습니다.",
    "tail": "로그 끝부분만 대조했습니다. 앞부분의 이벤트가 빠질 수 있습니다.",
}
_METRICS = (
    ("worker_interrupted", "작업자 중단"), ("sandbox_execution_failed", "격리 실행 오류"),
    ("waiting", "채점 대기"), ("running", "채점 중"), ("other_failures", "기타 실패"),
)
_DETAIL = (
    ("latest", "최신 접수"), ("older", "이전 접수"), ("blocked", "복구 보류"),
    ("repeated", "복구 이력 있음"), ("budget_exhausted", "전체 채점 시간 부족"),
)
_RESULT = (("graded", "채점 완료 · 공개 대기"), ("published", "결과 공개 기록 있음"))
_EVENTS = {
    "sandbox_create_failed": ("격리 환경 생성", "채점 엔진과 지정 이미지의 사용 가능 여부를 확인하세요."),
    "sandbox_cleanup_failed": ("격리 환경 정리", "이전 컨테이너의 종료 여부를 확인하세요. 다른 작업을 일괄 삭제하지 마세요."),
    "fixed_stdio_execution_failed": ("채점 실행", "같은 실행 환경에서 예제 답안의 채점 결과를 확인하세요."),
    "fixed_stdio_protocol_error": ("입출력 형식", "채점기와 실행 환경이 같은 입출력 규약을 사용하는지 확인하세요."),
    "fixed_stdio_toolchain_unavailable": ("실행 도구", "지정 이미지에 과제 언어의 실행 도구가 있는지 확인하세요."),
    "fixed_stdio_input_permissions": ("입력 파일 권한", "격리 환경에서 채점 입력을 읽을 수 있는지 확인하세요."),
    "fixed_stdio_invalid_recipe": ("채점 설정", "과제의 실행 설정과 채점 자료를 교수자와 대조하세요."),
    "sandbox_execution_failed": ("격리 실행", "세부 단계가 기록되지 않았습니다. 엔진과 지정 이미지를 확인하세요."),
    "unknown": ("단계 미확인", "대조할 수 있는 이벤트가 없습니다. 기록이 없다는 이유로 원인을 추정하지 마세요."),
    "ambiguous": ("구분 불가", "어느 이벤트가 이번 중단에 해당하는지 구분할 수 없어 단계를 지정하지 않았습니다."),
}
_FOOTER = "읽기 전용 점검입니다. 채점이나 공개를 실행하지 않으며 수업 개시 여부를 판정하지 않습니다."


@dataclass(frozen=True)
class _View:
    status: str
    title: str
    context: str
    stamp: str
    note: str
    metrics: tuple
    details: tuple
    logs: tuple
    hints: tuple
    steps: tuple


def _number(value):
    if type(value) is not int or not 0 <= value < 2 ** 63:
        raise ValueError
    return value


def _steps(counts, interrupted):
    if counts["blocked"]:
        yield "복구 보류", "해당 접수는 수업 운영 상태와 과제 공개 여부, 원래 접수증과 채점 자료를 먼저 대조하세요."
    if counts["worker_interrupted"]:
        yield "작업자 중단", "작업자가 다시 시작됐는지, 이전 채점 프로세스와 컨테이너가 종료됐는지 확인하세요."
    if counts["sandbox_execution_failed"]:
        yield "격리 실행 오류", "채점 엔진과 지정 이미지, 입력 권한을 확인하세요. 이전 실행이 끝나고 예제 채점이 통과해야 합니다."
    if counts["budget_exhausted"]:
        yield "전체 채점 시간 부족", ("서버가 전체 테스트를 마칠 시간이 부족했습니다. 대기열과 부하를 먼저 확인하세요. "
                                  "학생 코드의 개별 테스트 시간 초과와 구분하세요.")
    if counts["other_failures"]:
        yield "기타 실패", "교수자가 제출 이력에서 상태와 오류 유형을 확인하세요. 중단된 채점과 따로 처리합니다."
    if interrupted:
        action = "교수자 수업 개요 → 중단된 채점 확인에서 원래 접수를 대조하세요. 유효한 접수증이 있으면 재제출은 필요 없습니다."
        if counts["older"]:
            action += " 더 최근 제출이 있는 이전 접수는 개별 확인하세요."
        yield "담당 교수자", action
        if counts["latest"] or counts["older"]:
            yield "복구 전 확인", ("전산 담당자가 이전 실행 종료와 엔진 정상 작동을 확인한 뒤 복구 가능한 한 건만 먼저 선택하세요. "
                             "‘답안·복구 확인’에서 이전 채점 작업이 중지됐다는 확인란을 선택하고 "
                             "‘이 접수로 채점 복구’를 누른 뒤 처리 상태를 새로고침하세요.")
    elif counts["graded"]:
        yield "공개 대기", "과제의 결과 공개 시점과 공개 방식을 확인하세요."
    elif counts["published"]:
        yield "결과 확인", ("접수에 공개 기록이 있습니다. 학생 화면에서 해당 제출의 점수가 실제로 보이는지 확인하세요. "
                          "보이지 않으면 공개 시점과 과제 정책, 더 최근의 제출이 있는지 확인하세요.")
    if counts["waiting"] or counts["running"]:
        yield "진행 중인 접수", "채점 대기 중이거나 채점 중인 접수는 그대로 두고 잠시 후 처리 상태를 다시 확인하세요."
    if not (interrupted or counts["other_failures"] or counts["waiting"] or counts["running"]
            or counts["graded"] or counts["published"]):
        yield "개별 문의", "문의가 계속되면 원래 접수 한 건을 지정해 결과의 공개 상태를 확인하세요."


def _project(row):
    # Restrict both outputs to known labels and formatted numbers, including on unexpected input.
    try:
        if row["release"] not in _VERSIONS or row["status"] not in ("clear", "review", "interrupted"):
            raise ValueError
        checked = datetime.fromisoformat(row["checked_at"])
        if checked.utcoffset() != timedelta(0):
            raise ValueError
        stamp = checked.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S KST")
        context = " · ".join((_SCOPE[row["scope"]], _SYSTEM[row["platform"]], _EDITION[row["edition"]], row["release"]))
        counts = {k: _number(row["counts"][k]) for k, _ in _METRICS + _DETAIL + _RESULT}
        events = {k: _number(row["events"][k]) for k in _EVENTS}
        coverage = _LOG[row["log"]]
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("채점 점검 기록을 확인하세요.") from None
    interrupted = counts["worker_interrupted"] + counts["sandbox_execution_failed"]
    receipt = row["scope"] == "receipt"
    if interrupted:
        title = f"채점 중단 {interrupted:,}건"
        if counts["blocked"]:
            title += f" · 복구 보류 {counts['blocked']:,}건"
    elif row["status"] == "review" or counts["other_failures"]:
        title = "접수 상태를 확인하세요"
    elif receipt:
        title = next((name for k, name in _RESULT + _METRICS if counts[k]), "접수 상태를 확인하세요")
    else:
        title = "점검 범위에 중단된 채점이 없습니다"
    note = ("지정한 제출 한 건의 현재 상태입니다. 다른 제출이나 이전 시도는 집계하지 않습니다." if receipt else
            "기간 제한 없이 포털·IDE 공식 제출 중 현재 대기·진행 중인 접수와 미해결 중단·기타 실패만 집계합니다.")
    metrics = tuple((name, counts[k]) for k, name in _METRICS + (_RESULT if receipt else ()) if not receipt or counts[k])
    details = tuple((name, counts[k]) for k, name in _DETAIL) if interrupted else ()
    logs = [coverage]
    if counts["sandbox_execution_failed"]:
        logs.append("전체 채점 시간 부족을 제외한 첫 채점의 격리 실행 오류만 대조합니다. 이벤트만으로 원인을 확정할 수 없습니다.")
    if counts["repeated"]:
        logs.append("복구 이력이 있는 접수는 이전 시도와 구별할 수 없어 이벤트로 단계를 분류하지 않습니다.")
    hints = tuple((name, events[k], "" if k in ("unknown", "ambiguous") else "bundle_" + k, action)
                  for k, (name, action) in _EVENTS.items() if events[k])
    return _View(row["status"], title, context, stamp, note, metrics, details,
                 tuple(logs), hints, tuple(_steps(counts, interrupted)))


_SUBSETS = ("최신·이전 접수는 학생별·과제별로 구분하며 복구 보류 건을 제외합니다. "
            "복구 이력은 중단 건에, 전체 채점 시간 부족은 격리 실행 오류에 이미 포함됩니다.")


def describe(row) -> str:
    """Return a plain terminal summary. Never include raw diagnostics or identifiers."""
    view = _project(row)
    lines = ["Autograde · 채점 중단 점검", f"{view.context} · {view.stamp}", "", view.title, view.note]
    for group in (view.metrics, view.details):
        if group:
            lines.append(" · ".join(f"{name} {value:,}건" for name, value in group))
    if view.details:
        lines.append(_SUBSETS)
    lines.extend(("", "작업자 이벤트", *view.logs))
    for name, count, code, action in view.hints:
        tag = f" [{code}]" if code else ""
        lines.append(f"  {name} {count:,}건{tag}  {action}")
    lines.extend(("", "다음 조치", *(f"  {name}  {action}" for name, action in view.steps), "", _FOOTER))
    return "\n".join(lines)


_CSS = """
:root{color-scheme:light dark;--base:#eff4f6;--paper:#fff;--ink:#142941;--muted:#496077;--rule:#d5dfe7;
--accent:#09665d;--soft:#f1f7f7;--attention:#a03c12;--focus:#045cc0}
@media(prefers-color-scheme:dark){
:root{--base:#0d1620;--paper:#152231;--ink:#eff5fc;--muted:#b3c6d9;--rule:#3d5266;
--accent:#7be2cf;--soft:#1d3341;--attention:#ffb38c;--focus:#9cd2ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--base);color:var(--ink);word-break:keep-all;overflow-wrap:anywhere;
font:1rem/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Malgun Gothic",sans-serif;font-variant-numeric:tabular-nums}
header,main,footer{width:min(100% - 2rem,60rem);margin:auto}
header,nav,.byline{display:flex;align-items:center;justify-content:space-between;gap:.4rem 1rem;flex-wrap:wrap}
header{padding:1.1rem 0}header strong{font-size:1.15rem;letter-spacing:-.03em}
header strong span{color:var(--accent);margin-right:.6rem}
nav a{display:inline-flex;align-items:center;min-height:2.75rem;color:var(--accent);font-size:.92rem;
font-weight:650;text-underline-offset:.25em;text-decoration-thickness:1px}
nav a:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
main{border-radius:1rem;background:var(--paper);border:1px solid var(--rule)}
section{padding:clamp(1.1rem,3.5vw,2.2rem);scroll-margin:1rem}
section+section{border-top:1px solid var(--rule)}
h1,h2,p,dl,dd,ol,ul{margin:0}h1,h2{line-height:1.35;letter-spacing:-.04em}
h1{font-size:clamp(1.55rem,4vw,2.25rem);margin:.65rem 0 .35rem}
.review,.interrupted{color:var(--attention)}
h2{font-size:1.25rem;margin-bottom:.5rem}
p,.byline,footer,dt,code{color:var(--muted)}
.byline,footer,.caption{font-size:.9rem}
dl{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:.5rem;margin-top:1.15rem}
dl>div{padding:.85rem;background:var(--soft);border-radius:.45rem}
dl>div:only-child{grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:.5rem}
dt{font-size:.88rem}dd{font-size:1.4rem;font-weight:700;letter-spacing:-.025em}
.split>div{background:none;padding:.1rem .85rem}
.split dd{font-size:1.12rem}
.caption{margin-top:.8rem}
ul,ol{padding:0;list-style:none}
li{display:grid;gap:.25rem 1.25rem;grid-template-columns:37% 1fr;align-items:baseline;
padding:.85rem 0;border-top:1px solid var(--rule)}
ol li{grid-template-columns:23% 1fr}
ul{margin-top:.9rem}ol li:first-child{border-top:0;padding-top:.25rem}li:last-child{padding-bottom:0}
li strong{font-weight:700;color:var(--accent)}li b{white-space:nowrap}
code{display:block;font:normal .82rem/1.5 ui-monospace,monospace;word-break:break-all;margin-top:.2rem}
footer{padding:1rem .2rem 2rem}
@media screen and (max-width:58rem){ul li{grid-template-columns:1fr}code{word-break:normal}}
@media screen and (max-width:50rem){
dl{grid-template-columns:repeat(3,minmax(0,1fr))}ol li{grid-template-columns:1fr}}
@media(max-width:32rem){
header,main,footer{width:calc(100% - 1.25rem)}header{padding:.9rem .4rem .5rem}
dl{grid-template-columns:repeat(2,minmax(0,1fr))}dl>div,.split>div{padding:.65rem}
dl>div:last-child:nth-child(odd){grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:.5rem}
.split{gap:0}nav{gap:1.5rem}section{padding:1rem}}
@media print{
:root{color-scheme:light;--ink:#000;--paper:#fff;--base:#fff;--muted:#333;--accent:#133c37;--attention:#712505;--rule:#aaa}
@page{margin:14mm}body{font-size:10pt;line-height:1.45}header,main,footer{width:100%}nav{display:none}
main{border:0}header,section,footer{padding:7pt 0}dl{grid-template-columns:repeat(5,1fr);gap:5pt;margin-top:6pt}
dl>div,.split>div{padding:2pt 0;background:none}h1{font-size:18pt}h2{font-size:13pt;break-after:avoid}
li{grid-template-columns:42% 1fr;padding:5pt 0}li,dl,.byline{break-inside:avoid}
code,dt,.byline,footer,.caption{font-size:9pt}dd,.split dd{font-size:11pt}}
"""


def _figures(metrics, style=""):
    if not metrics:
        return ""
    fields = "".join(f"<div><dt>{name}</dt><dd>{value:,}건</dd></div>" for name, value in metrics)
    return f'<dl class="{style}">{fields}</dl>'


def render(row) -> str:
    """Produce a self-contained document whose only links are local section jumps."""
    view = _project(row)
    details = _figures(view.details, "split") + f'<p class="caption">{_SUBSETS}</p>' if view.details else ""
    logs = "".join(f"<p>{note}</p>" for note in view.logs)
    hints = []
    for name, count, code, action in view.hints:
        tag = f"<code>{code}</code>" if code else ""
        hints.append(f"<li><div><strong>{name} <b>{count:,}건</b></strong>{tag}</div><span>{action}</span></li>")
    events = '<ul role="list">' + "".join(hints) + "</ul>" if hints else ""
    steps = "".join(f"<li><strong>{name}</strong><span>{action}</span></li>" for name, action in view.steps)
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(view.title)} · Autograde 채점 중단 점검</title>
<style>{_CSS}</style></head><body>
<header><strong><span>Autograde</span> 채점 중단 점검</strong>
<nav aria-label="보고서 바로가기"><a href="#events">작업자 이벤트</a><a href="#actions">다음 조치</a></nav></header>
<main><section aria-labelledby="summary">
<div class="byline"><span>{escape(view.context)}</span><span>점검 시각 {view.stamp}</span></div>
<h1 id="summary" class="{view.status}">{escape(view.title)}</h1><p>{view.note}</p>
{_figures(view.metrics)}{details}</section>
<section id="events" tabindex="-1" aria-labelledby="e-title"><h2 id="e-title">작업자 이벤트</h2>{logs}{events}</section>
<section id="actions" tabindex="-1" aria-labelledby="a-title"><h2 id="a-title">다음 조치</h2>
<ol role="list">{steps}</ol></section></main>
<footer>{_FOOTER}</footer></body></html>"""
