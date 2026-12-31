"""Offline classroom briefing shared by the Ubuntu field kit and faculty examples."""
from __future__ import annotations

from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from . import classroom_maintenance as kits, python_capacity_review as capacity
from .classroom_web_policy import PRACTICE
from .classroom_publication_policy import PUBLICATION
from . import ubuntu_prepare_4927 as ubuntu, ubuntu_rehearsal_report as rehearsal
from .institution_packages import require

HERE = Path(__file__).resolve().parent
CHECKS = sorted(capacity.CORE_CHECKS | rehearsal.REQUIRED | {"web_capacity"})


_QUIZ_TARGETS = (44, 45, 46, 48, 49, 50)
_TRIAL_TARGETS = (39, 40, 41, *_QUIZ_TARGETS)
_PUBLICATION_TARGETS = (38, *_TRIAL_TARGETS)
_PRACTICE_TARGETS = (31, *_PUBLICATION_TARGETS)


def servers(target):
    if target == 50:
        from .portal_update.ux_release import ARCHIVES
        return ARCHIVES
    if target == 49:
        from .portal_update.lab_release import ARCHIVES
        return ARCHIVES
    if target == 48:
        from .portal_update.next_release import ARCHIVES
        return ARCHIVES
    if target == 46:
        from .build_fast_classroom import ARCHIVES
        return ARCHIVES
    if target == 45:
        from .classroom_recovery_policy import RECOVERY
        return RECOVERY
    if target == 44:
        from .classroom_quiz_policy import QUIZ
        return QUIZ
    if target == 41:
        from scripts.classroom_draft_policy import DRAFT
        return DRAFT
    if target == 40:
        from scripts.classroom_transfer_policy import TRANSFER
        return TRANSFER
    if target == 39:
        from .classroom_performance_policy import PERFORMANCE
        return PERFORMANCE
    releases = {29: kits.PORTAL, 30: kits.FEEDBACK, 31: PRACTICE, 38: PUBLICATION}
    require(target in releases, "모의 수업 화면 버전을 확인하세요.")
    return releases[target]


def _runner(target):
    if target == 50:
        from .publication_field_runner import UX_RUNNER
        return UX_RUNNER
    if target == 49:
        from .publication_field_runner import LAB_RUNNER
        return LAB_RUNNER
    if target in _PUBLICATION_TARGETS:
        from .publication_field_runner import RUNNER
        return RUNNER
    return ubuntu.RUNNER


def _practice_template(source, raw, arch):
    """Keep the issued .29 and .30 templates byte-for-byte reproducible."""
    if arch == "aarch64":
        raw = raw.replace("ubuntu-amd64.zip", "ubuntu-arm64.zip")
        raw = raw.replace("Ubuntu 24.04 x86-64", "Ubuntu 24.04 ARM64")
    if source != "js":
        return raw
    guard = "local ? ubuntu && row.arch === 'x86_64' : mac || ubuntu"
    require(raw.count(guard) == 1, "Ubuntu CPU 확인 위치가 변경되었습니다.")
    raw = raw.replace(guard, "ubuntu && row.arch === config.ubuntu_arch")
    raw = raw.replace("Ubuntu · ARM64 VM", "Ubuntu · ARM64")
    init = "if (examples.length) {\n  for (const item of examples) validate(item,false);"
    require(raw.count(init) == 1, "모의 수업 결과를 여는 위치가 변경되었습니다.")
    raw = raw.replace(init, "if (examples.length) {\n  if (checkRecords(examples)) {")
    end = "  selectExample();\n} else {"
    require(raw.count(end) == 1, "모의 수업 결과를 표시하는 위치가 변경되었습니다.")
    raw = raw.replace(end, "  selectExample();\n  }\n} else {")
    hooks = {
        "  need([4,8].includes(m.workers));": "  if (local) checkSelection(m);",
        "  current = data;": "  describeRecord(data);",
        "  current = null;": "  describeRecord(null);",
        "  const edition=$('edition').value;": "  describeBundle(edition);",
    }
    for anchor, extra in hooks.items():
        require(raw.count(anchor) == 1, "모의 수업 조건을 확인하는 위치가 변경되었습니다.")
        raw = raw.replace(anchor, anchor + "\n" + extra)
    helpers = (HERE / "field_briefing_4931.js").read_text(encoding="utf-8")
    return helpers + "\n" + raw


