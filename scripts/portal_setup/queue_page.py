"""Offline operator handoff. Project only public aggregate fields into either format."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape


_RELEASE = "R10.49.62"
_SCOPE = {"site": "기관 전체", "course": "선택한 수업"}
_ENGINE = {"not_checked": "점검 안 함", "ready": "준비됨", "offline": "연결 안 됨",
           "needs_grader": "채점기 등록 필요", "unknown": "확인 불가"}
_QUEUE = (("waiting", "채점 대기"), ("running", "채점 중"), ("latest", "최신 접수 중단"),
          ("older", "이전 접수 중단"), ("blocked", "추가 확인 필요"), ("other_failures", "기타 오류 · 24시간"))
_FOLLOW = (("tracked", "추적 대상"), ("completed", "채점 완료"), ("published", "공개됨"),
           ("held", "공개 대기"), ("unresolved", "미완료"))
_RESULT = {
    "quiet": ("처리할 접수가 없습니다", "이번 점검 범위에서 대기하거나 중단된 채점이 없습니다."),
    "resolved": ("추적한 접수의 채점이 끝났습니다", "공개 대기 중인 결과가 있으면 교수자가 공개 설정을 확인하세요."),
    "waiting": ("진행 중인 채점이 있습니다", "작업자가 처리 중인 접수는 그대로 두고 잠시 후 대기열을 다시 점검하세요."),
    "interrupted": ("중단된 채점을 확인하세요", "원래 접수로 복구할 수 있는지 교수자와 확인하세요. 학생에게 같은 답안을 다시 받지 마세요."),
    "attention": ("추가 확인이 필요합니다", "수업과 과제의 운영 상태, 접수증과 채점 자료를 확인하세요. 원인을 확인할 때까지 복구를 보류하세요."),
    "engine": ("채점 엔진을 먼저 점검하세요", "채점기 등록 상태와 격리 실행을 확인하세요. 정상 동작을 확인할 때까지 복구를 보류하세요."),
}
_ERROR = {
    "configuration": ("설치 설정을 확인하세요", "설치에 사용한 수업 설정 파일과 장비 종류를 확인하세요."),
    "installation": ("설치본을 확인할 수 없습니다", "설치 계정, 원본 서버 ZIP과 설치 기록을 대조하세요. 갱신 중이면 완료 후 점검하세요."),
    "stopped": ("포털이 중지되어 있습니다", "서비스 중지 사유를 확인하세요. 정상 기동 후 다시 점검하세요."),
    "changed": ("점검 중 서버 상태가 바뀌었습니다", "설정 변경이나 재시작이 끝났는지 확인한 뒤 처음부터 점검하세요."),
    "database": ("대기열을 읽지 못했습니다", "잠시 후 다시 점검하세요. 반복되면 설치 계정의 접근 권한과 저장 공간을 확인하세요."),
    "mismatch": ("접수 기록을 대조하지 못했습니다", "원본과 백업을 보존하세요. 기록이 일치하는지 확인할 때까지 복구를 보류하세요."),
    "limit": ("점검 한도를 초과했습니다", "한 번에 한 수업씩 점검하세요. 반복되면 운영 담당자가 서버 부하를 확인하세요."),
    "cancelled": ("점검이 취소됐습니다", "부분 결과를 사용하지 않습니다. 처음부터 다시 점검하세요."),
    "internal": ("점검을 완료하지 못했습니다", "도구 버전과 설치 상태를 확인한 뒤 다시 점검하세요."),
}
_IMPORTANT = "점검만 수행합니다. 채점 복구와 결과 공개는 교수자가, 수업 재개 여부는 기관이 결정합니다."


@dataclass(frozen=True)
class _Report:
    code: str
    heading: str
    detail: str
    metadata: tuple = ()
    sections: tuple = ()
    actions: tuple = ()


def _number(value, minimum=0):
    if type(value) is not int or not minimum <= value < 2 ** 63:
        raise ValueError
    return value


def _times(stamp):
    utc = datetime.fromisoformat(stamp)
    if utc.utcoffset() != timedelta(0):
        raise ValueError
    local = utc.astimezone(timezone(timedelta(hours=9)))
    return f"{local:%Y-%m-%d %H:%M:%S} KST · {utc:%Y-%m-%d %H:%M:%S} UTC"


def _actions(code, counts, follow):
    steps = []
    if code in ("attention", "engine"):
        steps.append(("전산 담당자", "문제를 해결한 후 이전 작업 종료와 예제 채점 결과를 확인하세요. "
                      "다시 점검한 시각과 건수만 담당 교수자에게 전달하세요."))
        steps.append(("담당 교수자", "전산 담당자가 확인할 때까지 복구를 보류하세요. "
                      "‘제출·채점 현황’에서 기존 접수를 대조하고 학생에게 재제출을 요청하지 마세요."))
    elif counts["latest"] or counts["older"]:
        steps.append(("전산 담당자", "이전 작업이 종료됐는지 확인하고 격리 환경에서 예제 채점을 점검하세요. "
                      "정상 동작을 확인한 뒤 교수자에게 점검 시각과 건수만 전달하세요."))
        steps.append(("담당 교수자", "수업 개요 → 중단된 채점 확인 → 답안·복구 확인에서 원래 접수를 대조하세요. "
                      "먼저 한 건에 ‘이 접수로 채점 복구’를 사용하고 ‘제출·채점 현황’에서 결과를 확인하세요."))
        if counts["latest"]:
            steps.append(("여러 건 복구", "최신 접수만 최대 50건까지 선택하고 ‘선택한 접수로 채점 복구’를 누르세요. "
                          "이전 접수는 개별 확인하세요. 원래 접수 시각과 제출 횟수는 유지됩니다."))
    else:
        steps.append(("전산 담당자", "담당 교수자에게 점검 시각과 건수만 전달하세요. 학생 정보나 서버 로그는 첨부하지 마세요."))
        steps.append(("담당 교수자", "제출·채점 현황에서 처리 상태와 결과를 대조하세요."))
    if follow["held"]:
        steps.append(("공개 대기", "채점 결과가 생성됐습니다. 과제의 공개 시점과 공개 방식을 확인하세요."))
    return tuple(steps)


def _report(row):
    # Never use messages, paths, scope identifiers or free-form labels from the caller.
    try:
        code = row["code"]
        if code in _ERROR:
            return _Report(code, *_ERROR[code])
        if (row["schema"] != "autograde.queue.v1" or row["release"] != _RELEASE
                or row["production_approved"] is not False or row["ok"] is not (code in ("quiet", "resolved"))):
            raise ValueError
        heading, detail = _RESULT[code]
        meta = (("범위", _SCOPE[row["scope"]]), ("점검 시각", _times(row["checked_at"])),
                ("관측", f'{_number(row["samples"], 1):,}회 · {_number(row["elapsed_seconds"]):,}초'),
                ("채점 엔진", _ENGINE[row["engine"]]))
        counts = {key: _number(row["counts"][key]) for key, _ in _QUEUE}
        follow = {key: _number(row["follow"][key]) for key, _ in _FOLLOW}
        if (follow["completed"] != follow["published"] + follow["held"]
                or follow["tracked"] != follow["completed"] + follow["unresolved"]
                or (row["ok"] and (any(counts.values()) or follow["unresolved"]))
                or (code == "resolved" and not follow["completed"])):
            raise ValueError
        sections = (
            ("대기열 현황", "마지막 점검 기준입니다. 최신·이전은 학생별·과제별 접수 순서입니다. 기타 오류만 최근 24시간을 집계합니다.",
             tuple((label, counts[key]) for key, label in _QUEUE)),
            ("접수 추적 결과", "첫 점검부터 확인한 대기·진행·중단 접수를 추적합니다. 채점 완료는 공개됨과 공개 대기의 합계입니다.",
             tuple((label, follow[key]) for key, label in _FOLLOW)),
        )
        return _Report(code, heading, detail, meta, sections, _actions(code, counts, follow))
    except (ValueError, KeyError, TypeError, OverflowError):
        return _Report("internal", *_ERROR["internal"])


def text(row: dict) -> str:
    view = _report(row)
    lines = [f"Autograde · 채점 대기열 점검 · {_RELEASE}", f"[{view.code}] {view.heading}", view.detail]
    lines.extend(f"{name}  {value}" for name, value in view.metadata)
    for name, caption, metrics in view.sections:
        lines.extend(("", name, " · ".join(f"{label} {value:,}건" for label, value in metrics), caption))
    if view.actions:
        lines.extend(("", "교수자 인계", *(f"{name}  {step}" for name, step in view.actions)))
    return "\n".join((*lines, "", _IMPORTANT))


_CSS = """
:root{color-scheme:light dark;--paper:#fff;--base:#f3f6fa;--ink:#142339;--muted:#516176;--line:#d9e1e9;
--blue:#1651ac;--tint:#eaf2fe;--nav:#122942;--warn:#96390e;--wash:#fff1e5;--good:#09614c;--ok:#e6f6ef}
*{box-sizing:border-box}body{margin:0;background:var(--base);color:var(--ink);word-break:keep-all;
overflow-wrap:anywhere;font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","Malgun Gothic",sans-serif}
header{color:#fff;background:var(--nav)}.wrap,main,footer{width:min(100% - 48px,980px);margin:auto}
.wrap,.top,.status,.index,footer{display:flex;align-items:center;flex-wrap:wrap;gap:8px 16px}
.wrap{min-height:60px;font-size:18px;font-weight:680}.mark{color:#83c2ff;font:800 22px/1 monospace;letter-spacing:-.17em}
.role{border-left:1px solid #537393;color:#d0e5fd;font-size:14px;font-weight:500;padding-left:14px}
.wrap small{margin-left:auto;color:#d0e5fd;font-size:13px}.top,.status,footer{justify-content:space-between}
.top{padding:24px 0 16px}h1,h2,h3,p,ol,dl,dd{margin:0}h1{font-size:clamp(24px,3vw,32px);line-height:1.35;letter-spacing:-.04em}
.index{list-style:none;padding:0;color:var(--muted);font-size:13px}.index b,h2 span{color:var(--blue);margin-right:6px}
article{border:1px solid var(--line);background:var(--paper);border-radius:10px;overflow:hidden}
.status,section,.meta{padding:20px clamp(18px,3vw,32px)}.status{color:var(--warn);background:var(--wash)}
.success{color:var(--good);background:var(--ok)}.watch{color:var(--blue);background:var(--tint)}
.status strong{font-size:20px;letter-spacing:-.03em}.status p{margin-top:3px;color:var(--ink)}
.status div{flex:1 1 75%}code{font:600 13px monospace}.meta,.figures{display:grid;gap:12px;grid-template-columns:repeat(3,minmax(0,1fr))}
.meta{grid-template-columns:auto 1fr auto auto;gap:12px 28px}.meta dt,.figures dt,.note,footer{font-size:13px;color:var(--muted)}
.meta dd{font-size:14px;font-weight:580;font-variant-numeric:tabular-nums}
section{border-top:1px solid var(--line)}h2{font-size:19px;letter-spacing:-.02em}h2 span{font-size:14px}
.figures{margin:12px 0 10px}.figures div{padding:10px 14px;background:var(--base);border-radius:6px}
.figures dd{font-size:14px}.figures b{font-size:23px;font-variant-numeric:tabular-nums;margin-right:3px}
.tracking{grid-template-columns:repeat(5,minmax(0,1fr))}.tracking div:nth-child(2){background:var(--tint);color:var(--blue)}
.handoff div{display:grid;grid-template-columns:100px 1fr;gap:12px;margin-top:10px}.handoff dt{font-weight:650;color:var(--blue)}
footer{padding:14px 0 24px}footer span{font-weight:650}
@media(max-width:800px){.meta{grid-template-columns:1fr 1fr}.meta div:nth-child(2){grid-column:1/-1;grid-row:1}
.tracking{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:580px){.wrap,main,footer{width:calc(100% - 24px)}.wrap{gap:8px;font-size:16px}
.role{display:none}.wrap small{font-size:12px}.top{padding:18px 0 12px}.index{font-size:12px;gap:6px 12px}
.index b{display:none}.status,section,.meta{padding:16px}.figures{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.figures div{padding:9px}.tracking div:first-child{grid-column:1/-1}.figures b{font-size:20px}
.meta{gap:10px}.handoff div{grid-template-columns:1fr;gap:0}.status strong{font-size:18px}}
@media screen and (prefers-color-scheme:dark){:root{--paper:#17243a;--base:#0e1929;--ink:#edf4ff;--muted:#bccbdf;
--line:#374b65;--blue:#98c6ff;--tint:#213d62;--nav:#0b1728;--warn:#ffc294;--wash:#462d22;--good:#8be7c4;--ok:#143e37}}
@page{size:A4;margin:12mm}
@media print{:root{color-scheme:light}body,header{background:white;color:#142339;font-size:10pt}
header .wrap,main,footer{width:100%}.wrap{min-height:26px}.wrap small,.wrap .role,.mark{color:inherit}
.top,footer{padding:8px 0}.index{display:none}h1{font-size:20px}h2,.status strong{font-size:16px}
.status,.meta,section{padding:10px 14px;break-inside:avoid}article{overflow:visible}.figures{gap:6px;margin:6px 0}
.figures div{border:1px solid var(--line);padding:4px 8px}.figures b{font-size:16px}.meta{grid-template-columns:auto 1fr auto auto}
.meta div:nth-child(2){grid-column:auto;grid-row:auto}.tracking{grid-template-columns:repeat(5,minmax(0,1fr))}
.meta dt,.meta dd,.figures dt,.note,footer{font-size:9pt}.handoff div{margin-top:4px}footer{break-inside:avoid}}
"""


def render(row: dict) -> str:
    view = _report(row)
    tone = "success" if view.code in ("quiet", "resolved") else "watch" if view.code == "waiting" else ""
    index, body = "", ""
    if view.sections:
        headings = [part[0] for part in view.sections] + ["교수자 인계"]
        index = '<ol class="index" aria-label="보고서 목차">' + "".join(
            f"<li><b>{i:02}</b>{label}</li>" for i, label in enumerate(headings, 1)) + "</ol>"
        body = '<dl class="meta">' + "".join(
            f"<div><dt>{name}</dt><dd>{escape(value)}</dd></div>" for name, value in view.metadata) + "</dl>"
        for i, (name, note, figures) in enumerate(view.sections, 1):
            kind = "figures" if i == 1 else "figures tracking"
            cells = "".join(f"<div><dt>{label}</dt><dd><b>{n:,}</b>건</dd></div>" for label, n in figures)
            body += (f'<section><h2><span>{i:02}</span>{name}</h2><dl class="{kind}">{cells}</dl>'
                     f'<p class="note">{note}</p></section>')
        steps = "".join(f"<div><dt>{label}</dt><dd>{item}</dd></div>" for label, item in view.actions)
        body += f'<section><h2><span>03</span>교수자 인계</h2><dl class="handoff">{steps}</dl></section>'
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer">
<title>채점 대기열 점검 · Autograde</title><style>{_CSS}</style></head><body>
<header><div class="wrap"><span class="mark" aria-hidden="true">&lt;/&gt;</span>Autograde<span class="role">전산 담당자</span>
<small>{_RELEASE} · 내부 평가용</small></div></header>
<main><div class="top"><h1>채점 대기열 점검</h1>{index}</div><article>
<div class="status {tone}"><div><strong>{view.heading}</strong><p>{view.detail}</p></div><code>{view.code}</code></div>
{body}</article></main><footer><p>{_IMPORTANT}</p><span>오프라인 보고서</span></footer></body></html>"""
