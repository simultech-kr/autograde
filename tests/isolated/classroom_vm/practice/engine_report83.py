"""Render the classroom experiment directly from its four verified observations."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from math import ceil
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[3])]
from practice import engine83, engine_unit83
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require

SCRIPT = """const limit = document.querySelector("input");
const caption = document.querySelector("output");
function compare(){
 const rows = [...document.querySelectorAll("tr[data-p95]")];
 const criteria = Number(limit.value);
 let within = 0;
 for (const row of rows) {
   const p95 = Number(row.dataset.p95), max = Number(row.dataset.max);
   const ok = p95 <= criteria && max <= 60;
   if (ok) within++;
   row.lastElementChild.textContent = ok ? "이내" : max>60 ? "최장 초과" : "P95 초과";
   row.lastElementChild.className = ok ? "ok" : "late";
 }
 caption.textContent = criteria + "초 · " + within + " / 8회 이내";
 document.querySelector(".marker").style.left = (criteria / Number(limit.dataset.scale) * 100) + "%";
}
limit.addEventListener("input",compare);
compare();"""

TEMPLATE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@CSP@'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>40명 동시 제출 시험 · Autograde R10.49.62</title>
<style>
:root{color-scheme:light dark;--ink:#142b43;--muted:#4a6075;--edge:#ccd7e2;--bg:#fff;--track:#eff4f8;--disk:#566e86;--ram:#067a70;--over:#ab441e}
@media(prefers-color-scheme:dark){:root{--ink:#f4f8ff;--muted:#bdcde0;--bg:#111e2e;--edge:#415774;--track:#21354f;--disk:#93abbf;--ram:#62dcd2;--over:#ffb38a}}
*{box-sizing:border-box}body{font:16px/1.55 system-ui,sans-serif;margin:0 auto;padding:26px 20px 35px;background:var(--bg);color:var(--ink);max-width:980px;word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{display:flex;justify-content:space-between;font-size:14px;color:var(--muted);border-bottom:1px solid var(--edge);padding-bottom:10px}header b{color:var(--ink)}
h1{font-size:clamp(25px,4vw,34px);letter-spacing:-.04em;margin:18px 0 0}h2{font-size:20px;margin:24px 0 8px}p{margin:5px 0 10px;color:var(--muted)}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:36px;align-items:start}.control{background:var(--track);border-radius:8px;padding:18px;margin-top:24px}
.control p,.note{font-size:14px}output{display:block;font-size:21px;font-weight:700;color:var(--ram)}input{display:block;width:100%;margin:6px 0 2px;min-height:34px;accent-color:var(--ram)}
.chart{position:relative}.bar{display:grid;grid-template-columns:94px auto 84px;align-items:center;margin:6px 0;gap:12px;font-size:15px}.bar strong{text-align:right}
.track{background:var(--track);height:16px}.fill{display:block;background:var(--disk);height:100%}.ram .fill{background:var(--ram)}
.marker{position:absolute;border-left:2px dashed var(--over);height:100%;top:0}.axis{position:absolute;top:0;bottom:0;left:106px;right:96px}
table{width:100%;border-collapse:collapse;font-size:15px}td,th{border-bottom:1px solid var(--edge);padding:8px 10px;text-align:right}
thead th{background:var(--track);color:var(--muted);font-size:14px}th:first-child,td:nth-child(2),thead th:nth-child(2){text-align:left}
th[scope=row]{font-weight:600}.ok,.late{font-weight:700;color:var(--ram)}.late{color:var(--over)}
footer{font-size:14px;border-top:1px solid var(--edge);margin-top:16px;padding-top:10px;color:var(--muted)}footer b{color:var(--ink)}
@media(max-width:760px){.layout{grid-template-columns:1fr;gap:0}.control{margin-top:10px}td,th{padding:7px 5px}.phase{display:none}}
@media(max-width:530px){body{padding:16px 10px}table,thead th,header{font-size:12px}th,td{padding:8px 2px}.bar{font-size:14px;grid-template-columns:78px auto 66px;gap:6px}.axis{left:84px;right:72px}h2{font-size:18px}p{font-size:14px}}
@media print{body{font-size:10pt;max-width:none;padding:0;print-color-adjust:exact}.layout{grid-template-columns:1fr 235px;gap:14px}th,td{padding:5px 4px}input{display:none}.phase{display:table-cell}.control{padding:10px}h2{margin-top:15px}h1{font-size:22pt}table,thead th,footer,.note,.control p{font-size:9pt}}
</style></head><body>
<header><b>Autograde · R10.49.62</b><span>기관 내부 평가용</span></header>
<h1>40명이 함께 제출할 때의 대기 시간</h1>
<p>Ubuntu ARM64 가상 서버 · 8 vCPU · 8 GiB · 작업자 8개 · 모의 답안 320건</p>
<div class="layout"><section>
<h2>제출 후 점수를 볼 때까지</h2>
<p class="note">학생 40명 중 38번째로 빠른 시간(P95)을 구한 뒤 같은 조건 두 회의 중앙값을 표시했습니다. 점선은 선택한 P95 기준입니다.</p>
<div class="chart">@BARS@<div class="axis" aria-hidden="true"><div class="marker" style="left:@MARK@%"></div></div></div>
</section><section class="control">
<label for="goal">P95 허용 시간 조정</label>
<input id="goal" type="range" value="45" min="1" max="60" step="1" data-scale="@SCALE@">
<output for="goal" aria-live="polite">@INITIAL@</output>
<p>각 회차에서 P95와 최장 60초 조건을 함께 봅니다. 설정은 저장되지 않습니다.</p></section></div>
<h2 id="runs">회차별 측정값 <small>· 초</small></h2>
<table aria-labelledby="runs"><thead><tr><th>저장소</th><th>제출</th><th class="phase">대기 P95</th><th class="phase">채점 P95</th><th>결과 P95</th><th>최장</th><th>기준</th></tr></thead>
<tbody>@ROWS@</tbody></table>
<p class="note">대기는 접수부터 채점 시작까지, 채점은 시작부터 완료까지입니다. 구간마다 해당 학생이 달라 P95를 더할 수 없습니다.</p>
<footer><b>확인 범위</b> · 개발 장비 한 대의 합성 시험입니다. 임시 저장소는 전용 도구를 사용했고 디스크는 같은 설정의 엔진에 직접 연결했습니다. 학생 자료는 두 조건 모두 일반 디스크에 뒀습니다. 별도 표준판에서 systemd 기동과 종료를 두 번 확인했습니다. 실제 교실 성능이나 판매 승인 여부는 이 표로 판단할 수 없습니다.</footer>
<script>@SCRIPT@</script></body></html>
"""


