"""Compare institutional Python worker settings offline. Python 3.12, standard library only."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re

WAVES = {"first": "첫 제출", "final": "재제출"}
WEB_RETRY_STAGES = {"login": "로그인·수업 열기", "practice": "실습 ZIP", "first": "첫 제출·점수 확인",
                    "final": "재제출·점수 확인", "export": "결과 대조", "logout": "로그아웃·세션 확인"}
STAGES = {"receipt_to_running_seconds": "채점 대기",
          "running_to_graded_seconds": "과제 준비와 채점",
          "graded_to_publication_seconds": "점수 공개 처리"}
TOTAL = "receipt_to_publication_seconds"
HASHES = {"kit_sha256": "서버", "runner_sha256": "시험 도구", "image_sha256": "채점 이미지"}
IDENTITY = ("os", "arch", "python", "image_platform", *HASHES)
BASE = {"schema", "synthetic", "production_approved", "passed", "started_utc", "runs", *IDENTITY}
CORE_CHECKS = {"worker_count", "phases", "runtime", "repeat_install", "css_failure", "api_failure", "readiness", "probe",
               "mfa", "export", "scores", "backup", "tls_cli", "preview", "delivery"}
INVALID = "두 설정 모두 --phases 옵션으로 신규 설치 동시 제출 시험을 마쳤는지 확인하세요."
MISMATCH = "같은 장비와 설치본, 채점 이미지, 도구, 학생 수로 측정한 서로 다른 작업자 수를 비교하세요."


def _require(condition, message=INVALID):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _load(path):
    _require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 64 * 1024)
    try:
        return json.loads(path.read_bytes(), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError(INVALID) from None


def _time(value):
    _require(type(value) is dict and set(value) == {"p95", "max"})
    _require(all(type(t) in (float, int) and 0 <= t <= 1800 and round(t, 3) == t for t in value.values()))
    _require(value["p95"] <= value["max"])


def _validate(report):
    """Only typed aggregates are rendered. No path, log, host name or identifier is copied."""
    _require(type(report) is dict and set(report) == BASE)
    _require(report["schema"] == "autograde.institution-rehearsal.v1"
             and report["synthetic"] is True and report["production_approved"] is False
             and report["passed"] is True)
    _require(all(type(report[k]) is str and report[k] for k in (*IDENTITY, "started_utc")))
    _require(all(re.fullmatch(r"[0-9a-f]{64}", report[k]) for k in HASHES))
    _require(report["image_platform"] in {"linux/arm64", "linux/amd64"}
             and report["arch"] in {"arm64", "aarch64", "x86_64", "amd64"}
             and re.fullmatch(r"3\.12\.[0-9]{1,3}", report["python"]))
    try:
        started = datetime.fromisoformat(report["started_utc"])
    except ValueError:
        raise ValueError(INVALID) from None
    _require(started.utcoffset() is not None and not started.utcoffset())
    _require(type(report["runs"]) is list and len(report["runs"]) == 1)
    run = report["runs"][0]
    _require(type(run) is dict)
    route = "web_capacity" if "web_capacity" in run else "capacity"
    web = route == "web_capacity"
    _require(set(run) == {"passed", "scenario", "seconds", "checks", "phases", route}
             and run["scenario"] == "fresh" and run["passed"] is True
             and type(run["seconds"]) in (float, int) and 0 < run["seconds"] <= 3600)
    checks = run["checks"]
    _require(type(checks) is dict and CORE_CHECKS | {route} <= checks.keys()
             and checks.keys() & {"web_capacity", "capacity"} == {route}
             and all(v is True for v in checks.values()))
    m = run[route]
    _require(type(m) is dict and type(m.get("students")) is int and 20 <= m["students"] <= 60
             and type(m.get("workers")) is int and 1 <= m["workers"] <= 16)
    n = m["students"]
    counts = dict(submissions=2*n, replays=2*((n+4)//5), improved=(n+1)//2, regressed=n//2,
                  verified_exports=2, portal_results=2*n, previous_verified=n, verified_logouts=n)
    times = {"setup_seconds", "first_receipt_seconds", "first_result_seconds",
             "final_receipt_seconds", "final_result_seconds"}
    if web:
        counts.update(practice_downloads=n, web_submissions=2*n, ide_claims=0, cross_student_denials=1)
        times.update({"practice_seconds", "first_visible_seconds", "final_visible_seconds"})
    expected = {"students", "workers", "retries", *counts, *times}
    if web and "retry_stages" in m:
        expected.add("retry_stages")
    if web and "guidance" in m:
        expected.add("guidance")
        notes = m["guidance"]
        checked = dict(messages=n, acknowledged=n, retained=n, other_student_denied=1,
                       stale_denied=1, replay_verified=1)
        _require(notes == checked and all(type(count) is int for count in notes.values()))
    if web and "restore" in m:
        expected.add("restore")
        restored = m["restore"]
        recovered = dict(verified_latest=n, stale_denied=1, other_student_denied=1)
        _require(type(restored) is dict and set(restored) == {*recovered, "restore_seconds"}
                 and all(type(restored[k]) is int and restored[k] == v for k, v in recovered.items()))
        _time(restored["restore_seconds"])
    _require(set(m) == expected
             and all(type(m[k]) is int and m[k] == v for k, v in counts.items()))
    retry_keys = {"web_429", "web_busy"} if web else {"web_429", "api_429", "api_busy", "result", "catalog"}
    _require(type(m["retries"]) is dict and set(m["retries"]) == retry_keys
             and all(type(v) is int and 0 <= v <= 100*n for v in m["retries"].values()))
    if "retry_stages" in m:
        stages = m["retry_stages"]
        _require(type(stages) is dict and stages.keys() == WEB_RETRY_STAGES.keys())
        for stage, values in stages.items():
            _require(type(values) is dict and values.keys() == retry_keys
                     and all(type(v) is int and 0 <= v <= 100*n for v in values.values())
                     and (stage in WAVES or values["web_busy"] == 0))
        _require(all(sum(values[k] for values in stages.values()) == m["retries"][k] for k in retry_keys))
    for key in times:
        _time(m[key])
    phases = run["phases"]
    _require(type(phases) is dict and phases.keys() == WAVES.keys())
    for wave, phase in phases.items():
        _require(type(phase) is dict and set(phase) == {"submissions", *STAGES, TOTAL}
                 and type(phase["submissions"]) is int and phase["submissions"] == n)
        for k in (*STAGES, TOTAL):
            _time(phase[k])
        total = phase[TOTAL]
        _require(total == m[wave + "_result_seconds"] and 0 < total["p95"] <= total["max"] <= 360
                 and all(phase[k][p] <= total[p] for k in STAGES for p in total)
                 and total["max"] <= sum(phase[k]["max"] for k in STAGES) + .002001)
        if web:
            visible = m[wave + "_visible_seconds"]
            _require(all(visible[p] >= total[p] for p in total))
    return route, m, phases


def _pair(left, right):
    route, before, p = _validate(left)
    other, after, q = _validate(right)
    _require(route == other, "웹 시험끼리 또는 IDE API 시험끼리 비교하세요.")
    _require(all(left[k] == right[k] for k in IDENTITY) and before["students"] == after["students"]
             and before["workers"] != after["workers"]
             and left["runs"][0]["checks"].keys() == right["runs"][0]["checks"].keys(), MISMATCH)
    return route, before, after, p, q


def _delta(a, b):
    delta = round(b - a, 3)
    if delta == 0:
        return "<strong>동일</strong>"
    label, css = ("단축", "faster") if delta < 0 else ("증가", "slower")
    return f'<strong class="{css}">{abs(delta):.3f}초 {label}</strong>'


def _card(title, a, b, left, right, limit):
    lines = "".join(
        f'<div class="line"><span>{w}개</span><div aria-hidden="true"><i style="width:{v/limit:.3%}"></i></div>'
        f'<b>{v:.3f}초</b></div>' for w, v in ((left, a), (right, b)))
    return f'<article><div class="flex"><h3>{title}</h3>{_delta(a,b)}</div>{lines}</article>'


def _row(label, a, b):
    cells = "".join(f'<td>{m["p95"]:.3f}<small>{m["max"]:.3f}</small></td>' for m in (a,b))
    return f'<tr><th scope="row">{label}</th>{cells}<td>{_delta(a["p95"],b["p95"])}</td></tr>'


def _table(caption, rows, a, b):
    return f"""<table><caption>{caption}</caption>