def identity(data, *, target=29):
    route, metrics, _ = capacity._validate(data)
    require(route == "web_capacity" and metrics["students"] == 20 and metrics["workers"] in (4, 8)
            and all(k in metrics for k in ("retry_stages", "restore", "guidance"))
            and sorted(data["runs"][0]["checks"]) == CHECKS,
            "20명의 모의 수업과 피드백, 복원 기록을 확인하세요.")
    machine = data["arch"]
    if data["os"] == "Darwin":
        require(machine == "arm64", "Mac 시험 장비의 종류가 올바르지 않습니다.")
    else:
        require(machine in {"x86_64", "aarch64"} and re.fullmatch(r"Ubuntu 24\.04(?:\.\d+)? LTS", data["os"]),
                "Ubuntu 시험 장비의 종류가 올바르지 않습니다.")
    arch = "amd64" if machine == "x86_64" else "arm64"
    require(data["runner_sha256"] == _runner(target) and data["image_platform"] == "linux/" + arch
            and data["image_sha256"] == ubuntu.grader.IMAGES[arch], "시험 도구와 채점 이미지를 확인하세요.")
    editions = [name for name, pin in servers(target).items() if data["kit_sha256"] == pin]
    require(len(editions) == 1, f"R10.49.{target} 서버 시험이 필요합니다.")
    stamp = datetime.fromisoformat(data["started_utc"])
    require(2026 <= stamp.year and stamp <= datetime.now(timezone.utc), "기록의 시험 시작 시각을 확인하세요.")
    if target in _PUBLICATION_TARGETS:
        require(data["os"] != "Darwin", "Ubuntu 24.04에서 측정한 기록만 사용할 수 있습니다.")
        require(all(metrics[wave + "_receipt_seconds"][key] <= metrics[wave + "_visible_seconds"][key]
                    for wave in capacity.WAVES for key in ("p95", "max")),
                "점수 조회보다 접수가 늦게 기록됐습니다. 시험 기록을 확인하세요.")
    return editions[0], machine, metrics["workers"]


def _publication_template(source, raw):
    """A separate .38 view keeps the on-site check distinct from the simulated class."""
    if source == "html":
        before = '<p id="verdict" role="status"></p>'
        after = before + '\n<div id="advice" role="status"><h2>수업 전 다음 단계</h2><p id="next"></p></div>'
        require(raw.count(before) == 1, "교수자용 수업 점검 결과 영역을 확인하세요.")
        return raw.replace(before, after).replace("19번째 학생", "20명 중 19명이 조회할 때까지")
    if source == "css":
        return raw + """
#advice{border-inline-start:4px solid var(--accent);padding:.4rem 1rem;margin:1rem 0}
#advice h2{font-size:1rem;color:var(--accent)}
#advice p{margin:.2rem 0}
#advice[data-stage=delay]{border-color:var(--warn)}
#advice[data-stage=delay] h2{color:var(--warn)}
@media print{#advice{margin:.3rem 0;padding:.2rem .6rem;break-inside:avoid}#advice h2{font-size:10pt}}
"""
    # The same validation applies to files chosen in START and records embedded in RESULT.
    substitutions = {
        "if (local) checkSelection(m);": "checkSelection(m, local);",
        "function checkSelection(run) {": "function checkSelection(run, local) {",
        "need(String(run.workers)": "need(!local || String(run.workers)",
        "  describeRecord(data);": "  describeRecord(data);\n  $('instructions').open=false;",
        "function observations() {": "function observations() {\n  advise();",
        "function verdict() {": "function verdict() {\n  advise();",
        "    fields(r,['web_429','web_busy']);": """    fields(r,['web_429','web_busy']);
    if (![m.retries,m.retry_stages.first,m.retry_stages.final].includes(r)) need(r.web_busy===0);""",
    }
    for before, after in substitutions.items():
        require(raw.count(before) == 1, "수업 결과 확인 위치를 점검하세요.")
        raw = raw.replace(before, after)
    helper = (HERE / "field_briefing_4938.js").read_text(encoding="utf-8")
    return helper + "\n" + raw.replace("Google 선택판", "Google 연동판")


