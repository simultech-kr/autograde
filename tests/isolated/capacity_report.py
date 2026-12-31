"""Build an offline queue report from the .57 Mac or .58 Ubuntu ARM64 classroom runs."""

import json
import math
import sys
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _require, _unique
from scripts.portal_update import session_release as release
from scripts.qa_files import _cli_path, _read

LABELS = {"standard": "표준판", "google": "Google 연동판"}
STAGES = {"first": "첫 제출", "final": "재제출"}
KEYS = (
    "receipt_to_running_seconds",
    "running_to_graded_seconds",
    "graded_to_publication_seconds",
    "receipt_to_publication_seconds",
)


def require(condition):
    _require(condition, "같은 평가판에서 완료한 모의 수업 기록을 확인하세요.")


def count(value):
    require(type(value) is int and value >= 0)
    return value


def seconds(value):
    require(type(value) in (int, float) and 0 <= value < 86400 and math.isfinite(value))
    return value


def pair(value):
    require(set(value) == {"p95", "max"})
    require(seconds(value["p95"]) <= seconds(value["max"]))


def exact(data, required, extra=()):
    require(set(data) == set(required) | set(extra))
    for key, expected in required.items():
        require(type(data[key]) is type(expected) and data[key] == expected)


def validate(data):
    edition = data["edition"]
    require(edition in LABELS)
    install = json.loads(
        _read(ROOT / "docs/testing/assets/portal57/mac-install" / (edition + ".json"), 64 << 10),
        object_pairs_hook=_unique,
    )
    validate_installation(data, release, "macos-arm64", install)


def validate_installation(data, spec, target, install):
    """Require a caller-selected release and platform, never trust identifiers reported by the client."""
    edition, n = data["edition"], count(data["students"])
    require(edition in LABELS and 20 <= n <= 60)
    filename = f"Autograde-Server-{spec.VERSION}-{edition}-{target}.zip"
    exact(
        data,
        {
            "release": spec.VERSION,
            "target": target,
            "workers": 4,
            "synthetic": True,
            "https": True,
            "loopback": True,
            "docker": True,
            "physical_seats": False,
            "external_google_account_tested": False,
            "clean_stop": True,
            "production_approved": False,
            "server_sha256": spec.DELIVERIES[filename],
            "compact_sha256": install["kit_sha256"],
            "page_sha256": install["page_sha256"],
            "client_wheel_sha256": spec.WHEEL,
            "setup_sha256": spec.SETUP_PIN,
        },
        ("edition", "students", "elapsed_seconds", "metrics", "restore", "guidance", "portal_reads", "waves"),
    )
    require(seconds(data["elapsed_seconds"]) > 0)
    m = data["metrics"]
    exact(
        m,
        {
            "students": n,
            "workers": 4,
            "submissions": 2 * n,
            "replays": 2 * len(range(0, n, 5)),
            "improved": (n + 1) // 2,
            "regressed": n // 2,
            "verified_exports": 2,
            "portal_results": 2 * n,
            "previous_verified": n,
            "verified_logouts": n,
            "practice_downloads": n,
            "web_submissions": 2 * n,
            "ide_claims": 0,
            "cross_student_denials": 1,
        },
        (
            "setup_seconds",
            "practice_seconds",
            "retries",
            "retry_stages",
            *(f"{key}_{phase}_seconds" for key in STAGES for phase in ("receipt", "result", "visible")),
        ),
    )
    exact(
        data["restore"],
        {"verified_latest": n, "stale_denied": 1, "other_student_denied": 1},
        ("restore_seconds",),
    )
    exact(
        data["guidance"],
        {
            "acknowledged": n,
            "messages": n,
            "retained": n,
            "other_student_denied": 1,
            "replay_verified": 1,
            "stale_denied": 1,
        },
    )
    retries = m["retry_stages"]
    require(set(retries) == {"login", "practice", "first", "final", "export", "logout"})
    require(all(set(row) == {"web_429", "web_busy"} for row in [m["retries"], *retries.values()]))
    for key in ("web_429", "web_busy"):
        require(count(m["retries"][key]) == sum(count(row[key]) for row in retries.values()))
    reads = data["portal_reads"]
    require(set(reads) == {"states", "requests", "read_seconds"})
    require(set(reads["states"]) <= {"accepted", "queued", "running", "graded", "published"})
    require(count(reads["requests"]) == sum(count(x) for x in reads["states"].values()))
    require(reads["states"]["published"] >= 2 * n)
    for elapsed in (
        m["setup_seconds"],
        m["practice_seconds"],
        data["restore"]["restore_seconds"],
        reads["read_seconds"],
    ):
        pair(elapsed)
    require(set(data["waves"]) == set(STAGES))
    for key, wave in data["waves"].items():
        require(set(wave) == {"submissions", "timeline", "queue_peak", "running_peak", *KEYS})
        for interval in KEYS:
            pair(wave[interval])
        for phase in ("receipt", "result", "visible"):
            pair(m[f"{key}_{phase}_seconds"])
        require(wave[KEYS[-1]] == m[key + "_result_seconds"] and count(wave["submissions"]) == n)
        for metric in ("p95", "max"):
            total = wave[KEYS[-1]][metric]
            require(all(wave[component][metric] <= total for component in KEYS[:-1]))
            require(m[key + "_receipt_seconds"][metric] <= m[key + "_visible_seconds"][metric])
        previous_time = published = observed = 0
        require(2 <= len(wave["timeline"]) <= 2000)
        for at, queued, running, graded, done in wave["timeline"]:
            require(previous_time <= seconds(at) <= 370)
            total = count(queued) + count(running) + count(graded) + count(done)
            require(observed <= total <= n and published <= done and running <= 4)
            previous_time, published, observed = at, done, total
        require(published == n and previous_time > 0)
        for field, i in (("queue_peak", 1), ("running_peak", 2)):
            require(count(wave[field]) == max(row[i] for row in wave["timeline"]))