<thead><tr><th scope="col">구간</th><th scope="col">{a}개</th><th scope="col">{b}개</th>
<th scope="col">P95 변화</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"""


def _route(pair):
    route, left, right, p, q = pair
    web = route == "web_capacity"
    if web:
        title, label = "학생 웹", "제출 요청부터 포털 점수 확인까지"
        note = "접수와 채점, 포털의 주기적인 결과 조회를 포함합니다. 브라우저에서 화면을 그리는 시간은 제외했습니다."
    else:
        title, label = "IDE API", "접수부터 점수 공개까지"
        note = "서버가 결과를 공개한 시점까지입니다. IDE에서 학생이 점수를 보는 시점은 측정하지 않았습니다."
    a, b = left["workers"], right["workers"]
    highlight = "_visible_seconds" if web else "_result_seconds"
    limit = max(m[w + highlight]["p95"] for m in (left, right) for w in WAVES)
    cards, tables = [], []
    for w, caption in WAVES.items():
        cards.append(_card(caption, left[w + highlight]["p95"], right[w + highlight]["p95"], a, b, limit))
        rows = [_row("접수 응답", left[w + "_receipt_seconds"], right[w + "_receipt_seconds"])]
        rows.extend(_row(name, p[w][k], q[w][k]) for k, name in STAGES.items())
        rows.append(_row("접수 → 공개", p[w][TOTAL], q[w][TOTAL]))
        if web:
            rows.append(_row("요청 → 점수 확인", left[w + highlight], right[w + highlight]))
        tables.append(_table(caption + " · 구간별 소요 시간", rows, a, b))
    prep = [_row("수업 준비", left["setup_seconds"], right["setup_seconds"])]
    if web:
        prep.append(_row("실습 ZIP 받기", left["practice_seconds"], right["practice_seconds"]))
    retries = f'{a}개에서 {sum(left["retries"].values())}회, {b}개에서 {sum(right["retries"].values())}회'
    return f"""<section><div class="tag">{title} · P95</div><h2>{label}</h2><p>{note}</p>
