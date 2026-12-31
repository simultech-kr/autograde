"""Check an operator ZIP classroom drill and print a safe, offline administrator summary."""
import re


_SOURCE = "58b007f9d7f68167ac81d7e3ef2629f42e02e8e3"
_WHEEL = "167e581d8eafc8b37ca253d70d90b4b8fb6242b8d409a0b4a908e9c1d64b4a85"
_ROUTES = {"api", "api_route", "instructor_login", "instructor_portal",
           "next", "student_bootstrap", "student_portal", "web"}
_EDITIONS = {"standard": "표준형", "google": "Google 연동형"}
_PLATFORMS = {"ubuntu": "Ubuntu", "macos": "macOS"}
_RELEASES = {"standard": "classroom-ef1d8f2126f61148", "google": "classroom-44c37f0771dc7d32"}


def _require(ok, item):
    if not ok:
        raise ValueError(f"모의 수업 검증 실패 · {item}")


def _check(record, **expected):
    for field, value in expected.items():
        _require(type(record[field]) is type(value) and record[field] == value, field)


def _range(low, high, limit):
    return type(low) in (int, float) and type(high) in (int, float) and 0 <= low <= high <= limit


def _validate(trial, edition, archive_sha256, image):
    _require(edition in _EDITIONS and trial["platform"] in _PLATFORMS
             and re.fullmatch(r"[a-f0-9]{64}", archive_sha256)
             and re.fullmatch(r"[a-z0-9][a-z0-9./:_-]{1,439}@sha256:[a-f0-9]{64}", image), "설치 정보")
    _check(trial, passed=True, production_approved=False, synthetic=True, scratch_removed=True,
           modified=False, source_commit=_SOURCE, wheel_sha256=_WHEEL, archive_sha256=archive_sha256,
           source_files=459, release_id=_RELEASES[edition],
           operator_zip=edition, google_available=edition == "google", image=image,
           admission_check_passed=True, rejected_upload_persisted=False, worker_count=2,
           students=40, web=20, ide=20, submissions=80, published=80, receipt_lookups=80,
           verified_backup_receipts=80, replays=8, lookup_after_deadline=True, exports=["latest", "best"])
    restart, stop = trial["unpublished_on_restart"], trial["unpublished_on_stop"]
    _require(type(restart) is type(stop) is int and 0 < restart <= stop <= 40, "재시작 대기 건수")
    _require(type(trial["routes"]) is list and len(trial["routes"]) == 3, "접속 점검 횟수")
    for phase in trial["routes"]:
        for route in ("internal", "https"):
            checks = phase[route]
            _require(type(checks) is dict and _ROUTES <= checks.keys()
                     and all(v is True for v in checks.values()), "포털 및 API 연결")

    timing = trial["timing"]
    _check(timing, submissions=40)
    setup = trial["setup_seconds"]
    _require(_range(setup["p95"], setup["max"], 86400) and _range(0, trial["drain_seconds"], 86400),
             "실습 준비와 서버 재시작 시간")
    for name, limit in (("first", 86400), ("second", 25.1)):
        wave = trial[name]
        _require(_range(wave["min_remaining_seconds"], wave["max_remaining_seconds"], limit), "마감 전 접수")
        stats = wave["receipt_seconds"]
        _require(_range(stats["p95"], stats["max"], 86400), "접수 시간")
    for metric in ("receipt_to_running", "running_to_graded", "graded_to_publication", "receipt_to_publication"):
        stats = timing[metric + "_seconds"]
        _require(_range(stats["p95"], stats["max"], 86400), "채점 시간")

    proof = trial["replacement"]
    _check(proof, student_sessions_denied=40, foreign_source_denials=40, source_downloads=80,
           ide_tokens_denied=20, exports=["latest", "best"], resubmission_score=60, previous_best=100,
           replacement_backup_receipts=81, separate_physical_host=False, original_and_restored_match=True,
           instructor_session_denied=True, blocked_bad_digest=True, protected_setup=True,
           direct_launch_denied=True, report_checked=True, restored_stopped=True, after_deadline=True,
           separate_database=True)
    original = proof["original"]
    _check(original, students=40, receipts=80, published=80, archives=80)
    _require(type(original["source_bytes"]) is int and original["source_bytes"] > 0
             and re.fullmatch(r"[a-f0-9]{64}", original["sha256"]), "원본 제출물")


