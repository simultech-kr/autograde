"""Strict, aggregate-only evidence and offline result for the d833beb51633 Ubuntu check."""
import re

from scripts.classroom_trial import IMAGES


PINS = {
    "standard": "4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66",
    "google": "285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02",
}
_SOURCE = "d833beb5163349046a0fce4bb3294c4e4b296036"
_WHEEL = "5f730fda1ade2a10bf34ff2b34a7a7939c0d98c466ec5b1c9fd0e432566e7fb5"
_RELEASE = {"standard": "classroom-17251deeb2f8ea41", "google": "classroom-7ca1c1bff0fa3a87"}
_LABEL = {"standard": "표준판", "google": "Google 연동판"}
_CPU = {"arm64": "ARM64", "amd64": "Intel·AMD x86-64"}
_ROUTES = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                         "student_bootstrap", "student_portal", "web"), True)
_METRICS = {
    "receipt_to_running_seconds": "접수 → 채점 시작",
    "running_to_graded_seconds": "채점 시작 → 채점 완료",
    "graded_to_publication_seconds": "채점 완료 → 결과 공개",
    "receipt_to_publication_seconds": "접수 → 결과 공개",
}
_ERROR = "시험 기록과 설치판, 장비 종류, 검사 도구를 다시 확인하세요."


def _require(ok):
    if not ok:
        raise ValueError(_ERROR)


def image(arch):
    _require(type(arch) is str and arch in _CPU)
    pin = IMAGES[arch]
    return f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"


def _digest(value):
    _require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value))
    return value


def _integer(value, limit=(1 << 63) - 1):
    _require(type(value) is int and 0 < value <= limit)
    return value


def _duration(value, limit=86400):
    _require(type(value) in (int, float) and 0 <= value <= limit)
    return value


def _times(sample):
    maximum = _duration(sample["max"])
    return dict(max=maximum, p95=_duration(sample["p95"], maximum))


def _wave(sample, limit):
    maximum = _duration(sample["max_remaining_seconds"], limit)
    return dict(max_remaining_seconds=maximum, min_remaining_seconds=_duration(sample["min_remaining_seconds"], maximum),
                receipt_seconds=_times(sample["receipt_seconds"]))


def _exact(actual, required):
    # Keep the schema closed even for fields the HTML does not display. Avoid
    # accepting booleans for integers or unknown fields carrying private data.
    _require(type(actual) is type(required))
    if type(required) is dict:
        _require(actual.keys() == required.keys())
        for key, value in required.items():
            _exact(actual[key], value)
    elif type(required) is list:
        _require(len(actual) == len(required))
        for item, value in zip(actual, required):
            _exact(item, value)
    else:
        _require(actual == required)


def _expected(trial, edition, arch):
    original = trial["replacement"]["original"]
    stop = _integer(trial["unpublished_on_stop"], 40)
    replacement = dict(
        original_and_restored_match=True, source_downloads=80, foreign_source_denials=40,
        student_sessions_denied=40, ide_tokens_denied=20, instructor_session_denied=True,
        blocked_bad_digest=True, protected_setup=True, direct_launch_denied=True, report_checked=True,
        restored_stopped=True, after_deadline=True, exports=["latest", "best"], resubmission_score=60,
        previous_best=100, replacement_backup_receipts=81, separate_database=True, separate_physical_host=False,
        original=dict(students=40, receipts=80, published=80, archives=80,
                      source_bytes=_integer(original["source_bytes"]), sha256=_digest(original["sha256"])))
    return dict(
        synthetic=True, production_approved=False, passed=True, scratch_removed=True, platform="ubuntu",
        modified=False, operator_zip=edition, google_available=edition == "google", image=image(arch),
        source_commit=_SOURCE, wheel_sha256=_WHEEL, archive_sha256=PINS[edition], source_files=459,
        release_id=_RELEASE[edition], worker_count=2, admission_check_passed=True, rejected_upload_persisted=False,
        students=40, web=20, ide=20, submissions=80, published=80, receipt_lookups=80, replays=8,
        verified_backup_receipts=80, lookup_after_deadline=True, exports=["latest", "best"],
        routes=[dict(internal=_ROUTES, https=_ROUTES)] * 3, replacement=replacement,
        unpublished_on_stop=stop, unpublished_on_restart=_integer(trial["unpublished_on_restart"], stop),
        temporary_file_bytes=_integer(trial["temporary_file_bytes"]), drain_seconds=_duration(trial["drain_seconds"]),
        setup_seconds=_times(trial["setup_seconds"]), first=_wave(trial["first"], 86400),
        second=_wave(trial["second"], 25.1),
        timing=dict(submissions=40, **{key: _times(trial["timing"][key]) for key in _METRICS}))


def validate(result, edition, arch, kit_hash):
    """Bind both levels of the record to the caller's verified files and CPU."""
    _require(__debug__ and type(edition) is str and edition in PINS)
    try:
        trial = _expected(result["trial"], edition, arch)
        total = _integer(result["temporary_file_bytes"])
        _require(total > trial["temporary_file_bytes"])
        _exact(result, dict(trial=trial, architecture=arch, edition=edition, kit_sha256=_digest(kit_hash),
                            archive_sha256=PINS[edition], passed=True, production_approved=False,
                            temporary_file_bytes=total, scratch_removed=True))
    except (KeyError, TypeError, IndexError):
        raise ValueError(_ERROR) from None


def _row(label, values):
    return (f'<tr><th scope="row">{label}</th><td>{values["p95"]:.3f}초</td>'
            f'<td>{values["max"]:.3f}초</td></tr>')