<div class="grid">{''.join(cards)}</div>
<p class="key">각 열은 초 단위입니다. 진한 숫자는 P95, 아래 숫자는 최댓값입니다.</p>
<div class="grid">{''.join(tables)}</div>
<p class="foot"><b>자동 재시도</b>　{retries}입니다. 중복 접수 확인을 위해 설정마다
같은 요청을 {left['replays']}회 다시 보낸 횟수는 제외했습니다.</p>
<details><summary>제출 전 준비 시간 보기</summary>{_table(title + " · 수업 준비", prep, a, b)}</details></section>"""


def _target(pairs, seconds):
    """Screen both waves, keeping the timing boundary specific to each channel."""
    if seconds is None:
        return ""
    _require(type(seconds) is int and 1 <= seconds <= 360, "목표 시간은 1~360초의 정수로 지정하세요.")
    cards, candidates = [], []
    for index in (1, 2):
        count = pairs[0][index]["workers"]
        rows, retries = [], 0
        for pair in pairs:
            web = pair[0] == "web_capacity"
            name, suffix = (("웹 점수 확인", "_visible_seconds") if web else ("IDE 서버 공개", "_result_seconds"))
            m = pair[index]
            retries += sum(m["retries"].values())
            for wave, caption in WAVES.items():
                times = m[wave + suffix]
                rows.append((times["p95"], times["max"], f"{name} · {caption}"))
        slowest, _, label = max(rows)
        peak = max(t[1] for t in rows)
        hit = slowest <= seconds
        if hit and not retries:
            candidates.append(count)
        cards.append(f"""<article><div class="flex"><h3>작업자 {count}개</h3>
<strong class="{'faster' if hit else 'slower'}">{'시간 목표 충족' if hit else '목표 초과'}</strong></div>
<p>{label} <b>{slowest:.3f}초</b> (가장 긴 P95)</p>
<p>전체 최댓값 {peak:.3f}초 · 자동 재시도 {retries}회</p></article>""")
    if candidates:
        chosen = min(candidates)
        action = (f"작업자 {chosen}개로 수업용 문제를 다시 시험하세요. "
                  "시간 목표를 충족하고 자동 재시도가 없었던 설정 중 작업자 수가 가장 적습니다.")
    else:
        action = ("두 설정 모두 추가 확인이 필요합니다. 아래에서 목표를 넘은 구간과 자동 재시도 횟수를 확인하고 "
                  "채점 장비의 여유와 접속 제한을 점검하세요.")
    boundary = " IDE는 서버에서 점수를 공개한 시점까지 측정합니다." if any(p[0] == "capacity" for p in pairs) else ""
    return f"""<section aria-label="수업 목표"><h2>수업 목표 · 첫 제출과 재제출 모두 P95 {seconds}초 이내</h2>