def chart(wave, n, limit):
    lines = []
    for idx, style in ((1, "waiting"), (2, "grading")):
        points = []
        for r in wave["timeline"]:
            x = 30 + 350 * r[0] / limit
            y = 147 - 130 * r[idx] / n
            if points:
                points.append(f"H{x:.2f} V{y:.2f}")
            else:
                points.append(f"M{x:.2f} {y:.2f}")
        lines.append(f'<path class="{style}" d="{" ".join(points)}"/>')
    return f"""<svg viewBox="0 0 400 183" role="img" aria-label="관측 최대 대기 {wave["queue_peak"]}건, 채점 중 {wave["running_peak"]}건, 마지막 대기 0건">
    <path class="axis" d="M30 17 H380 M30 82 H380 M30 147 H380 M30 17 V147"/>
    <g text-anchor="end"><text x="23" y="22">{n}</text><text x="23" y="87">{n / 2:g}</text><text x="23" y="152">0</text>
    <text x="380" y="170">{limit}초</text></g>
    <text x="30" y="170">0초</text><text x="205" y="170" text-anchor="middle">{limit / 2:g}초</text>
    {"".join(lines)}</svg>"""


def panel(data):
    edition, n = data["edition"], data["students"]
    m, waves = data["metrics"], data["waves"]
    label = f"{LABELS[edition]} · {n}명"
    limit = math.ceil(max(w["timeline"][-1][0] for w in waves.values()))
    cards, rows = [], []
    for name, wave_label in STAGES.items():
        w = waves[name]
        visible = m[name + "_visible_seconds"]
        cards.append(f"""<article><h3>{wave_label}</h3>
        <strong>{visible["p95"]:.2f}초</strong> <span>점수 확인 p95</span>
        <p>최장 {visible["max"]:.2f}초 · 대기 최대 {w["queue_peak"]}건 · 채점 중 최대 {w["running_peak"]}건</p>
        {chart(w, n, limit)}</article>""")
    for title, metric in [
        ("접수 응답", "receipt"),
        ("채점 시작 전 대기", KEYS[0]),
        ("채점 작업", KEYS[1]),
        ("채점 후 공개", KEYS[2]),
        ("접수부터 공개", KEYS[3]),
        ("요청부터 점수 확인", "visible"),
    ]:
        values = []
        for name in STAGES:
            pair_ = waves[name][metric] if metric in KEYS else m[name + "_" + metric + "_seconds"]
            values.append(f"<td>{pair_['p95']:.3f}<small>{pair_['max']:.3f}</small></td>")
        rows.append(f'<tr><th scope="row">{title}</th>{"".join(values)}</tr>')
    return f"""<section id="{edition}-{n}" tabindex="-1"><h2>{label}</h2>
    <p>접수 {m["submissions"]}건 · 점수 상승 {m["improved"]}명 · 하락 {m["regressed"]}명 · 이전 최고점 확인 {n}명</p>
    <div class="grid">{"".join(cards)}</div>
    <p class="legend"><b class="waiting">실선 · 대기</b> <b class="grading">점선 · 채점 중</b> · 건수, 약 0.25초 간격</p>
    <h3>구간별 소요 시간</h3>
    <p>단위는 초입니다. 각 칸에서 첫 줄은 p95, 둘째 줄은 최장 시간입니다.</p>
    <table><thead><tr><th scope="col">구간</th><th scope="col">첫 제출</th><th scope="col">재제출</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table>
    <p>동일 요청 재전송 {m["replays"]}건의 기존 접수 확인 · 요청 제한 재시도 {m["retries"]["web_429"]}건 · 혼잡 재시도 {m["retries"]["web_busy"]}건</p>
    <p>학습 자료 다운로드, 최신 답안 복원, 피드백 보존과 로그아웃을 각각 {n}명에게 확인했습니다. 최신·최고점 기준의 CSV와 ZIP을 대조했습니다.</p>
    </section>"""