def render(measurements, system):
    obs = system["observed"]
    _require(obs["inputs"][engine_unit83.TOOL] == engine83.TOOL
             and obs["starts"] == 2 and obs["residual_mounts"] == 0 and obs["orphan_containers"] == 0,
             "점검한 제품과 서비스가 다릅니다.")
    rows = measurements["measurements"]
    _require([r["name"] for r in rows] == list(engine83.ROUNDS)
             and all(r["portal_results"] == 80 and r["previous_verified"] == r["verified_latest"] == 40
                     for r in rows), "성능 비교에 필요한 시험이 누락됐습니다.")
    groups = measurements["median_of_two"]
    labels = {"ext4": "디스크", "tmpfs": "임시"}
    scale = max(60, 10 * ceil(max(w["visible_p95"] for r in rows for w in r["waves"].values()) / 10))
    bars, details, count = [], [], 0
    for phase, label in (("first", "최초"), ("final", "재제출")):
        for fs, title in labels.items():
            time = groups[fs][phase]["visible_p95"]
            kind = "ram" if fs == "tmpfs" else "disk"
            bars.append(f'<div class="bar {kind}"><span>{label} · {title}</span>'
                        f'<span class="track"><i class="fill" style="width:{time*100/scale:.4f}%"></i></span>'
                        f'<strong>{time:.3f}초</strong></div>')
    for index, row in enumerate(rows, 1):
        for phase, label in (("first", "최초"), ("final", "재제출")):
            wave = row["waves"][phase]
            p95, maximum = wave["visible_p95"], wave["visible_max"]
            ok = maximum <= 60 and p95 <= 45
            count += ok
            verdict = "이내" if ok else "최장 초과" if maximum > 60 else "P95 초과"
            details.append(f'<tr data-p95="{p95}" data-max="{maximum}">'
                           f'<th scope="row">{index} · {labels[row["data_fs"]]}</th><td>{label}</td>'
                           f'<td class="phase">{wave["queue_p95"]:.3f}</td><td class="phase">{wave["grading_p95"]:.3f}</td>'
                           f'<td>{p95:.3f}</td><td>{maximum:.3f}</td><td class="{"ok" if ok else "late"}">{verdict}</td></tr>')
    replacements = dict(SCRIPT=SCRIPT, BARS="".join(bars), ROWS="".join(details), MARK=f"{4500/scale:.4f}",
                        CSP=b64encode(sha256(SCRIPT.encode()).digest()).decode(), SCALE=str(scale),
                        INITIAL=f"45초 · {count} / 8회 이내")
    text = TEMPLATE
    for key, value in replacements.items():
        text = text.replace("@" + key + "@", value)
    return text.encode()


def main():
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("data", type=_cli_path)
    cli.add_argument("service", type=_cli_path)
    cli.add_argument("output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    data = render(engine83.summarize(args.data), engine_unit83.replay(args.service))
    if not args.check:
        receive._write(args.output, data)
    _require(_read(args.output, 65536) == data, "저장한 비교 화면을 확인하세요.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