<div class="grid">{''.join(cards)}</div><p class="hint">{action}</p>
<p class="foot">일부 학생은 더 오래 기다릴 수 있습니다. 최댓값도 함께 확인하세요.{boundary} 운영 설정은 그대로 유지됩니다.</p></section>"""


def render_comparison(left: dict, right: dict, *, ide_baseline=None, ide_candidate=None, target_seconds=None) -> str:
    pairs = [_pair(left, right)]
    if ide_baseline is not None or ide_candidate is not None:
        other = _pair(ide_baseline, ide_candidate)
        _require(pairs[0][0] == "web_capacity" and other[0] == "capacity"
                 and all(left[k] == ide_baseline[k] for k in IDENTITY)
                 and all(pairs[0][i][key] == other[i][key] for i in (1,2) for key in ("students","workers")),
                 "웹과 IDE API의 학생 수와 두 작업자 설정의 순서, 장비 구성과 시험 도구를 맞추세요.")
        pairs.append(other)
    _, before, after, *_ = pairs[0]
    hashes = "".join(f'<dt>{label}</dt><dd><code>{left[k]}</code></dd>' for k, label in HASHES.items())
    a, b, n = before["workers"], after["workers"], before["students"]
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Python 수업 · 채점 작업자 수 비교 · Autograde</title><style>{STYLE}</style></head>
<body><header><div class="flex"><b>Autograde</b><span>Python 수업 · 모의 시험</span></div></header>
<main><h1>채점 작업자 {a}개와 {b}개 비교</h1>
<p>모의 학생 {n}명이 동시에 제출하고 한 번 더 제출했습니다. 각 경로와 설정에서
답안 {2*n}건의 점수, 학생 {n}명의 이전 점수와 정산 파일 2건을 대조했습니다.</p>
<p class="hint"><b>P95 읽는 법</b>　{n}명의 시간을 짧은 순으로 정렬했을 때 {(95*n+99)//100}번째 기록입니다.
단계마다 순서가 달라지므로 구간별 P95의 합과 전체 P95는 다를 수 있습니다.</p>
{_target(pairs, target_seconds)}
{''.join(map(_route,pairs))}
<section><h2>수업 전에 확인할 점</h2>
<p>채점 대기가 줄어도 개별 과제의 준비와 채점 시간이 길어질 수 있습니다. 학교 장비에서 수업용 문제로
반복 측정하고 CPU와 메모리 여유, 학생이 기다릴 수 있는 시간을 함께 확인하세요.</p>
<p>각 설정에서 모의 시험 한 번씩을 비교했습니다. 실제 실습실 PC와 교내망은 따로 점검하세요.
이 표는 운영 설정을 변경하거나 배포를 승인하지 않습니다.</p>
<details><summary>시험 구성과 SHA-256 확인</summary>
<p>Python {left['python']} · {left['arch']} · 채점 환경 {left['image_platform']}</p>
<p>두 설정의 운영체제와 도구 정보가 일치합니다. 동일한 물리 장비에서 실행했는지, 파일이 신뢰할 수 있는
출처에서 왔는지는 담당자가 별도로 확인하세요.</p><dl>{hashes}</dl></details></section>
</main></body></html>"""


