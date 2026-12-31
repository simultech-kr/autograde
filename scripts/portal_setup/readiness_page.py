"""Offline snapshot of the current check. All copy is owned by the operator program."""
from html import escape

from scripts.portal_setup import diagnose

GUIDANCE = {
    "stable": ("실습실에서 확인할 항목", "학생 PC에서 로그인과 과제 수령을 확인하고 모의 답안을 제출해 점수와 이전 최고점을 확인하세요."),
    "stopped": ("서비스 상태부터 확인하세요", "설치 위치와 실행 계정을 확인하세요. 이미 시작했다면 같은 시각의 supervisor.log, portal.log와 web.log에서 첫 오류를 확인하세요."),
    "server_changed": ("점검 도중 서버가 바뀌었습니다", "배포나 재시작이 없었다면 설치 폴더의 logs에서 종료 시각과 원인을 확인하세요. 서비스를 복구한 뒤 처음부터 점검하세요."),
    "control_unavailable": ("관리 프로세스를 확인하세요", "시작 또는 종료 중이면 기다려 주세요. 계속되면 설치 계정과 제어 소켓 권한을 확인하세요."),
    "internal": ("내부 서비스부터 복구하세요", "아래 항목을 확인하세요. 내부 경로가 정상으로 돌아오면 HTTPS를 다시 확인하세요."),
    "https": ("기관 접속 경로를 확인하세요", "내부 경로는 정상입니다. HTTPS 주소, 인증서와 프록시 연결을 확인하세요."),
    "interrupted": ("점검이 끝나지 않았습니다", "이전 결과를 이어서 사용하지 않습니다. 점검을 다시 시작하세요."),
}
SCOPE = "서버에서 관측한 결과입니다. 학생 PC의 접속, 실제 로그인과 채점은 별도 확인이 필요합니다."


def advice(row):
    if row["code"] == "stopped" and row["completed"]:
        return ("점검 도중 서비스가 멈췄습니다", GUIDANCE["server_changed"][1])
    return GUIDANCE.get(row["code"], ("점검을 완료하지 못했습니다", row["message"]))


def title(row):
    if row["ok"]:
        return "3회 연속 정상 응답"
    return f'{row["failed_at"]}회차에서 중단' if row["failed_at"] else "점검 준비 실패"


def console(row):
    label, detail = advice(row)
    lines = [f'{title(row)} · {row["code"]} · {row["checked_at"]}', label, detail]
    if row["checks"]:
        lines.extend(f'  {check["label"]} · {check["message"]}' for check in row["checks"]
                     if check["status"] == "error")
    return "\n".join(lines)


