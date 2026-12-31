"""Bounded, non-identifying evidence for a two-start synthetic web rehearsal."""
from html import escape
import json
import os
import re
import stat

from scripts.qa_files import _read

PHASES = {"initial": "최초 설치", "restored": "백업 복원 후"}
HINTS = {
    "web_signal": "웹 서버가 신호를 받고 종료됐습니다. 해당 단계와 신호 번호, Node.js 버전을 기록하고 시험 설치본을 보존하세요.",
    "web_exit": "웹 서버가 예기치 않게 종료됐습니다. 종료 요청 여부와 종료 코드를 확인하세요.",
    "incomplete": "웹 시작 또는 종료 기록이 일치하지 않습니다. 기록이 누락된 원인을 확인한 뒤 새 폴더에서 다시 시험하세요.",
    "needs_grader": "채점 이미지가 없습니다. 빈 시험 장비에 해당 CPU의 채점기를 먼저 등록한 후 다시 점검하세요.",
    "passed": "설치와 복원, 모의 제출 세 건과 웹 종료 두 건을 대조했습니다.",
}
STAGES = {"media": "시험 파일", "verify_only": "원본 대조", "preflight": "장비 확인", "node": "Node.js 확인",
          "rehearsal": "모의 수업", "recheck": "결과 대조", "diagnosis": "종료 확인", "verified": "점검 완료"}


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def events(directory):
    runs = []
    for n, phase in enumerate(PHASES, 1):
        start, result = directory / f"{n}.started", directory / f"{n}.result"
        if not os.path.lexists(start):
            if os.path.lexists(result):
                raise ValueError("orphan")
            continue
        mark = start.lstat()
        if not stat.S_ISREG(mark.st_mode) or mark.st_size or mark.st_nlink != 1 or n != len(runs) + 1:
            raise ValueError("start")
        row = dict(phase=phase, result="unknown", value=None, stop_requested=None)
        if os.path.lexists(result):
            match = re.fullmatch(rb"(-?[0-9]{1,3}) ([01])\n", _read(result, 12))
            if not match or not -64 <= (code := int(match[1])) <= 255:
                raise ValueError("invalid event")
            row.update(result="signal" if code < 0 else "exit", value=abs(code), stop_requested=match[2] == b"1")
        runs.append(row)
    if any(os.path.lexists(directory / f"3.{key}") for key in ("started", "result")):
        raise ValueError("additional launch")
    return runs


def issue(runs):
    for row in runs:
        if row["result"] in ("signal", "exit"):
            accepted = (row["result"], row["value"]) in (("exit", 0), ("exit", 143), ("signal", 15))
            if not (row["stop_requested"] is True and accepted):
                return "web_" + row["result"]
    if ([row["phase"] for row in runs] != list(PHASES)
            or any(row["result"] not in ("exit", "signal") for row in runs)):
        return "incomplete"
    return None


def render(row, hints):
    title = "모의 수업 통과" if row["ok"] else "점검이 필요합니다"
    message = escape({**hints, **HINTS}[row["code"]])
    details = []
    for phase, label in PHASES.items():
        run = next((r for r in row["runs"] if r["phase"] == phase), None)
        text = "확인된 기록 없음"
        if run and run["result"] != "unknown":
            kind = "종료 코드" if run["result"] == "exit" else "신호"
            status = "종료 요청 수신" if run["stop_requested"] else "종료 요청 미확인"
            text = f'{kind} {run["value"]} · {status}'
        details.append(f"<div><dt>{label}</dt><dd>{escape(text)}</dd></div>")
    platform = " · ".join(escape(v) for v in (row["release"], row["target"], row["edition"], row["node_version"]) if v)
    extra = ""
    if row["ok"]:
        latest, best = row["scores"][-1], row["previous_best"]
        extra = (f'<section><h2>모의 학생 점수</h2><p>최신 <b>{latest}점</b> · 이전 최고 <b>{best}점</b></p>'
                 '<a href="rehearsal/RESULT.html">제출과 복원 기록 열기 →</a></section>')
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title} · Autograde</title>
<style>
:root{{color-scheme:light dark;--ink:#173249;--accent:#006855;--edge:#cedae1;--paper:#fcfdff}}
@media(prefers-color-scheme:dark){{:root{{--ink:#eff4fc;--accent:#76e3c2;--edge:#405164;--paper:#12212d}}}}
*{{box-sizing:border-box}}body{{margin:0 auto;padding:clamp(16px,5vw,48px);max-width:760px;background:var(--paper);
color:var(--ink);font:1rem/1.65 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}}
header,a,b{{color:var(--accent);font-weight:700}}h1{{margin:.65em 0 .2em;font-size:1.7rem}}
h2{{font-size:1.1rem}}section,footer{{margin-top:1.5rem;border-top:1px solid var(--edge);padding:.5rem 0}}
dl div{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:.35rem 1rem;padding:.7rem 0}}
dd{{margin:0;font-weight:600}}a{{display:inline-block;padding:10px 0;text-underline-offset:.25em}}
footer{{font-size:.9rem}}@media print{{:root{{--paper:white;--ink:black;--accent:black}}}}
</style><header>Autograde · 시험 장비 진단</header><main><h1>{title}</h1>
<p>{platform}</p><p><strong>{STAGES[row["stage"]]}</strong> · {escape(row["code"])}</p><p>{message}</p>
<section><h2>웹 서버 종료 기록</h2><dl>{''.join(details)}</dl></section>{extra}</main>
<footer>모의 수업 전용입니다. 실물 장비 인증이나 운영 승인, Google 계정 연결을 증명하지 않습니다.</footer></html>
""".encode()