STYLE = """
:root{color-scheme:light dark;--ink:#182b42;--muted:#50637a;--base:#f5f7fa;--sheet:white;--line:#d6dfea;
--blue:#1858bf;--accent:#145ed3;--track:#e7edf4;--old:#7186a2;--good:#006450;--warn:#9f440b;--info:#e7efff}
@media(prefers-color-scheme:dark){:root{--ink:#edf4ff;--muted:#b8c9df;--base:#101622;--sheet:#172235;
--line:#394a62;--blue:#9abfff;--accent:#82b2ff;--track:#33445e;--old:#95a4ba;--good:#77dfc1;
--warn:#ffbe86;--info:#1b3053}}
*{box-sizing:border-box}body{background:var(--base);color:var(--ink);margin:0;word-break:keep-all;
overflow-wrap:anywhere;font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
header{background:var(--sheet);border-bottom:1px solid var(--line)}
header>div,main{width:min(1080px,92%);margin:auto}
.flex{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
header>div{padding:14px 0;font-size:14px;color:var(--muted)}
header b{font-size:20px;letter-spacing:-.8px;color:var(--blue)}
main{padding:32px 0 60px}h1,h2,h3{margin:0;line-height:1.3;letter-spacing:-.04em}
h1{font-size:clamp(25px,4vw,36px)}h2{font-size:clamp(21px,3vw,26px)}h3{font-size:17px}
p{color:var(--muted);margin:10px 0 0}p b{color:var(--ink)}
.hint{background:var(--info);padding:14px 18px;border-radius:9px;color:var(--ink);margin-top:16px;font-size:15px}
section{margin-top:34px}.tag{color:var(--blue);font-weight:700;margin-bottom:4px;font-size:15px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:14px}
article,table{background:var(--sheet);border:1px solid var(--line);border-radius:12px}
article{padding:18px 20px}.line{display:grid;grid-template-columns:3em 1fr auto;gap:10px;align-items:center;
margin-top:12px}.line div{background:var(--track);border-radius:5px;overflow:hidden}
.line span{color:var(--muted);font-size:15px}.line b{text-align:right;min-width:7.4ch}
.line i{display:block;height:11px;background:var(--old)}.line:last-child i{background:var(--accent)}
.key,.foot{font-size:14px}.key{margin-top:20px}
table{width:100%;border-spacing:0;font-size:15px;overflow:hidden;align-self:start}
caption{text-align:left;font-size:16px;font-weight:bold;margin:0 0 8px}
td,th{padding:9px 12px;text-align:right}th:first-child{text-align:left;width:31%}
thead{background:var(--track);color:var(--muted)}tbody th{font-weight:500}tbody :is(td,th){border-top:1px solid var(--line)}
td{font-weight:600}td small{display:block;font-weight:400;color:var(--muted);font-size:.9em}
.faster{color:var(--good)}.slower{color:var(--warn)}
details{border-top:1px solid var(--line);margin-top:20px;font-size:14px}
summary{color:var(--blue);cursor:pointer;padding:14px 0;font-weight:700}
summary:focus-visible{outline:3px solid var(--blue);outline-offset:4px}
dl{display:grid;grid-template-columns:auto 1fr;gap:8px 16px}dd{margin:0}
@media(max-width:940px){.grid{grid-template-columns:minmax(0,1fr);gap:14px}}
@media(max-width:520px){main{padding-top:24px}article{padding:15px}table{font-size:14px}
td,th{padding:8px 4px}th:first-child{width:25%}td:last-child{width:24%}body{font-size:15px}.hint{padding:12px}}
@media print{header{display:none}main{width:100%;padding:0}article,table{break-inside:avoid}
body,table{font-size:10pt}section{margin-top:18px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}
td,th{padding:4px}.line div{print-color-adjust:exact}h2,p{break-after:avoid}}
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="모의 수업의 채점 작업자 수에 따른 시간 변화를 비교합니다.")
    parser.add_argument("baseline", type=Path, help="기준 설정 시험 JSON")
    parser.add_argument("candidate", type=Path, help="비교 설정 시험 JSON")
    parser.add_argument("--ide-baseline", type=Path, help="웹과 함께 표시할 IDE API 기준 설정 시험 JSON")
    parser.add_argument("--ide-candidate", type=Path, help="웹과 함께 표시할 IDE API 비교 설정 시험 JSON")
    parser.add_argument("--target-seconds", type=int, help="첫 제출과 재제출에 적용할 P95 목표 시간(초)")
    parser.add_argument("--output", required=True, type=Path, help="새 HTML 파일")
    args = parser.parse_args(argv)
    if bool(args.ide_baseline) != bool(args.ide_candidate):
        parser.error("웹 보고서에 IDE API 결과를 추가할 때는 두 설정의 JSON을 모두 지정하세요.")
    if args.output.suffix.lower() != ".html":
        parser.error("새 HTML 파일 경로를 지정하세요.")
    try:
        doc = render_comparison(_load(args.baseline), _load(args.candidate),
                                ide_baseline=_load(args.ide_baseline) if args.ide_baseline else None,
                                ide_candidate=_load(args.ide_candidate) if args.ide_candidate else None,
                                target_seconds=args.target_seconds)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(doc)
    except ValueError as error:
        parser.error(str(error))
    except OSError:
        parser.error("시험 JSON을 읽을 수 있는지, 결과를 저장할 새 경로인지 확인하세요.")
    print("비교 보고서를 저장했습니다. HTML 파일을 브라우저에서 열어 주세요.")


if __name__ == "__main__":
    main()
