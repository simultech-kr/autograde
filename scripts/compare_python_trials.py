"""Build a local, aggregate-only comparison of the two reviewed classroom trials."""
import argparse
import json
from pathlib import Path
import re
import runpy
from string import Template


CHECK = runpy.run_path(str(Path(__file__).with_name("check_python_institution.py")))
PINS = {
    "R9.5": "f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1",
    "R9.6": "3960c8b748e68e2ce7b8109e6fca9387bcca057996e04f165c40ebc10b3700d8",
}
WAVES = {"first": "첫 제출", "final": "재제출"}
STAGES = {"receipt_to_running_seconds": "채점 대기", "running_to_graded_seconds": "채점 실행",
          "graded_to_publication_seconds": "결과 공개 처리"}
TOTAL = "receipt_to_publication_seconds"
PASSED = re.compile(r"1 passed in \d+(?:\.\d+)?s(?: \(\d+:\d{2}:\d{2}\))?")
ERROR = "설치본 검사값과 합성 학생 60명의 두 제출 단계, 완료된 pytest 1건의 결과를 확인하세요."


def require(condition):
    if not condition:
        raise ValueError(ERROR)


def _metric(value):
    require(type(value) is dict and set(value) == {"p95", "max"})
    # Public aggregate values are emitted at millisecond resolution.
    require(all(type(v) in (float, int) and 0 <= v <= 360 and round(v, 3) == v for v in value.values()))
    require(value["p95"] <= value["max"])
    return value


def read(path, release):
    """Only numeric aggregate fields survive parsing. Reject combined or partial runs."""
    try:
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 128 * 1024)
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        require(lines and PASSED.fullmatch(lines[-1]) and not any(
            re.search(r"\b(?:passed in|failed in|FAILED|ERROR|skipped in)\b", s) for s in lines[:-1]))
        markers = [s for s in lines if s.startswith(("Trial archive", "CLASS_"))]
        require(len(markers) == 10 and markers[0] == "Trial archive " + PINS[release])
        require(markers[1:4] == ["CLASS_STAGE enroll", "CLASS_STAGE login", "CLASS_STAGE first"]
                and markers[5] == "CLASS_STAGE final" and markers[7:9] == ["CLASS_STAGE export", "CLASS_STAGE logout"]
                and markers[9].startswith("CLASS_METRICS "))
        metrics = CHECK["_capacity_record"](markers, 60)
        trial = {"retries": sum(metrics["retries"].values()), "setup": _metric(metrics["setup_seconds"])}
        for wave, line in zip(WAVES, (markers[4], markers[6]), strict=True):
            prefix = "CLASS_TIMING " + wave + " "
            require(line.startswith(prefix) and len(line) <= 2048)
            timing = json.loads(line[len(prefix):], object_pairs_hook=CHECK["_unique_object"])
            require(type(timing) is dict and set(timing) == {"submissions", *STAGES, TOTAL}
                    and type(timing["submissions"]) is int and timing["submissions"] == 60)
            total = _metric(timing[TOTAL])
            require(total == metrics[wave + "_result_seconds"] and total["p95"] > 0)
            for field in STAGES:
                stage = _metric(timing[field])
                require(all(stage[k] <= total[k] for k in total))
            # The maximum of total time cannot exceed the sum of the three
            # maxima, apart from their independent millisecond roundings.
            require(total["max"] <= sum(timing[k]["max"] for k in STAGES) + .002001)
            trial[wave] = {**timing, "receipt": _metric(metrics[wave + "_receipt_seconds"])}
        return trial
    except (OSError, ValueError, TypeError, KeyError, RecursionError, CHECK["Failure"]):
        raise ValueError(ERROR) from None


def _change(old, new):
    diff = round(new - old, 3)
    if not diff:
        return '<span class="steady">동일</span>'
    direction, color = ("단축", "down") if diff < 0 else ("증가", "up")
    return f'<span class="{color}">{abs(diff):.3f}초 {direction}</span>'


def _card(label, old, new):
    ceiling = max(old, new) or 1
    bars = "".join(f'<div class="bar"><span>{version}</span><div aria-hidden="true">'
                   f'<i style="width:{value / ceiling:.3%}"></i></div><strong>{value:.3f}초</strong></div>'
                   for version, value in zip(PINS, (old, new), strict=True))
    return f'<article><div class="line"><h3>{label}</h3>{_change(old, new)}</div>{bars}</article>'


def _wave(wave, title, old, new):
    cards = "".join(_card(label, old[key]["p95"], new[key]["p95"])
                    for key, label in ((TOTAL, "접수부터 결과까지"), ("receipt", "접수 응답")))
    rows = []
    for key, label in {"receipt": "접수 응답", **STAGES, TOTAL: "접수부터 결과까지"}.items():
        values = "".join(f'<td>{m[key]["p95"]:.3f}<small>{m[key]["max"]:.3f}</small></td>' for m in (old, new))
        rows.append(f'<tr><th scope="row">{label}</th>{values}<td>{_change(old[key]["p95"], new[key]["p95"])}</td></tr>')
    return (f'<section id="{wave}"><h2>{title}</h2><div class="cards">{cards}</div>'
            f'<table aria-label="{title} 단계별 측정 시간"><thead><tr><th scope="col">구간 <small>단위 · 초</small></th>'
            '<th scope="col">R9.5<small>P95 / 최대</small></th><th scope="col">R9.6<small>P95 / 최대</small></th>'
            f'<th scope="col">P95 변화</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>')