def _trials(examples, baseline, *, target):
    """Match the preceding release separately. Only current trials populate the result selector."""
    seen, groups = set(), {}
    for record in examples:
        key = identity(record, target=target)
        stamp = datetime.fromisoformat(record["started_utc"])
        require((key, stamp) not in seen, "같은 조건과 시각의 시험 기록이 중복됩니다.")
        seen.add((key, stamp))
        runtime = record["os"], record["python"]
        require(groups.setdefault(key, runtime) == runtime, "반복 측정에서 Ubuntu와 Python 버전을 확인하세요.")
    # Inputs are already authenticated by the package builder. Compare every
    # matching baseline trial, without sending its receipts into the current scorecards.
    references, earlier = {}, set()
    for record in baseline:
        key = identity(record, target=target - 1)
        if key not in groups:
            continue
        require(groups[key] == (record["os"], record["python"]),
                "두 버전의 Ubuntu와 Python이 달라 대기시간을 비교할 수 없습니다.")
        edition, _, workers = key
        match = f"{edition}-{workers}"
        stamp = datetime.fromisoformat(record["started_utc"])
        require((key, stamp) not in earlier, "이전 버전의 기준 기록이 중복됩니다.")
        earlier.add((key, stamp))
        metrics = record["runs"][0]["web_capacity"]
        maxima = [metrics[w + "_visible_seconds"]["max"] for w in capacity.WAVES]
        references.setdefault(match, []).append((stamp, maxima))
    require(not baseline or groups and len(references) == len(groups), "같은 조건의 이전 버전 기록이 필요합니다.")
    return {key: [pair for _, pair in sorted(trials)] for key, trials in references.items()}


def _quiz_comparison(source, raw):
    """Compare one run per worker pool size within a single release."""
    if source == "css":
        return raw + """
.field-return{font-weight:650;display:inline-block;padding:.55rem 0}
.field-return:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
@media print{.field-return{display:none}}
"""
    if source == "html":
        # Keep just one on-site checklist, in START. The measured report cannot
        # attest that seats were switched or show a second, unsaved sign-off.
        start = raw.index('<section id="observations">')
        end = raw.index('</section>', start) + len('</section>')
        raw = (raw[:start] + '<a class="field-return" href="START.html#field">'
               '실습실 준비로 돌아가 두 좌석 점검하기 →</a>' + raw[end:])
        raw = raw.replace('<option value="30">30초', '<option value="30" selected>30초')
        raw = raw.replace('회차별 19번째 점수 조회 시간입니다.', '20명 중 가장 오래 걸린 점수 조회 시간입니다.')
        for wave in ('first', 'final'):
            before = (f'<strong id="{wave}95"></strong><span>20명 중 19명이 조회할 때까지</span>'
                      f'<p>최장 <b id="{wave}Max"></b></p>')
            require(raw.count(before) == 1, "최장 대기시간 표시 위치를 확인하세요.")
            raw = raw.replace(before, f'<strong id="{wave}Max"></strong><span>20명 모두 조회할 때까지</span>'
                              f'<p>19번째 조회 <b id="{wave}95"></b></p>')
        return raw
    start = raw.index('  const pending = checks.find(')
    end = raw.index('\n}', start)
    raw = raw[:start] + (
        "  set('room', '해당 조건에서 목표를 충족했습니다. 실습실 서버로 같은 시험을 반복한 뒤 "
        "두 좌석에서 제출과 계정 전환을 확인하세요.');"
    ) + raw[end:]
    start = raw.index('function observations()')
    end = raw.index('function verdict()', start)
    raw = raw[:start] + raw[end:]
    return (raw.replace("  observations();", "")
            .replace("for (const el of checks) el.addEventListener('change',observations);", "")
            .replace("values(x).map(v=>v.p95)", "values(x).map(v=>v.max)")
            .replace("Ubuntu 모의 수업 기록 · 현장 확인 별도", "개발팀 측정 · 실습실 시험 별도"))