CSS = """
:root{color-scheme:light dark;--bg:#f4f6f8;--paper:#fff;--ink:#152536;--mute:#506577;--line:#d9e1e6;
--accent:#076554;--soft:#e4f6ed;--warn:#9e360c;--warnbg:#fff1e5;--subtle:#eef2f5}
*{box-sizing:border-box}
body{margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","Malgun Gothic",sans-serif;
color:var(--ink);background:var(--bg);word-break:keep-all;overflow-wrap:anywhere}
main{max-width:820px;margin:auto;background:var(--paper);padding:0 clamp(18px,4vw,44px) 32px}
header,footer,.rounds,.heading{display:flex;align-items:center;flex-wrap:wrap;gap:8px 16px;justify-content:space-between}
header{border-bottom:1px solid var(--line);padding:20px 0 16px}
strong{letter-spacing:-.4px;font-size:19px}strong:before{content:"";display:inline-block;width:12px;height:12px;
background:var(--accent);border-radius:3px;margin-right:8px}
p,h1,h2{margin:0}
.heading{margin:26px 0 14px}
h1{font-size:clamp(24px,4vw,30px);letter-spacing:-.8px;line-height:1.35}
h2{font-size:17px;margin:0 0 6px}
small,time,footer,.muted,th{color:var(--mute);font-weight:500;font-size:13px}
.rounds{list-style:none;gap:8px;flex-wrap:nowrap;padding:0;margin:0 0 22px}
li{flex:1;display:flex;gap:4px 10px;align-items:center;justify-content:space-between;flex-wrap:wrap;
padding:10px 14px;border-radius:6px;color:var(--mute);background:var(--subtle)}
.good{color:var(--accent)}.bad{color:var(--warn)}
li.good{background:var(--soft)}li.bad{background:var(--warnbg)}
aside{padding:4px 0 4px 16px;border-left:3px solid var(--accent);margin-bottom:22px}
aside.issue{border-color:var(--warn)}
aside p{font-size:14px}
section{margin-top:18px}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:14px}
th,td{text-align:center;padding:7px 5px;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{width:46%;text-align:left;padding-left:0}
th{background:var(--paper)}
td.good,td.bad{font-weight:650}
td[colspan]{text-align:left;font-size:13px}
tr.explain td{border-bottom:0;padding-bottom:1px}
footer{margin-top:20px;border-top:1px solid var(--line);padding-top:14px}
code{font:12px monospace}
@media(max-width:500px){li{display:grid;justify-content:center;text-align:center;padding:9px 3px}
small,time{font-size:12px}footer{display:block}table{font-size:13px}aside{padding-left:12px}}
@media screen and (prefers-color-scheme:dark){:root{--bg:#11191f;--paper:#17232b;--ink:#f1f6fa;
--mute:#b7c9d5;--line:#3b505e;--accent:#83e5c9;--soft:#123e37;--warn:#ffb993;--warnbg:#462618;--subtle:#273844}}
@page{size:A4;margin:12mm}
@media print{:root{color-scheme:light}body,main{background:white;font-size:12px}main{padding:0}
th,td,td[colspan]{font-size:11px;padding:4px}li{border:1px solid currentColor}
header,.heading,footer{margin:0;padding:10px 0}aside,.rounds{margin-bottom:12px}tbody{break-inside:avoid}}
"""


def _table(row):
    if not row["checks"]:
        return ""
    listing = {item["code"]: item for item in row["checks"]}
    rows = []
    for key, (name, *_) in diagnose.ROUTES.items():
        hints = []
        cells = []
        for area, scope in diagnose.AREAS.items():
            result = listing[area + "_" + key]
            if result["status"] == "pass":
                cells.append('<td class="good">정상</td>')
            else:
                cells.append('<td class="bad">실패</td>')
                hints.append(f'<b>{scope}</b> · {escape(result["message"])}')
        attr = ' class="explain"' if hints else ""
        hint = '<tr><td class="bad" colspan="3">' + "<br>".join(hints) + '</td></tr>' if hints else ""
        rows.append(f'<tbody><tr{attr}><td>{escape(name)}</td>{"".join(cells)}</tr>{hint}</tbody>')
    index = row["failed_at"] or row["required"]
    return (f'<section><h2>{index}회차 경로별 결과</h2>'
            '<table><thead><tr><th scope="col">확인 항목</th><th scope="col">내부</th>'
            '<th scope="col">HTTPS</th></tr></thead>' + ''.join(rows) + '</table></section>')


def render(row):
    label, detail = map(escape, advice(row))
    status = "good" if row["ok"] else "bad"
    notice = "" if row["ok"] else ' class="issue"'
    rounds = []
    for i in range(1, row["required"] + 1):
        state, word = ("good", "정상") if i <= row["completed"] else (
            ("bad", "중단") if row["failed_at"] == i else ("", "미실시"))
        rounds.append(f'<li class="{state}"><span>{i}회차</span><b>{word}</b></li>')
    stamp = escape(row["checked_at"].replace("T", " ").replace("+00:00", " UTC"))
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>수업 전 서버 점검 · {title(row)}</title><style>{CSS}</style></head><body>
<main><header><strong>Autograde</strong><small>수업 전 서버 점검 · {escape(row["release"])}</small></header>
<div class="heading"><h1 class="{status}">{title(row)}</h1><time>{stamp}</time></div>
<ol class="rounds" aria-label="점검 이력">{''.join(rounds)}</ol>
<aside{notice}><h2>{label}</h2><p>{detail}</p></aside>
{_table(row)}
<footer><span>점검 후 10초 대기 · 관측 {row["elapsed_ms"]/1000:.1f}초</span>
<code>{escape(row["code"])}</code><p>{SCOPE}</p></footer></main></body></html>"""