def render(before, after):
    a, b = read(before, "R9.5"), read(after, "R9.6")
    return PAGE.substitute(content="".join(_wave(k, label, a[k], b[k]) for k, label in WAVES.items()),
                           retry_a=a["retries"], retry_b=b["retries"],
                           pins="".join(f'<p>{label}<code>{digest}</code></p>' for label, digest in PINS.items()))


PAGE = Template("""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>Python 60명 수업 · 채점 시간 비교 · Autograde</title>
<style>
:root{color-scheme:light dark;--bg:#f4f7fb;--paper:#fff;--ink:#15263e;--sub:#53647b;--line:#d6dfeb;--blue:#1652c3;--green:#06705e;--amber:#984211;--old:#798ba8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header,main{margin:auto;width:min(94%,960px)}header,.line{display:flex;justify-content:space-between;gap:6px 16px;align-items:center;flex-wrap:wrap}
header{padding:16px 0;border-bottom:1px solid var(--line);color:var(--sub);font-size:14px}header b{color:var(--blue);font-size:20px}
main{padding:26px 0 36px}h1,h2,h3,p{margin:0}h1{letter-spacing:-.04em;font-size:clamp(1.6rem,4vw,2.45rem);line-height:1.24;text-wrap:balance}
h2{font-size:1.35rem;margin:26px 0 10px}h3{font-size:1.05rem}p{color:var(--sub);margin-top:9px}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:14px}
article,table,aside{background:var(--paper);border:1px solid var(--line);border-radius:14px}
article,aside{padding:clamp(14px,2.4vw,22px)}.line{margin-bottom:14px}.bar{display:grid;grid-template-columns:auto 1fr 5.7em;gap:10px;align-items:center;margin-top:6px}
.bar div{background:var(--bg);border-radius:3px}.bar i{display:block;background:var(--old);border-radius:3px;height:13px}.bar:last-child i{background:var(--blue)}
.bar strong{text-align:right}.bar:last-child strong{color:var(--blue)}.down,.up,.steady{font-size:.94rem;font-weight:700}
.down{color:var(--green)}.up{color:var(--amber)}.steady,small{color:var(--sub)}
table{border-spacing:0;width:100%;table-layout:fixed;text-align:right;margin-top:12px}
th,td{padding:10px 18px}th:first-child{text-align:left;width:32%}tbody th,td{border-top:1px solid var(--line)}
small{display:block;font-size:.88em;font-weight:450}aside{margin-top:24px}summary{cursor:pointer;padding:12px 0;font-weight:650}
code{display:block;overflow-wrap:anywhere;word-break:break-all}details{margin-top:12px}
@media(max-width:740px){.cards{grid-template-columns:1fr;gap:9px}th,td{padding:8px}th:first-child{width:26%}}
@media(max-width:520px){table,.up,.down,.steady{font-size:.86rem}th:first-child{width:24%}th,td{padding:8px 4px}th:last-child{width:27%}small{font-size:.91em}}
@media(prefers-color-scheme:dark){:root{--bg:#101925;--paper:#182536;--ink:#f1f5ff;--sub:#becce0;--line:#435569;--blue:#91bcff;--green:#73e7d2;--amber:#ffc584;--old:#9cacc4}}
@media print{article,table,aside{break-inside:avoid}.bar div{print-color-adjust:exact}}
</style></head><body>
<header><b>Autograde</b>Python 입문 수업 · 내부 평가용</header>
<main><h1>60명이 동시에 제출하면 얼마나 기다릴까요?</h1>
<p>같은 Mac에서 합성 학생 60명이 두 번씩 제출했습니다. 접수 응답은 학생의 전송 시작부터 접수증을 받을 때까지, 결과는 서버의 접수부터 점수 공개까지 잰 시간입니다.</p>
<p><b>P95</b>는 60명 중 57명 이상이 해당 시간 안에 완료했다는 뜻입니다. 막대 길이는 각 카드 안에서만 비교합니다. 표의 윗줄은 P95, 아랫줄은 가장 오래 걸린 시간입니다.</p>
$content
<aside><h3>측정 조건과 해석</h3>
<p>각 버전에서 같은 자전거 대여료 과제와 두 가지 풀이를 사용해 한 차례씩 시험했습니다. Nginx와 HTTPS를 거쳐 로컬 Docker에서 작업자 4개가 채점했습니다. 실행 시간에는 작업공간 준비가 포함됩니다.</p>
<p>매회 30명은 점수가 올랐고 30명은 내려갔습니다. 이전 최고점 60건과 포털 결과 120건, 두 정산 기준의 파일, 중복 요청 24건을 확인했습니다. 자동 재시도는 R9.5에서 ${retry_a}회, R9.6에서 ${retry_b}회였습니다.</p>
<p>접수 응답과 채점 대기는 겹칠 수 있습니다. 단계별 P95는 서로 더할 수 없습니다. 각 버전은 한 번씩 측정했으며, 실제 교내망의 응답 시간이나 서비스 수준을 보장하지 않습니다.</p>
<details><summary>시험한 설치본의 SHA-256</summary>$pins</details>
</aside></main></body></html>
""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(args.output.suffix == ".html")
        page = render(args.before, args.after)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(page)
    except (OSError, ValueError):
        parser.error(ERROR + " 새 HTML 출력 경로를 사용하세요.")
