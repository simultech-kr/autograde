"""Render a synthetic classroom rehearsal, labeling only reviewed kit/runner pairs."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import runpy
from string import Template
import tempfile


RUNNER = runpy.run_path(str(Path(__file__).resolve().with_name("check_python_institution.py")))
RELEASES = {
    "4b9b87bd366aea076d24b5e0af2bdee6327405f1faa8b04bd612e68185c193e8": (
        "R8.5", "c47164e4346ac67c63dd311be838c417fdfcaebb8cf3630a836c020b7afe83c2"),
    "8d27430a5eaf98416ad4219c837396c84ded58f8cb3a852930252c2a15d950bb": (
        "R8.6", "087153190829ad52f46a63b1977d1f2a2a770c789a9640bb6b1073a58830afb9"),
    "a2f85e408a99ef2407f06d20f35be5bc62a090d7e106b0223c9df16bc707cd6f": (
        "R8.9", "62f6f359d734bc0428c591541ad4f77188d6c167bef6a030585678f95aa117e7"),
    "7358d5d6f60fdbc63ad89b087dca02f2c0d27bac06da0c9101726aeb1dde3819": (
        "R9.0", "0f17e431086ce84b80f5fe106d715c50368c27e657937fe1bb45cd55f125c985"),
    "f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1": (
        "R9.5", "caf965b2402919bca30b9c02e7040987b171da699e2e93791b18660536e79173"),
    "3960c8b748e68e2ce7b8109e6fca9387bcca057996e04f165c40ebc10b3700d8": (
        "R9.6", "e7731f792f4b2df5fd31acd27dfd728db3d03fc32ea249d9a6f42dc7b8c1d935"),
    "52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc": (
        "R9.8", "aa86bfba571edccb1aea05ec0239d77bd6c51e85fd91014e95421c5634cecb2b"),
    "bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4": (
        "R10.4", "1c584880afa483f437a6795e79388b531be7c65372987acbcdf3d97b06b5e1ca"),
    "0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44": (
        "R10.8", "25ce647e74a5a3d579915ba494620dc7d2cd7bb06e00d6ab5b16353c1fc4488a"),
}
CHECKS = {*RUNNER["COMMON"], *RUNNER["PREVIEW"], "tls_cli", "tls_portal",
          "grade_withdrawn", "access_review", "capacity"}
FEEDBACK_CHECKS = CHECKS | {"teaching", "direct_claim_route", "practice", "case_resolved",
                            "grading_progress", "workshop_catalog", "receipt_feedback"}
RELEASE_CHECKS = {
    None: CHECKS,
    "R8.5": CHECKS,
    "R8.6": CHECKS | {"teaching"},
    "R8.9": CHECKS | {"teaching", "direct_claim_route"},
    "R9.0": CHECKS | {"teaching", "direct_claim_route", "practice"},
    "R9.5": FEEDBACK_CHECKS,
    "R9.6": FEEDBACK_CHECKS,
    "R9.8": FEEDBACK_CHECKS | {"web_results_scope"},
    "R10.4": FEEDBACK_CHECKS | {"web_results_scope", "portal_practice"},
    "R10.8": FEEDBACK_CHECKS | {"web_results_scope", "portal_practice", "precheck_lesson"},
}
# BEGIN R10.10 classroom
RELEASES["9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4"] = (
    "R10.10", "fbece6d3aa8530a14fd74dec6d450d000a4fdb45a35ec1e0bc15f5be8031b9cb")
RELEASE_CHECKS["R10.10"] = RELEASE_CHECKS["R10.8"] | {"table_authoring"}
RELEASES["1119bc3b3adc24de60a84ca15d13cf90d173510f9a9bee15bfca2dc6816d5cdb"] = (
    "R10.30", "0802da57b0238ff78f0080a4ca8f8bf1e8657ba6f92a5f86ac5af6c51b775580")
RELEASE_CHECKS["R10.30"] = RELEASE_CHECKS["R10.10"] | {"student_attempts", "web_submission"}
RELEASES["b8a1362c9ea7bc6dbd38d7d3b4c345af22262a29afd8864fd8c1dad562cb96f6"] = (
    "R10.31", "7721d9d69c3cbe9dab08a21b706489a69cbf785975328b9fd260324591a62bbb")
RELEASE_CHECKS["R10.31"] = RELEASE_CHECKS["R10.30"]
RELEASES["7d2c12db8f0af030da37e2b9d77adc82e7ecd1b98a8f7051f7b25d20886106e5"] = (
    "R10.32", "b818e1d22ed680d855df693b8d5b315619e46bf4f7a5894bd5d84bd61808a611")
RELEASE_CHECKS["R10.32"] = RELEASE_CHECKS["R10.31"] | {"browser_practice"}
RELEASES["fc83b6f71e2f02a74695dba2d2e2e3472f7a5f31f279ad86402ad849d66f7fd6"] = (
    "R10.33", "9d64e3f75341d304730240bebcca96f6455c1b56900c4f6c9ec6702aeaf4e629")
RELEASE_CHECKS["R10.33"] = RELEASE_CHECKS["R10.32"]
RELEASES["eb33d4385a05abd1831bcbed01c1a385857abedb263d504c2fdd2101d76227a9"] = (
    "R10.34", "5e3e24b15fe2c928ada8d155326e55e4827a8bd50580b0e2493691ba672244f4")
RELEASE_CHECKS["R10.34"] = RELEASE_CHECKS["R10.33"]
WEB_CHECKS = RELEASE_CHECKS["R10.30"] - {"capacity"} | {"web_capacity"}
SEMESTER_KIT = "bf0879a828adf9ece0623f41b50c0f17f3027dedf2e1368e0a622100e033ab3a"
SEMESTER_RUNNER = "68bb2b72fd2f83041657a2ba9706e5141deadd0113de7be39e8111a4cd053280"
RECOVERY_KIT = "de1d7cd37e43acb28ffb517458fa2f16b9617b2b275ad06172ce23340dad7e54"
RECOVERY_RUNNER = "71cfcb6e01d85ebbb501965d05302776b3c7d7eaed4ab2fb8893b535aae0aba8"
RESUME_KIT = "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844"
RESUME_RUNNER = "d6128afaea2e39fd27e3e312fa7871576e8a27e83483f221fac832139a6b3d96"
SEMESTER_WEB = {SEMESTER_KIT: SEMESTER_RUNNER, RECOVERY_KIT: RECOVERY_RUNNER, RESUME_KIT: RESUME_RUNNER}
WEB_TIMES = (
    ("setup_seconds", "수업 준비", "로그인 및 과제 조회"),
    ("practice_seconds", "수업 준비", "연습 ZIP 다운로드"),
    ("first_receipt_seconds", "첫 제출", "접수"),
    ("first_result_seconds", "첫 제출", "결과 공개"),
    ("first_visible_seconds", "첫 제출", "포털에서 점수 확인"),
    ("final_receipt_seconds", "재제출", "접수"),
    ("final_result_seconds", "재제출", "결과 공개"),
    ("final_visible_seconds", "재제출", "포털에서 점수 확인"),
)
WEB_RETRIES = {"web_429": "웹 요청 제한", "web_busy": "제출 서버 응답 지연"}

# Keep the original IDE output byte-for-byte for historical classroom packages.
IDE_COPY = dict(
    mode="Python 수업 · 동시 제출 시험",
    overview="웹과 IDE API에 동시에 접속해 한 명당 두 번 제출했습니다. 학생 포털에서 조회한 점수 ${portal_results}건을 대조했습니다.",
    timing="접수와 결과 공개에 걸린 시간",
    visibility="",
)
WEB_COPY = dict(
    mode="Python 수업 · 웹 전용 동시 제출 시험",
    overview="모의 학생별로 포털 로그인, 연습 ZIP 다운로드, 두 차례의 동시 제출을 HTTPS 요청으로 재현했습니다. "
             "웹 제출 ${web_submissions}건의 공개 점수를 모두 확인했습니다. 실제 브라우저 동시 사용은 별도 검증이 필요합니다.",
    timing="연습 파일 받기부터 포털 점수 확인까지",
    visibility="<p><b>포털에서 점수 확인</b>은 답안 전송부터 학생용 API가 공개 점수를 반환할 때까지입니다. "
               "접수와 채점, 주기적인 조회 간격이 포함됩니다. 화면을 그리는 시간은 측정하지 않았습니다.</p>",
)


def legacy_renderer(source: bytes) -> bytes:
    """Preserve the byte-exact R10.8 launcher without maintaining a second renderer."""
    prefix, begin, rest = source.partition(b"# BEGIN R10.10 classroom\n")
    _, end, suffix = rest.partition(b"# END R10.10 classroom\n")
    legacy = re.sub(rb"(?ms)^ *# BEGIN R10\.31 classroom\n.*?^ *# END R10\.31 classroom\n", b"", prefix + suffix)
    for key, text in IDE_COPY.items():
        legacy = legacy.replace(("${" + key + "}").encode(), text.encode())
    for current, original in (
        (b'"seconds", metric_key}', b'"seconds", "capacity"}'),
        (b'trial[metric_key]', b'trial["capacity"]'),
        (b"timing_rows(metrics, times=TIMES)", b"timing_rows(metrics)"),
        (b"in times", b"in TIMES"),
        (b"retry_labels.items()", b"RETRIES.items()"),
        (b"page.substitute(", b"PAGE.substitute("),
        (b"timing_rows(metrics, times)", b"timing_rows(metrics)"),
    ):
        legacy = legacy.replace(current, original)
    if not begin or not end or sha256(legacy).hexdigest() != (
            "0ec201e6f6f8fbea0e953b72a42de9226646dfca6fa1b466a92ec29d2b124cb8"):
        raise ValueError("The historical R10.8 classroom renderer does not match.")
    return legacy


# END R10.10 classroom
FIELDS = set("schema synthetic production_approved started_utc os arch python passed runs "
             "kit_sha256 runner_sha256 image_platform image_sha256".split())
TIMES = (
    ("setup_seconds", "수업 준비", "로그인부터 과제 다운로드까지"),
    ("first_receipt_seconds", "첫 제출", "접수"),
    ("first_result_seconds", "첫 제출", "결과 공개"),
    ("final_receipt_seconds", "재제출", "접수"),
    ("final_result_seconds", "재제출", "결과 공개"),
)
RETRIES = {"web_429": "웹 요청 제한", "api_429": "API 요청 제한", "api_busy": "API 처리 지연",
           "result": "결과 조회", "catalog": "과제 목록 조회"}


def require(condition):
    if not condition:
        raise ValueError("기관 시험 기록의 항목·환경·검사값을 확인하세요.")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def validate(data: bytes, kit: str, runner: str):
    """Accept a closed set of aggregate fields. No identities, paths or free-text labels."""
    try:
        r = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        require(isinstance(r, dict) and set(r) == FIELDS
                and r["schema"] == "autograde.institution-rehearsal.v1"
                and r["synthetic"] is True and r["production_approved"] is False and r["passed"] is True
                and r["kit_sha256"] == kit and r["runner_sha256"] == runner
                and all(re.fullmatch("[0-9a-f]{64}", r[k]) for k in FIELDS if k.endswith("_sha256"))
                and re.fullmatch(r"3\.12\.[0-9]{1,3}", r["python"]))
        require(r["os"] == "Darwin" and r["arch"] in {"arm64", "x86_64"}
                or re.fullmatch(r"Ubuntu 24\.04(?:\.[0-9]{1,2})? LTS", r["os"])
                and r["arch"] in {"aarch64", "x86_64"})
        expected = "linux/amd64" if r["arch"] == "x86_64" else "linux/arm64"
        require(r["image_platform"] == expected)
        require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                             r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)", r["started_utc"]))
        utc = datetime.fromisoformat(r["started_utc"].replace("Z", "+00:00"))
        local = utc.astimezone(timezone(timedelta(hours=9)))
        require(isinstance(r["runs"], list) and len(r["runs"]) == 1)
        trial = r["runs"][0]
        release, expected_runner = RELEASES.get(kit, (None, runner))
        require(runner == expected_runner)
        expected_checks = RELEASE_CHECKS[release]
        # BEGIN R10.31 classroom
        require(isinstance(trial, dict))
        metric_key = "web_capacity" if "web_capacity" in trial else "capacity"
        if metric_key == "web_capacity":
            # Earlier reviewed runners only generated IDE capacity reports.
            require(release in {"R10.31", "R10.32", "R10.33", "R10.34"} or
                    (release is None and runner not in {digest for _, digest in RELEASES.values()}))
            expected_checks = WEB_CHECKS
            if kit in SEMESTER_WEB or runner in SEMESTER_WEB.values():
                require(SEMESTER_WEB.get(kit) == runner)
                expected_checks = expected_checks | {"browser_practice", "semester_checker"}
        elif release is None and isinstance(trial.get("checks"), dict) and "web_submission" in trial["checks"]:
            expected_checks = RELEASE_CHECKS["R10.30"]
        if release in {"R10.32", "R10.33", "R10.34"} or (release is None and isinstance(trial.get("checks"), dict)
                                   and {"browser_practice", "web_submission"} <= trial["checks"].keys()):
            expected_checks = expected_checks | {"browser_practice"}
        # END R10.31 classroom
        require(isinstance(trial, dict) and set(trial) == {"scenario", "passed", "checks", "seconds", metric_key}
                and trial["scenario"] == "fresh" and trial["passed"] is True
                and type(trial["seconds"]) in (int, float) and 0 < trial["seconds"] <= 1810
                and isinstance(trial["checks"], dict) and set(trial["checks"]) == expected_checks
                and all(v is True for v in trial["checks"].values()))
        metrics = trial[metric_key]
        require(isinstance(metrics, dict))
        # BEGIN R10.31 classroom
        if metric_key == "web_capacity":
            return r, RUNNER["validate_capacity"](metrics, metrics.get("students"), web=True), local
        # END R10.31 classroom
        return r, RUNNER["validate_capacity"](metrics, metrics.get("students")), local
    except (RUNNER["Failure"], TypeError, RecursionError, OverflowError, KeyError, ValueError):
        raise ValueError("완료된 동시 제출 시험 한 건과 일치하는 설치본 및 점검 도구 SHA-256이 필요합니다.") from None


def timing_rows(metrics, times=TIMES):
    ceiling = max(metrics[key]["max"] for key, *_ in times) or 1
    for key, label, phase in times:
        p95, maximum = (metrics[key][k] for k in ("p95", "max"))
        yield (f'<tr><th scope="row"><b>{label}</b> <span>{phase}</span></th>'
               f'<td class="chart" aria-hidden="true"><div style="width:{maximum / ceiling:.3%}">'
               f'<i style="width:{p95 / (maximum or 1):.3%}"></i></div></td>'
               f'<td>{p95:.3f}초</td><td>{maximum:.3f}초</td></tr>')


def render(data: bytes, kit_sha256: str, runner_sha256: str) -> bytes:
    report, metrics, local = validate(data, kit_sha256, runner_sha256)
    checks = report["runs"][0]["checks"]
    practice = ('<p><strong>연습 ZIP</strong> &nbsp;예비 시험에서 배포를 켜고 학생 계정으로 시작 코드와 공개 예제를 받았습니다. '
                '배포를 끈 뒤 다시 받을 수 없고 제출 기록과 점수가 그대로인 것을 확인했습니다.</p>'
                if "portal_practice" in checks else "")
    if "precheck_lesson" in checks:
        practice += ('<p><strong>문법 점검</strong> &nbsp;별도 모의 분반에서 0점 답안에 대한 교수자용 예시 4개와 '
                     '학생 접근 차단을 확인했습니다. 만점으로 재제출한 뒤 예시 링크와 이전 주소가 닫혔습니다.</p>')
    system = "macOS" if report["os"] == "Darwin" else report["os"]
    retries = metrics["retries"]
    # BEGIN R10.31 classroom
    web = "web_capacity" in checks
    times, retry_labels = (WEB_TIMES, WEB_RETRIES) if web else (TIMES, RETRIES)
    page = Template(PAGE.safe_substitute(WEB_COPY if web else IDE_COPY))
    if web:
        practice = (
            f'<p><strong>웹 전용 경로</strong> &nbsp;학생이 받은 연습 ZIP {metrics["practice_downloads"]}건이 모두 교수자 배포본과 일치했습니다. '
            f'모의 학생의 IDE 수령은 {metrics["ide_claims"]}건이었습니다.</p>'
            f'<p><strong>개인별 결과 보호</strong> &nbsp;다른 학생의 결과를 조회한 요청을 '
            f'{metrics["cross_student_denials"]}건 차단했습니다. 본인 계정에서는 해당 결과를 확인했습니다.</p>')
    # END R10.31 classroom
    counts = " · ".join(f"{label} {retries[k]}회" for k, label in retry_labels.items() if retries[k])
    retry_note = (f'<p class="retry"><strong>자동 재시도 {sum(retries.values())}회</strong> &nbsp; {counts}</p>'
                  if counts else '<p class="meta">자동 재시도 0회</p>')
    return page.substitute(
        date=local.strftime("%Y. %m. %d. %H:%M"), system=escape(system), arch=escape(report["arch"]),
        python=report["python"], platform=report["image_platform"], checks=len(checks), practice=practice,
        release=RELEASES[kit_sha256][0] if kit_sha256 in RELEASES else "개별 시험",
        kit=kit_sha256, runner=runner_sha256, image=report["image_sha256"], report=sha256(data).hexdigest(),
        rows="".join(timing_rows(metrics, times)), retry_note=retry_note, **metrics).encode("utf-8")


PAGE = Template("""<!doctype html>
<html lang="ko">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Python 수업 동시 제출 시험 · 모의 학생 ${students}명 · Autograde</title>
<style>
*{box-sizing:border-box}
:root{--ink:#152339;--sub:#50627b;--blue:#174eb6;--teal:#00674e;--line:#dbe3ee;--pale:#edf4ff}
body{margin:0;background:#f4f6fa;color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{background:white;border-bottom:1px solid var(--line)}
header>div,main{max-width:1024px;margin:auto;padding:0 30px}
header>div,.line,summary{display:flex;justify-content:space-between;align-items:center;gap:12px}
header>div{min-height:64px;color:var(--sub);font-size:14px}
header b{font-size:20px;letter-spacing:-.6px;color:var(--ink)}
mark{display:inline-grid;place-items:center;color:white;background:var(--blue);font:bold 18px monospace;
vertical-align:2px;width:31px;height:31px;border-radius:8px;margin-right:9px}
main{padding-block:30px}p,h1,h2,dl,dd{margin:0}p,dt,.meta{color:var(--sub)}
h1{font-size:clamp(25px,3.5vw,35px);line-height:1.3;margin:8px 0;letter-spacing:-1.2px}
h2{font-size:21px;margin:24px 0 10px;letter-spacing:-.6px}
.tag{color:var(--blue);font-weight:700;font-size:14px}
.ok{display:inline-block;padding:4px 11px;color:var(--teal);background:#dcf5eb;border-radius:6px;font-weight:700;font-size:14px}
.pair,.proof{display:grid;gap:14px;grid-template-columns:repeat(2,1fr)}
article,.panel{background:white;border:1px solid var(--line);border-radius:14px;overflow:hidden}
article{padding:18px 22px}.group{font-size:15px;color:var(--sub)}
.score{font-size:26px;letter-spacing:-.8px}.score span{color:#77869b;font-weight:400;padding:0 5px}
.up{color:var(--teal)}.down{color:var(--blue)}
dl{display:flex;justify-content:space-between;gap:6px;padding-top:12px;margin-top:12px;border-top:1px solid var(--line)}
dt,.meta,.proof p,footer,summary,.retry{font-size:14px}dd{font-size:19px;font-weight:700}
.proof{padding:15px 4px 0}.proof b{color:var(--ink)}.proof b:before{content:"✓ ";color:var(--teal)}
table{border-spacing:0;border-collapse:collapse;width:100%;white-space:nowrap}
td,th{padding:9px 18px;text-align:right}th:first-child{text-align:left}
thead{background:#eaf1ff;font-size:14px;color:#23447f}
tbody tr{border-top:1px solid var(--line)}tbody th{font-weight:400;font-size:15px}
tbody th b{display:inline-block;min-width:76px}th span{color:var(--sub)}
td:nth-child(3){font-weight:700;color:var(--blue)}
.chart{width:38%;padding-inline:0}.chart div,.chart i{height:9px;border-radius:4px;background:#c4d9ff}
.chart i{display:block;background:#245ec2}
.notes{border-top:1px solid var(--line);padding:13px 18px;font-size:14px}.notes b{color:var(--ink)}
.retry{background:#fff4d6;color:#714300;padding:10px 14px;border-radius:8px;margin-top:10px}
.panel+.meta{margin-top:8px}
footer{margin-top:20px;padding-top:16px;border-top:1px solid var(--line)}
footer strong{color:var(--ink)}footer p+p{margin-top:5px}
summary{color:var(--blue);font-weight:700;cursor:pointer;min-height:46px}
summary:after{content:"＋";font-size:18px}details[open] summary:after{content:"－"}
summary::-webkit-details-marker{display:none}summary:focus-visible{outline:2px solid var(--blue)}
code{display:block;margin-bottom:8px;font:13px/1.6 monospace;word-break:break-all}
@media(max-width:820px){.chart{width:23%}td,th{padding-inline:12px}}
@media(max-width:700px){
header>div,main{padding-inline:16px}header>div{min-height:56px;font-size:12px}header b{font-size:18px}
main{padding-block:20px}.pair,.proof{grid-template-columns:1fr;gap:10px}
.tag,.ok{font-size:13px}.ok{flex-shrink:0}.score{font-size:22px}article{padding:13px 16px}
.chart{display:none}table{white-space:normal}td,th{padding:8px;font-size:14px}td{white-space:nowrap}
tbody th b{display:block}th span{font-size:13px}.notes{padding:12px}h2{font-size:19px;margin-top:20px}
}
@media(max-width:360px){.score{font-size:19px}td,th{padding:6px 5px;font-size:13px}.group,dt{font-size:13px}}
@page{size:A4;margin:12mm}
@media print{
body{background:white;font-size:13px}main,header>div{padding:0}header>div{min-height:38px}
main{margin-top:14px}h1{font-size:24px}h2{margin:14px 0 6px;font-size:17px}
article{padding:10px 14px}.score{font-size:20px}dl{margin-top:6px;padding-top:6px}
td,th{padding:5px 10px}.chart{width:25%}.notes,.proof,footer{padding:9px 0}
.notes{padding-inline:10px}.meta,.proof p,footer,.notes,.retry{font-size:12px}
footer{margin-top:8px}summary{display:none}article,.panel,footer{break-inside:avoid}
}
</style>
<header><div><b><mark aria-hidden="true">&gt;_</mark>Autograde</b><span>기관 평가판 · $release</span></div></header>
<main>
<div class="line"><span class="tag">${mode}</span><span class="ok">${checks}개 항목 통과</span></div>
<h1>모의 학생 ${students}명의 제출 ${submissions}건을 모두 채점했습니다</h1>
<p>${overview}</p>
<h2>재제출 후 이번 점수와 최고점</h2>
<div class="pair">
<article><div class="line"><b class="group">점수 상승 · ${improved}명</b>
<strong class="score up">60점 <span>→</span> 100점</strong></div>
<dl><div><dt>이번 점수</dt><dd>100점</dd></div><div><dt>이전 최고점</dt><dd>60점</dd></div>
<div><dt>전체 최고점</dt><dd>100점</dd></div></dl></article>
<article><div class="line"><b class="group">점수 하락 · ${regressed}명</b>
<strong class="score down">100점 <span>→</span> 60점</strong></div>
<dl><div><dt>이번 점수</dt><dd>60점</dd></div><div><dt>이전 최고점</dt><dd>100점</dd></div>
<div><dt>전체 최고점</dt><dd>100점</dd></div></dl></article>
</div>
<div class="proof"><p><b>학생 결과</b> &nbsp;${previous_verified}명의 이전 최고점을 확인했습니다. 같은 제출 요청을 ${replays}번 다시 보내도 중복 접수되지 않았습니다.</p>
<p><b>교수자 정산</b> &nbsp;최신 점수와 최고점 두 기준으로 성적표 CSV와 제출 코드 ZIP을 각각 대조했습니다.</p></div>
<h2>${timing}</h2>
<div class="panel">
<table aria-label="단계별 소요 시간"><thead><tr><th scope="col">측정 단계</th>
<th class="chart" aria-hidden="true"></th><th scope="col">P95</th><th scope="col">최대</th></tr></thead>
<tbody>$rows</tbody></table>
<div class="notes"><p><b>접수</b>는 학생이 답안을 전송한 뒤 접수 응답(HTTP 202)을 받기까지, <b>결과 공개</b>는 서버가 접수한 뒤 점수를 공개하기까지 걸린 시간입니다.</p>
${visibility}<p><b>P95</b>는 해당 단계에서 학생의 95% 이상이 이 시간 안에 마쳤다는 뜻입니다. 최대는 가장 오래 걸린 한 명의 기록입니다.</p></div>
</div>
$retry_note
<footer>$practice
<p><strong>시험 환경</strong> &nbsp;$date 한국 시각 · $system ($arch) · Python $python · 채점기 $platform · 작업자 ${workers}개</p>
<p>한 장비 안에서 HTTPS 루프백으로 진행한 합성 시험입니다. 예비 시험 1명은 집계에서 제외했고 모의 학생 ${verified_logouts}명의 로그아웃을 확인했습니다. 실제 교내망과 실습실 PC는 별도 검증이 필요합니다. 수용 인원이나 응답 시간을 보장하지 않으며 운영 승인은 별도입니다.</p>
<details><summary>시험 기록과 설치 파일의 SHA-256 확인</summary>
시험 기록 JSON<code>$report</code>기관 설치본<code>$kit</code>점검 도구<code>$runner</code>채점 이미지<code>$image</code>
<p>배포 담당자가 별도로 제공한 값과 대조하세요. 이 문서는 시험 당시의 기록입니다.</p></details>
</footer></main></html>
""")


def build(report: Path, output: Path, kit_sha256: str, runner_sha256: str):
    require(not report.is_symlink() and report.is_file() and report.stat().st_size <= 32768)
    with report.open("rb") as handle:
        data = handle.read(32769)
    require(len(data) <= 32768)
    content = render(data, kit_sha256, runner_sha256)
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as scratch:
        staged = Path(scratch) / "report.html"
        staged.write_bytes(content)
        staged.chmod(0o600)
        os.link(staged, output)
    return {"sha256": sha256(content).hexdigest(), "production_approved": False}


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "시험 기록·검사값과 새 출력 경로를 확인하세요. --help로 사용법을 볼 수 있습니다.\n")


if __name__ == "__main__":
    parser = Arguments(allow_abbrev=False, description="모의 수업의 동시 제출 시험 결과를 HTML로 저장합니다.")
    parser.add_argument("--report", type=Path, required=True, help="완료된 시험 기록 JSON")
    parser.add_argument("--output", type=Path, required=True, help="새 HTML 경로")
    parser.add_argument("--kit-sha256", required=True, help="별도로 받은 기관 설치본의 SHA-256")
    parser.add_argument("--runner-sha256", required=True, help="별도로 받은 시험 도구의 SHA-256")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.report, args.output, args.kit_sha256, args.runner_sha256)))
    except (ValueError, OSError):
        parser.error("invalid input")
