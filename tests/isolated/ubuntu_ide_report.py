"""Ubuntu ARM64 표준판과 Google 연동판의 40명 모의 수업 보고서를 만듭니다."""
from argparse import ArgumentParser
import json
from math import ceil
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
_path = sys.path[:]
try:
    sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE), str(HERE.parents[1])]
    from first_class_verify import validate_capacity
    # The .62 verifier is loaded lazily by validate_capacity, after sys.path is restored.
    import receipt_verify  # noqa: F401
    from capacity_report import LABELS, STAGES, chart
    from scripts.delivery_signature.verify import _unique
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = _path


_STYLE = """
:root{color-scheme:light dark;--bg:#f5f7fb;--paper:#fff;--ink:#152742;--muted:#465974;--rule:#d3ddea;
--blue:#154fb2;--tint:#edf4ff;--green:#08694d}
@media screen and (prefers-color-scheme:dark){:root{--bg:#101926;--paper:#17263b;--ink:#f4f7fc;
--muted:#c3d1e5;--rule:#425570;--blue:#9cc5ff;--tint:#20395d;--green:#71e8c3}}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--bg);font:1rem/1.6 system-ui,sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
.wrap{width:min(72rem,100% - 2rem);margin:auto}header{background:var(--paper);border-bottom:1px solid var(--rule)}
header .wrap{display:flex;justify-content:space-between;flex-wrap:wrap;padding:.9rem 0;color:var(--blue)}
header span,small,p,figcaption{color:var(--muted)}h1,h2,h3,p,dl,dd,figure{margin:0}
h1{font-size:clamp(1.6rem,4vw,2.15rem);margin-top:1.5rem;letter-spacing:-.04em}
h2{font-size:1.35rem}h3{font-size:1rem;margin-top:1.3rem}p{margin-top:.35rem}
.grid,.plots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
.grid{margin:1.35rem 0}article{background:var(--paper);border:1px solid var(--rule);padding:1.25rem;border-radius:.6rem}
table{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:1rem}
th,td{padding:.5rem .4rem;border-bottom:1px solid var(--rule);text-align:right}
th:first-child{text-align:left;width:45%}tbody th{font-weight:500}thead{font-size:.92rem;color:var(--muted)}
tbody tr:last-child{background:var(--tint);color:var(--blue)}tbody tr:last-child>*{font-weight:700}
dl{margin-top:.3rem}dl div{display:flex;justify-content:space-between;gap:.5rem;padding:.2rem 0}
dd{font-weight:650;text-align:right}dl div:first-child dd{color:var(--blue);font-size:1.15rem}
article p,figcaption{font-size:.9rem}.plots{margin-top:.55rem;gap:.65rem}
svg{display:block;width:100%;height:auto}svg text{font:17px system-ui,sans-serif;fill:var(--muted)}
path{fill:none;stroke:currentColor;stroke-width:3}.axis{color:var(--rule);stroke-width:1}
.waiting{color:var(--blue)}.grading{color:var(--green);stroke-dasharray:7 4}
aside{border-left:.22rem solid var(--blue);padding-left:1rem;margin-bottom:1.6rem}
aside h2,footer h2{font-size:1.12rem}footer{border-top:1px solid var(--rule);padding:1rem 0 2rem}
ol{margin:.4rem 0;padding-left:1.35rem}li{padding:.14rem 0}
@media(max-width:62rem){.grid{grid-template-columns:1fr}.wrap{max-width:42rem}}
@media(max-width:32rem){.wrap{width:calc(100% - 1.2rem)}article{padding:.8rem}.plots{grid-template-columns:1fr}
th,td{padding:.45rem .1rem}table,dl{font-size:.9rem}th:first-child{width:41%}}
@media print{:root{color-scheme:light}body{font-size:9pt;background:white}.wrap{max-width:none;width:100%}
.grid,.plots{grid-template-columns:repeat(2,minmax(0,1fr))}article{padding:.7rem}article,aside,footer{break-inside:avoid}}
"""


def _panel(row, limit):
    edition = LABELS[row["edition"]]
    metrics, waves, refresh = row["metrics"], row["waves"], row["refresh"]
    rows, plots = [], []
    for label, key in (("접수 응답", "receipt"), ("채점 대기", "receipt_to_running"),
                       ("채점 작업", "running_to_graded"), ("접수 → 공개", "receipt_to_publication"),
                       ("요청 → 점수 확인", "visible")):
        cells = []
        for stage in STAGES:
            pair = (metrics[f"{stage}_{key}_seconds"] if key in ("receipt", "visible")
                    else waves[stage][key + "_seconds"])
            cells.append(f'<td>{pair["p95"]:.3f}</td>')
        rows.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    for stage, title in STAGES.items():
        wave = waves[stage]
        plots.append(f'<figure><figcaption>{title} · 최대 대기 {wave["queue_peak"]}건</figcaption>'
                     f'{chart(wave, row["students"], limit)}</figure>')
    late = refresh["late_publication_to_visible_seconds"]
    late_p95 = f'{late["p95"]:.3f}초' if late else "해당 없음"
    after = refresh["pauses_after_minute"]
    return f"""<article aria-labelledby="{row['edition']}"><h2 id="{row['edition']}">{edition}</h2>
    <p>접수 {metrics['submissions']}건 · 점수 확인 {metrics['portal_results']}건 · 이전 최고점 대조 {metrics['previous_verified']}명</p>
    <p class="retries">혼잡 응답 후 재시도 {metrics['retries']['web_busy']}회 · 요청 제한 후 재시도 {metrics['retries']['web_429']}회</p>
    <table aria-label="{edition} 제출 단계별 p95 시간">
    <thead><tr><th scope="col">p95 (초)</th><th scope="col">첫 제출</th><th scope="col">재제출</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table>
    <h3>점수 공개 → HTTPS 응답</h3>
    <dl><div><dt>두 차례 제출 전체 p95</dt><dd>{refresh['publication_to_visible_seconds']['p95']:.3f}초</dd></div>
    <div><dt>접수 후 60초 이상 걸려 공개된 제출</dt><dd>{refresh['published_after_minute']}건</dd></div>
    <div><dt>그중 공개 → 응답 p95</dt><dd>{late_p95}</dd></div></dl>
    <p>접수 60초 이후 재조회 대기 {sum(after.values()):,}회<br>
    1초 간격 {after.get('1', 0):,}회 · 3초 간격 {after.get('3', 0):,}회 · 15초 간격 {after.get('15', 0):,}회</p>
    <h3>시간에 따른 채점 대기와 처리 건수</h3>
    <p><b class="waiting">실선 · 대기</b>　<b class="grading">점선 · 채점 중</b></p>
    <div class="plots">{''.join(plots)}</div></article>"""