def _trial_template(source, raw, *, target):
    """Keep repeated faculty trials separate from both the operator intake and .38."""
    if target in _QUIZ_TARGETS:
        packet = _quiz_comparison(source, raw)
        if target >= 45 and source == "js":
            start = packet.index("  if (worst > limit) {")
            end = packet.index("  set('room',", start)
            delay = (HERE / "field_briefing_4945.js").read_text(encoding="utf-8")
            packet = packet[:start] + delay + packet[end:]
        return packet
    if source == "css":
        return raw
    if source == "html":
        selector = '<label id="trialChoice" hidden>측정 회차<select id="trial"></select></label>'
        table = """<section id="series" hidden class="data">
<h2>버전별 최장 대기시간</h2>
<p id="range" role="status"></p>
<table><thead><tr><th scope="col">버전 · 회차</th><th scope="col">첫 제출</th><th scope="col">재제출</th>
</tr></thead><tbody id="trialRows"></tbody></table>
<p>각 값은 20명 중 가장 늦게 점수를 조회한 시간입니다. 같은 서버 판과 작업자 수의 기록을 버전별로 시간순으로 표시합니다. 수업 환경과 반복 횟수에 따라 달라질 수 있습니다.</p>
</section>"""
        raw = raw.replace('<label id="goal">', selector + '\n<label id="goal">')
        raw = raw.replace('<section class="data">', table + '\n<section class="data">')
        return raw.replace("설정마다 한 번씩만 측정했습니다.", "작업자 수별 마지막 측정값입니다.")
    selection = raw[raw.index("function selectExample()"):raw.index("function updateCommand()")]
    compare = raw[raw.index("  const comparable = examples.filter"):raw.index("  $('results').hidden=$('print').hidden=false;")]
    helper = (HERE / "field_briefing_4939.js").read_text(encoding="utf-8")
    helper = helper.replace("@@previous@@", str(target - 1)).replace("@@particle@@", "을" if target in (40, 41) else "를")
    changes = {
        selection: helper + "\n",
        compare: "  showTrials(data);\n",
        "['edition','workers','machine']": "['edition','workers','machine','trial']",
        "function verdict() {": "function verdict() {\n  if (current) showRange();",
        "Ubuntu 모의 수업 기록 · 현장 확인 별도": "개발팀 측정 · 실습실 시험 별도",
    }
    for before, after in changes.items():
        require(raw.count(before) == 1, "모의 수업 회차 비교 화면의 구성을 확인하세요.")
        raw = raw.replace(before, after)
    return raw


def render(examples=(), *, target=29, ubuntu_arm_bundles=None, baseline=()):
    """Use trusted, separately measured examples only. Never use them as local room results."""
    examples = list(examples)
    baseline = list(baseline)
    require(not baseline or target in _TRIAL_TARGETS, "이전 버전 대조는 R10.49.39부터 가능합니다.")
    config = dict(servers=servers(target), checks=CHECKS, images=ubuntu.grader.IMAGES, tool=_runner(target),
                  transfers=ubuntu.BUNDLES, steps=list(capacity.STAGES))
    # A lone result from .40 onward is a guest's own record, just like RESULT.html in prepare.pyz.
    series = target in _TRIAL_TARGETS and bool(examples) and (target == 39 or len(examples) > 1 or bool(baseline))
    if series and target in _QUIZ_TARGETS:
        require(not baseline, "이번 비교는 같은 버전의 작업자 수만 대조합니다.")
        keys = [identity(record, target=target) for record in examples]
        require(len(set(keys)) == len(keys) and len({(r['os'], r['python']) for r in examples}) == 1,
                "같은 환경에서 측정한 판별·작업자 수별 기록을 하나씩 지정하세요.")
        examples.sort(key=lambda row: (row['kit_sha256'] != config['servers']['standard'],
                                      row['runs'][0]['web_capacity']['workers']))
    elif series:
        config["baseline"] = _trials(examples, baseline, target=target)
        examples.sort(key=lambda row: datetime.fromisoformat(row["started_utc"]))
    else:
        require(not baseline, "현재 버전의 측정 기록이 필요합니다.")
        require(len({identity(data, target=target) for data in examples}) == len(examples),
                "판과 장비 및 작업자 수가 중복됩니다.")
    if ubuntu_arm_bundles is not None:
        if target in _PUBLICATION_TARGETS:
            from .ubuntu_arm_field import BUNDLES
            require(ubuntu_arm_bundles == BUNDLES, "Ubuntu ARM64용으로 확인한 의존성 파일이 필요합니다.")
        require(target in _PRACTICE_TARGETS and type(ubuntu_arm_bundles) is dict
                and ubuntu_arm_bundles.keys() == PRACTICE.keys()
                and all(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin)
                        for pin in ubuntu_arm_bundles.values())
                and len(set(ubuntu_arm_bundles.values())) == 2
                and set(ubuntu_arm_bundles.values()).isdisjoint(ubuntu.BUNDLES.values()),
                "Ubuntu ARM64 의존성 두 판의 SHA-256을 확인하세요.")
        config["transfers"] = {edition: ubuntu_arm_bundles[edition] for edition in PRACTICE}
    if target in _PRACTICE_TARGETS:
        config["ubuntu_arch"] = "aarch64" if ubuntu_arm_bundles is not None else "x86_64"
        config["ubuntu_bundle"] = "ubuntu-arm64.zip" if ubuntu_arm_bundles is not None else "ubuntu-amd64.zip"
        require(all(item["arch"] == config["ubuntu_arch"] for item in examples),
                "측정 기록과 Ubuntu 점검 도구의 CPU가 다릅니다.")

    def template(source):
        raw = (HERE / ("field_briefing." + source)).read_text(encoding="utf-8")
        if target in _PRACTICE_TARGETS:
            raw = _practice_template(source, raw, config["ubuntu_arch"])
        if target in _PUBLICATION_TARGETS:
            raw = _publication_template(source, raw)
            if source == "html":
                raw = raw.replace("Google 선택판", "Google 연동판")
        if series:
            raw = _trial_template(source, raw, target=target)
        if target in (49, 50) and source == "js":
            old = "점수는 첫 1분간 3초, 이후 15초 간격으로 조회하므로 서버 공개 직후보다 늦을 수 있습니다."
            require(raw.count(old) == 1, "점수 조회 간격 안내를 확인하세요.")
            raw = raw.replace(old, "첫 1분 동안은 채점 중이면 1초마다, 그 외에는 3초마다 점수를 조회합니다. "
                              "1분이 지나면 15초마다 조회합니다. 서버에서 점수를 공개한 시각과 학생이 확인한 시각은 다를 수 있습니다.")
        return raw.replace("@@target@@", str(target))

    page = template("html")
    for tag, source in (("style", "css"), ("script", "js")):
        text = template(source)
        pin = b64encode(sha256(text.encode()).digest()).decode()
        page = page.replace("@@" + tag + "@@", text).replace("@@" + tag + "Hash@@", pin)
    for key, data in (("config", config), ("examples", examples)):
        payload = json.dumps(data, separators=(",", ":"), ensure_ascii=True)
        page = page.replace("@@" + key + "@@", payload.replace("<", r"\u003c").replace(">", r"\u003e"))
    require("@@" not in page, "결과 화면에 필요한 데이터가 없습니다.")
    return page.encode()