def validate(trial, edition, archive_sha256, image):
    """Validate the inner summary against independently verified inputs."""
    _require(__debug__, "Python 최적화 모드 사용 불가")
    try:
        _validate(trial, edition, archive_sha256, image)
    except (KeyError, TypeError, IndexError):
        raise ValueError("모의 수업 기록이 누락되었거나 형식이 올바르지 않습니다.") from None


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#192b41;font:16px/1.6 system-ui,sans-serif;
word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:980px;margin:auto;padding:32px 24px}
header,.metrics{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px}
header{justify-content:space-between;font-weight:650;color:#304c6c}
header strong{font-size:20px;color:#1049ac}header span{font-size:14px}
h1{margin:32px 0 6px;font-size:clamp(26px,4vw,36px);line-height:1.3;letter-spacing:-.04em}
h2{font-size:19px;letter-spacing:-.02em;margin:0 0 12px}p{margin:0;color:#42566e}
section,aside{margin-top:18px;padding:22px 24px;border:1px solid #d7e0ed;border-radius:14px;background:white;
break-inside:avoid}
.metrics{background:#123960;color:white;border:0;gap:16px}
.metrics div{flex:1 1 158px;font-size:14px;color:#d3e6fa}
.metrics b{display:block;font-size:26px;color:white;line-height:1.4}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}dl{margin:0}
dl div{display:flex;justify-content:space-between;gap:8px;padding:9px 0;border-top:1px solid #e1e8ef}
dd{margin:0;text-align:right;font-weight:650;color:#006954}section p,footer{font-size:14px;margin-top:12px}
aside{border-left:5px solid #bd6700;background:#fffbef}ol{padding-left:22px;margin:0}li+li{margin-top:6px}
footer{color:#42566e}footer span{display:inline-block;margin-right:18px}
@media(max-width:760px){.grid{grid-template-columns:1fr}main{padding:20px 14px}
section,aside{padding:16px}.metrics div{flex-basis:calc(50% - 8px)}.metrics b{font-size:22px}}
@media print{@page{margin:12mm}body{background:white;font-size:11pt}main{padding:0}
.metrics{background:white;border:1px solid #d7e0ed}.metrics b,.metrics div{color:#192b41}
h1{margin-top:14px}section,aside{padding:12px 14px;margin-top:12px}}
"""


def render(result) -> bytes:
    """Render only verified numbers, fixed labels and shortened artifact fingerprints."""
    try:
        trial, edition = result["trial"], result["edition"]
        archive, kit = result["archive_sha256"], result["kit_sha256"]
        _check(result, production_approved=False, scratch_removed=True, passed=True)
        _require(re.fullmatch(r"[a-f0-9]{64}", kit), "시험 키트")
        validate(trial, edition, archive, trial["image"])
    except (KeyError, TypeError, IndexError):
        raise ValueError("모의 수업 결과 형식이 올바르지 않습니다.") from None

    proof = trial["replacement"]
    extra = " Google 계정 로그인과 수업 연결도 확인하세요." if edition == "google" else ""
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>모의 수업 점검 결과 · Autograde</title><style>{_STYLE}</style></head>
<body><main>
<header><strong>Autograde</strong><span>{_EDITIONS[edition]} · {_PLATFORMS[trial['platform']]} · 관리자용</span></header>
<h1>모의 수업과 복구 점검을 통과했습니다</h1>
<p>가상 학생 {trial['students']}명이 웹과 IDE 경로로 두 차례 제출했습니다. 실제 실습실 운영 승인은 아직 남아 있습니다.</p>
<section class="metrics" aria-label="핵심 결과">
<div>웹 · IDE 참여<b>{trial['web']}명 · {trial['ide']}명</b></div>
<div>접수 후 결과 공개<b>{trial['published']} / {trial['submissions']}건</b></div>
<div>마감 후 접수 내역 확인<b>{trial['receipt_lookups']}건</b></div>
<div>복원 후 원본 대조<b>{proof['source_downloads']}건 일치</b></div>
</section>
<div class="grid">
<section><h2>제출과 채점</h2><dl>
<div><dt>첫 제출 접수</dt><dd>{trial['first']['receipt_seconds']['p95']:.3f}초</dd></div>
<div><dt>마감 직전 재제출 접수</dt><dd>{trial['second']['receipt_seconds']['p95']:.3f}초</dd></div>
<div><dt>첫 제출 접수부터 결과 공개까지</dt><dd>{trial['timing']['receipt_to_publication_seconds']['p95']:.3f}초</dd></div>
</dl><p>각 시간은 40건 중 95%가 처리된 시점입니다. 재시작 때 남은 {trial['unpublished_on_restart']}건도 모두 공개됐습니다.</p></section>
<section><h2>복구와 접근 권한</h2><dl>
<div><dt>이전 학생 세션 차단</dt><dd>{proof['student_sessions_denied']}명</dd></div>
<div><dt>다른 학생 코드 접근 차단</dt><dd>{proof['foreign_source_denials']}건</dd></div>
<div><dt>복구 후 재제출 · 이전 최고점</dt><dd>{proof['resubmission_score']}점 · {proof['previous_best']}점</dd></div>
</dl><p>같은 장비의 별도 데이터베이스에 복원했습니다. 추가 제출 1건을 포함해 {proof['replacement_backup_receipts']}건을 다시 백업했습니다.</p></section>
</div>
<aside><h2>운영 승인 전 확인할 사항</h2><ol>
<li>학교 네트워크에서 실제 학생용 PC로 로그인하고 과제 수령부터 결과 조회까지 확인하세요.{extra}</li>
<li>별도 장비에서 모의 수업 백업을 복원하고 제출물과 점수, 접근 권한을 대조하세요.</li>
<li>담당자가 두 결과를 검토해 승인한 뒤 실제 수업을 시작하세요.</li>
</ol></aside>
<footer><span>시험용 임시 파일 정리 완료</span><span>설치본 SHA-256 앞 12자리 {archive[:12]}</span><span>시험 키트 {kit[:12]}</span></footer>
</main></body></html>""".encode("utf-8")