def validate_ubuntu58(data):
    from scripts.portal_update import board_release
    edition = data["edition"]
    require(edition in LABELS and data["students"] in (20, 40))
    listing = _read(ROOT / "docs/testing/assets/compact58/SHA256SUMS", 4096)
    require(sha256(listing).hexdigest() == board_release.SUMS_PIN)
    name = f"Autograde-Compact-{edition}-ubuntu-arm64.zip"
    pins = [line.split()[0] for line in listing.decode("ascii").splitlines() if line.endswith("  " + name)]
    require(len(pins) == 1)
    validate_installation(data, board_release, "ubuntu-arm64", dict(kit_sha256=pins[0], page_sha256=None))


def render(records, *, ubuntu58=False):
    selected = set()
    check = validate_ubuntu58 if ubuntu58 else validate
    version = "R10.49.58" if ubuntu58 else "R10.49.57"
    platform = "Ubuntu 24.04 ARM64 가상 장비" if ubuntu58 else "Apple Silicon Mac 한 대"
    note = ("<p>이전 .57 시험은 Mac에서 실행했습니다. 서버와 채점 환경이 달라 "
            "측정값의 차이를 버전 변경의 영향으로 해석할 수 없습니다.</p>\n" if ubuntu58 else "")
    for item in records:
        check(item)
        key = (item["students"], item["edition"])
        require(key not in selected)
        selected.add(key)
    require(selected)
    if ubuntu58:
        require(selected == {(n, edition) for n in (20, 40) for edition in LABELS})
    records = sorted(records, key=lambda x: (x["students"], x["edition"] != "standard"))
    nav = "".join(
        f'<a href="#{d["edition"]}-{d["students"]}">{LABELS[d["edition"]]} {d["students"]}명</a>'
        for d in records
    )
    return (
        """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<title>모의 수업의 동시 제출 · Autograde """ + version + """</title>
<style>
:root{color-scheme:light dark;--paper:#fff;--base:#f5f7fb;--ink:#16243e;--soft:#4a5c77;--line:#ccd8e9;
--blue:#174fae;--green:#056948;--focus:#b85400}
@media(prefers-color-scheme:dark){:root{--paper:#19243a;--base:#101827;--ink:#f4f7ff;--soft:#bccce1;
--line:#445876;--blue:#9dc6ff;--green:#6be8bf;--focus:#ffbf71}}
*{box-sizing:border-box} html{scrollbar-gutter:stable}
body{margin:0;background:var(--base);color:var(--ink);font:1rem/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;word-break:keep-all}
header{background:var(--paper);border-bottom:1px solid var(--line)}
.wrap{width:min(60rem,100% - 2rem);margin:auto}
header .wrap{padding-top:1rem}
header b{font-size:1rem;color:var(--blue)}
h1{font-size:clamp(1.55rem,3vw,2rem);margin:.3rem 0}
h2{margin:1.2rem 0 0;font-size:1.35rem}
h3{margin:.25rem 0;font-size:1.1rem}
p{color:var(--soft);margin:.4rem 0 .8rem}
nav{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;align-items:stretch}
nav a{display:grid;place-items:center;padding:.5rem .3rem;min-height:3rem;color:var(--soft);font-weight:650;text-decoration:none;
text-align:center;border-bottom:3px solid transparent}
nav a[aria-current]{border-color:var(--blue);color:var(--blue)}
nav a:hover{text-decoration:underline}a:focus-visible{outline:3px solid var(--focus);outline-offset:-3px}
section:focus{outline:0}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
article{background:var(--paper);border:1px solid var(--line);border-radius:.5rem;padding:1rem 1.15rem}
article strong{font-size:1.7rem;letter-spacing:-.03em;color:var(--blue);margin-right:.2rem}
article span,article p{font-size:.9rem;color:var(--soft)}
svg{display:block;width:100%;height:auto}path{stroke-width:2.6;fill:none;stroke:currentColor}
.axis{color:var(--line);stroke-width:1}svg text{font:15px system-ui,sans-serif;fill:var(--soft)}
.waiting{color:var(--blue)}.grading{color:var(--green);stroke-dasharray:6 3}
.legend{margin:.6rem 0 1.6rem;font-size:.92rem;text-align:center}.legend b{margin-right:.6rem}
table{border-collapse:collapse;width:100%;table-layout:fixed;margin-bottom:1rem;background:var(--paper)}
th,td{padding:.6rem .8rem;text-align:right;border-block:1px solid var(--line)}
th:first-child{width:45%;text-align:left}
td small{color:var(--soft);display:block}
footer{border-top:1px solid var(--line);font-size:.95rem;padding-block:1rem 2rem}
@media(max-width:46rem){.grid{grid-template-columns:1fr}.legend{text-align:left}
nav{grid-auto-flow:row;grid-template-columns:repeat(2,minmax(0,1fr))}nav a{font-size:.92rem}
article{padding:.7rem}th,td{padding:.55rem .45rem}table{font-size:.93rem}}
@media print{section[hidden]{display:block}section+section{break-before:page}nav{display:none}body{font-size:10pt}article,table{break-inside:avoid}}
</style></head>
<body>
<header><div class="wrap">
<b>Autograde · """ + version + """</b>
<h1>모의 수업의 동시 제출</h1>
<p>""" + platform + """ · Python 채점기 4개 · 로컬 HTTPS · 합성 계정</p>
<nav aria-label="시험한 설치판과 학생 수">"""
        + nav
        + """</nav>
</div></header><main class="wrap">"""
        + "".join(panel(item) for item in records)
        + """</main>
<footer class="wrap"><h3>결과를 해석할 때</h3>
<p>p95는 빠른 순으로 정렬했을 때 95%가 완료된 시간입니다. 접수 응답과 점수 확인은 모두 학생이 요청을 보낸 시점부터 잽니다. 구간별 수치를 더하지 마세요.</p>
<p>대기 건수는 접수 또는 대기 상태인 제출을 합산했습니다. 측정 간격보다 짧은 변화는 그래프에서 빠질 수 있습니다. 시간 표의 대기는 각 제출의 서버 기록으로 계산합니다.</p>
<p>학생의 웹 요청을 모의한 내부 시험입니다. 실제 교내망, 학생 기기에서 화면이 그려지는 시간, Google 계정 인증은 포함하지 않았습니다. 실제 정원과 속도는 현장에서 확인하세요.</p>
""" + note + """</footer>
<script>
const tabs = [...document.querySelectorAll('nav a')];
function activate(move) {
  const current = tabs.find(el => el.hash === location.hash) || tabs[0];
  for (const tab of tabs) {
    const visible = current === tab;
    document.getElementById(tab.hash.slice(1)).hidden = !visible;
    if (visible) tab.setAttribute('aria-current','page');
    else tab.removeAttribute('aria-current');
  }
  if (move) document.getElementById(current.hash.slice(1)).focus({preventScroll:true});
  window.scrollTo(0,0);
}
for (const tab of tabs) tab.addEventListener('click', event => {
  if(event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  event.preventDefault();
  if (location.hash !== tab.hash) history.pushState(null, '', tab.hash);
  activate(true);
});
activate(false);
addEventListener('hashchange', () => activate(true));
addEventListener('popstate', () => activate(true));
</script>
</body></html>
"""
    ).encode()


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--ubuntu58", action="store_true", help="Require both Ubuntu ARM64 editions at 20 and 40 seats")
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("records", type=_cli_path, nargs="+")
    args = parser.parse_args()
    try:
        records = [json.loads(_read(path, 1 << 20), object_pairs_hook=_unique) for path in args.records]
        page = render(records, ubuntu58=args.ubuntu58)
        if not args.check:
            with args.output.open("xb") as target:
                target.write(page)
        require(_read(args.output, 1 << 20) == page)
    except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError):
        parser.error("모의 수업 결과와 출력 경로를 확인하세요.")
    print(
        json.dumps(
            {"sha256": sha256(page).hexdigest(), "trials": len(args.records), "production_approved": False}
        )
    )


if __name__ == "__main__":
    main()