def render(result) -> bytes:
    """Show only fixed labels, verified numbers and abbreviated file fingerprints."""
    _require(type(result) is dict)
    edition, arch, kit = (result.get(k) for k in ("edition", "architecture", "kit_sha256"))
    validate(result, edition, arch, kit)
    trial = result["trial"]
    rows = "".join(_row(label, trial["timing"][metric]) for metric, label in _METRICS.items())
    extra = (" 기관의 Google 로그인과 Classroom 연결은 별도로 시험하세요." if edition == "google" else "")
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>수업 복원 점검 · {_LABEL[edition]} · Autograde</title>
<style>{_CSS}</style></head><body>
<header><strong>Autograde</strong><span>Ubuntu 24.04 · {_CPU[arch]} · {_LABEL[edition]}</span></header>
<main><h1>수업 복원 후 제출 80건을 확인했습니다</h1>
<p>한 대에서 가상 학생 40명으로 시험했습니다. 웹과 IDE 경로에서 각각 20명이 두 번씩 제출했습니다.</p>
<dl><div><dt>접수 및 결과 공개</dt><dd>80 / 80건</dd></div>
<div><dt>복원 후 원본 일치</dt><dd>80 / 80건</dd></div>
<div><dt>추가 제출 후 백업</dt><dd>81건</dd></div></dl>
<section><h2>학생이 기다린 시간</h2>
<table><caption>각 단계의 40건을 빠른 순으로 정렬했습니다.</caption>
<thead><tr><th scope="col">구간</th><th scope="col">38번째</th><th scope="col">최장</th></tr></thead>
<tbody>{_row("실습 준비", trial["setup_seconds"])}{_row("첫 제출 접수", trial["first"]["receipt_seconds"])}
{_row("재제출 접수", trial["second"]["receipt_seconds"])}</tbody></table>
<table><caption>첫 제출 40건의 서버 처리 시간</caption>
<thead><tr><th scope="col">구간</th><th scope="col">38번째</th><th scope="col">최장</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>38번째는 95백분위입니다. 구간마다 순위가 달라질 수 있어 전체 소요 시간은 마지막 행에서 확인하세요.</p></section>
<section><h2>서버 중단과 복원</h2><ul>
<li>중단 시 {trial["unpublished_on_stop"]}건, 재시작 직전 {trial["unpublished_on_restart"]}건이 미공개였습니다.
재시작 후 전부 공개했고 마감 뒤 접수 이력을 확인했습니다.</li>
<li>같은 장비의 별도 설치에 복원했습니다. 기존 학생 세션 40개와 IDE 토큰 20개,
교수자 세션 및 다른 학생의 제출 원본 요청 40건을 거부했습니다.</li>
<li>복원 뒤 다시 제출한 학생의 최신 점수 60점과 이전 최고점 100점을 구분했습니다.</li></ul></section>
<aside><h2>실제 수업 전 확인할 사항</h2>
학교 네트워크와 실습실 좌석별 접속, 다른 장비로의 복구는 현장에서 확인하세요.{extra}
담당 교수자와 응답 시간 및 복원 결과를 검토한 뒤 수업 개설을 결정하세요.</aside></main>
<footer>시험 임시 파일 정리 완료 · 버전 {_SOURCE[:12]} · SHA-256 앞 12자리
<span>설치 ZIP {PINS[edition][:12]}</span><span>검사 도구 {kit[:12]}</span></footer></body></html>""".encode()


_CSS = """
:root{--bg:#f3f6fa;--paper:white;--ink:#17243c;--muted:#455a77;--line:#d6e0ed;
--accent:#164d9f;--hint:#fff6e6;--alert:#8b4800}
*{box-sizing:border-box}body{margin:auto;width:min(94%,920px);color:var(--ink);background:var(--bg);
font:16px/1.55 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header,footer,dl{display:flex;align-items:center;flex-wrap:wrap;gap:8px 18px}
header,footer{justify-content:space-between;color:var(--muted);font-size:14px;padding:16px 0}
header{border-bottom:1px solid var(--line)}strong{color:var(--accent);font-size:20px}
h1,h2,p,dl,dd,ul{margin:0}h1{font-size:clamp(23px,4vw,32px);margin:20px 0 6px;line-height:1.3}
h2{font-size:19px;margin-bottom:6px}section,dl,aside{padding:clamp(12px,3vw,22px);margin-top:16px;
border:1px solid var(--line);background:var(--paper);border-radius:9px;break-inside:avoid}
dl div{flex:1 1 150px}dd{font-size:24px;font-weight:700;color:var(--accent)}
p,dt,caption{font-size:15px;color:var(--muted)}table{width:100%;border-collapse:collapse;text-align:right;
font-size:15px;table-layout:fixed;margin:10px 0}th:first-child,caption{text-align:left}th:first-child{width:44%}
td,th{padding:6px 0;border-bottom:1px solid var(--line)}ul{padding-left:20px}li+li{margin-top:6px}
aside{background:var(--hint);border-left:4px solid var(--alert);color:var(--alert)}
@media(max-width:580px){dl div{display:flex;flex-basis:100%;justify-content:space-between;align-items:center}
dd{font-size:19px}table{font-size:13px}th:first-child{width:38%}}
@media screen and (prefers-color-scheme:dark){:root{--bg:#101b2c;--paper:#182841;--ink:#f3f6fc;
--muted:#c4d3e9;--line:#415776;--accent:#abccff;--hint:#3c2f1c;--alert:#ffda98}}
@page{size:A4;margin:12mm}
@media print{body{width:100%;background:white;font-size:10pt;line-height:1.35}
header,footer,dl,section,aside{padding:8px;margin-top:8px}h1{font-size:17pt;margin-top:8px}
h2,dd{font-size:12pt}p,table,dt,caption,footer{font-size:9pt}th,td{padding:3px 0}}
"""