def packaged_main(source):
    """Only the new launcher ships this viewer. Immutable older kits keep their original entry point."""
    changes = {
        '    args = parser.parse_args()': '''    parser.add_argument("--workers", type=int, choices=(4, 8),
                        help="모의 수업의 동시 채점 작업자 수 · 기본 4")
    args = parser.parse_args()
    if args.workers is not None and args.rehearse is None:
        parser.error("--workers는 --rehearse와 함께 사용하세요.")''',
        'print("로컬 Docker 채점기 확인 완료 · 작업자 4개로 모의 수업을 시작합니다.", flush=True)':
            'print(f"로컬 Docker 채점기 확인 완료 · 작업자 {args.workers or 4}개로 모의 수업을 시작합니다.", flush=True)',
        "임시 캐시로 20명 모의 수업까지 실행 · 작업자 4개": "임시 캐시로 20명 모의 수업까지 실행 · 작업자 기본 4개",
        "classroom.rehearse(argparse.Namespace(edition=edition, workers=4, run=True":
            "data = classroom.rehearse(argparse.Namespace(edition=edition, workers=args.workers or 4, run=True",
        "root, supervise=guard.run)": """root, supervise=guard.run)
            from field_result import finish
            try:
                finish(output, data)
            except ValueError as error:
                raise classroom.Stop(str(error)) from error""",
    }
    text = source.decode()
    for anchor, replacement in changes.items():
        require(text.count(anchor) == 1, "모의 수업 준비 도구의 진입점이 변경됐습니다.")
        text = text.replace(anchor, replacement)
    compile(text, "prepare.pyz", "exec")
    return text.encode()