def render(folder: Path, release: int = 61) -> str:
    """Validate both receipts before deriving any display values or chart scales."""
    _require(type(release) is int and release in (61, 62), "Unsupported report version")
    rows = []
    for edition in ("standard", "google"):
        row = json.loads(_read(folder / f"{edition}.json", 1 << 20), object_pairs_hook=_unique)
        validate_capacity(row, edition, "capacity40", release)
        rows.append(row)
    limit = ceil(max(w["timeline"][-1][0] for row in rows for w in row["waves"].values()))
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>40명 동시 제출 시험 · Autograde R10.49.{release}</title><style>{_STYLE}</style></head>
<body><header><div class="wrap"><b>Autograde · 수업 운영</b><span>R10.49.{release} · Ubuntu 24.04 ARM64</span></div></header>
<main class="wrap"><h1>40명 동시 제출 시험</h1>
<p>각 설치판에서 모의 학생 40명이 Python 과제를 한 번씩 제출하고 다시 제출했습니다. 채점 작업자는 4개입니다.</p>
<p>p95는 빠른 순서로 40건 중 38번째, 80건 중 76번째 시간입니다. 구간별 p95를 더하면 전체 시간이 되지 않습니다.</p>
<div class="grid">{''.join(_panel(row, limit) for row in rows)}</div>
<aside><h2>측정 범위와 한계</h2>
<p>시험 도구는 혼잡 응답이 오면 같은 제출 번호로 다시 요청합니다. 학생 포털에서는 접수가 불확실할 때 먼저 접수 여부를 조회합니다.
재시도 횟수는 제출 건수와 별도로 집계했습니다.</p>
<p>접수 응답과 점수 확인은 제출 요청부터 잽니다. 점수 확인은 해당 제출의 점수가 포함된 첫 HTTPS 응답을 받은 시점입니다.
공개 후 응답 시간에는 포털의 재조회 대기가 포함됩니다. 그래프는 약 0.25초마다 수집해 짧은 변화가 빠질 수 있습니다.</p>
<p>가상 머신 안에서 합성 계정과 로컬 HTTPS로 웹 제출을 시험했습니다. 실제 실습실 PC와 교내망, 브라우저 화면 표시,
IDE 제출, 실제 Google 계정 인증은 시험하지 않았습니다. 같은 호스트에서 다른 시험도 동시에 실행해 처리 시간이 달라질 수 있습니다.
이 결과로 운영 정원이나 두 설치판의 속도 차이를 확정할 수 없습니다.</p></aside>
<footer><h2>교수자가 수업 전에 확인할 사항</h2>
<ol><li>실제 학생 PC에서 포털 로그인과 과제 다운로드를 확인하세요. Google 연동 수업은 수강 명단과의 일치도 확인하세요.</li>
<li>예상 인원이 동시에 제출할 때 접수 응답과 채점 대기 시간을 구분해 확인하세요. 접수된 답안은 결과가 늦어도 다시 제출할 필요가 없습니다.</li>
<li>시험용 계정으로 낮은 점수를 다시 받아 최신 점수와 이전 최고점이 학생 화면과 교수자 화면에서 일치하는지 확인하세요.</li></ol>
</footer></main></body></html>
"""


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=_cli_path, help="standard.json과 google.json이 있는 폴더")
    parser.add_argument("--release", type=int, choices=(61, 62), default=61)
    parser.add_argument("--output", type=_cli_path, required=True, help="새 HTML 파일 경로")
    args = parser.parse_args()
    try:
        _require(args.output.parent.resolve(strict=True) == args.output.parent, "출력 폴더를 확인하세요.")
        page = render(args.folder, args.release)
        with args.output.open("x", encoding="utf-8") as out:
            out.write(page)
    except FileExistsError:
        parser.error("같은 이름의 파일이 있습니다. 새 출력 경로를 지정하세요.")
    except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError):
        parser.error(f"R10.49.{args.release} 모의 수업 기록 두 개와 출력 경로를 확인하세요.")


if __name__ == "__main__":
    main()