# Byte-exact, anonymous QA3 records. Never replace them with classroom data.
REHEARSALS = {
    "standard-macos-4.json": "e5271553a81adda58160235b6b51b2cfe9d7bfa00feb876feb0a49e738e7d75b",
    "standard-macos-8.json": "cef7a1f83200f2897211f73df5a19dd90bcf7b7455be0fac85e849f0e307f3c1",
    "google-macos-4.json": "9d25cf98e87bcba7d8a0c88582e703a3a919121c48450b46f87008b0d72bbabd",
    "google-macos-8.json": "1344e52e58829aee120c2be1c8c82fafccc98046dab3e75e5bfdd86abfb51dd1",
    "standard-ubuntu-4.json": "14ed8f0a9fa657aa6357e35f3ce0abdf6c5757259832038d735dcac153784cbb",
    "google-ubuntu-4.json": "2f838d13cc817eac8264412d08165f1d76f1706be9b734ff1c3507e86277e0bf"
}

FEEDBACK_REHEARSALS = {
    "standard-macos-4.json": "5d16feae49f3e5148eb6de39a69163cdd7c78c860e2ebef1cd88674bcb229037",
    "google-macos-4.json": "856bcbb795cdf8969bddeb654a3b4cb26ec0fc17f2b2986bd058248fe17dd2f5",
}


def faculty_report(*, target=29):
    """Render the actual measurements for one server release, never borrow previous timings."""
    require(target in (29, 30), "이 버전의 QA3 측정 원본이 등록되지 않았습니다.")
    records = REHEARSALS if target == 29 else FEEDBACK_REHEARSALS
    results = []
    for name, pin in records.items():
        raw = ubuntu.offline.local(HERE / "distribution_inputs" / f"classroom-49{target}" / name, 65536)
        require(sha256(raw).hexdigest() == pin, "20명 모의 수업 측정 원본과 일치하지 않습니다.")
        item = json.loads(raw, object_pairs_hook=capacity._unique)
        edition, machine, workers = identity(item, target=target)
        expected = {"arm64": "macos", "aarch64": "ubuntu"}[machine]
        require(name == f"{edition}-{expected}-{workers}.json", "모의 수업 기록과 실습 장비가 다릅니다.")
        results.append(item)
    return render(results, target=target)


def with_draft_desk(source, version):
    """Embed the version's operator checklist before hashing the inline assets."""
    quiz_versions = tuple(f"R10.49.{n}" for n in _QUIZ_TARGETS)
    require(version in ("R10.49.41", *quiz_versions), "현장 점검표 버전을 확인하세요.")
    for suffix, marker in (("html", "<footer>"), ("css", "</style>"), ("js", "</script>")):
        require(source.count(marker) == 1, "현장 점검 화면의 삽입 위치를 확인하세요.")
        extra = (HERE / ("field_desk_4941." + suffix)).read_text(encoding="utf-8")
        if suffix == "html" and version in quiz_versions:
            extra = extra.replace(
                "교수자와 전산 담당자가 별도의 시험 분반에서 모의 학생 A와 B로 진행합니다.",
                "자동 시험이 끝나면 임시 서버가 종료됩니다. 별도로 설치한 기관 평가판의 시험 분반에서 "
                "모의 학생 A와 B로 진행하세요. 설치 묶음의 Python-Class.html에 예시 풀이가 있습니다.")
        if suffix == "css":
            extra = (HERE / "field_desk.css").read_text(encoding="utf-8") + extra
        if suffix == "js":
            shared = (HERE / "field_desk.js").read_text(encoding="utf-8")
            if version in quiz_versions:
                extra += "\n" + (HERE / "field_desk_4944.js").read_text(encoding="utf-8")
            if version in quiz_versions and version != "R10.49.44":
                extra += "\n" + (HERE / "field_desk_4945.js").read_text(encoding="utf-8")
            hooks = {
                "  function updateReview() {": extra + "\n  function updateReview() {",
                "    reset.disabled = passed + failed === 0;":
                    "    reset.disabled = passed + failed === 0;\n"
                    "    element('field-next').disabled = status === 'reviewed';",
                "    updateReview();\n  }\n  element('field-save')":
                    "    updateReview();\n    currentSettings();\n  }\n  element('field-save')",
            }
            for old, new in hooks.items():
                require(shared.count(old) == 1, "현장 점검표의 공통 동작을 확인하세요.")
                shared = shared.replace(old, new)
            extra = shared
        source = source.replace(marker, extra.replace("@@version@@", version) + marker)
    return (source.replace("준비 도구와 문제 해결</a>",
                           '준비 도구와 문제 해결</a><a href="#field">두 좌석 점검 ↓</a>')
            .replace("20명 모의 수업 결과 보기", "20명 모의 수업 기록 확인"))
