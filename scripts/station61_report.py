"""Static, local-only Korean handoff for an already verified .61 classroom receipt."""

from base64 import b64encode
from hashlib import sha256


_REJECTIONS = (
    "bad_archive_digest", "later_file", "record_reuse", "bad_record_digest",
    "changed_closures", "wrong_confirmation", "second_restore",
)

_EDITION = {"standard": "표준판", "google": "Google 연동판"}
_ARCH = {"ubuntu-arm64": "ARM64", "ubuntu-amd64": "x86-64"}


def _labels(receipt):
    """Map trusted labels after the caller verifies the full contract."""
    try:
        edition, target = receipt["edition"], receipt["target"]
        proof = receipt["detached"]
        verified = (
            receipt["release"] == "R10.49.61" and receipt["ok"] is True and receipt["synthetic"] is True
            and receipt["platform"] == "linux" and receipt["loopback"] is True and "tcg" not in receipt
            and receipt["production_approved"] is False and receipt["external_google_account_tested"] is False
            and receipt["google_local_check"] is (edition == "google")
            and receipt["installed"] is True and receipt["restored"] is True
            and receipt["original_installation_isolated"] is True and receipt["replacement_backup_verified"] is True
            and receipt["previous_ide_session_revoked"] is True and receipt["ide_files_verified_after_reopening"] is True
            and receipt["student_pdf_and_download_history"] is True and receipt["csv_zip_verified"] is True
            and receipt["mfa_login"] is True and receipt["clean_stops"] == 2
            and receipt["portal_and_api_history"] == [60, 100, 60] and receipt["previous_best"] == 100
            and receipt["student_latest_and_previous_best"] == [60, 100]
            and proof["original_unreadable_during_recovery"] is True and proof["rehearse_passed"] is True
            and proof["proof_and_closure_hashes_checked"] is True and proof["latest_data_compared"] is False
            and proof["synthetic_confirmation"] is True and proof["access_review_required"] is True
            and proof["rejected"] == list(_REJECTIONS)
        )
        if verified:
            return _EDITION[edition], _ARCH[target]
    except (KeyError, TypeError):
        pass
    raise ValueError("복원·재제출 결과와 설치판을 확인하세요.")


_STYLE = """
:root{color-scheme:light;--bg:#fff;--ink:#18283e;--muted:#445b73;--line:#d4deea;--soft:#f1f6fe;
--accent:#1656bd;--pass:#086546;--box:#e7f6ef}
@media screen and (prefers-color-scheme:dark){
:root{color-scheme:dark;--bg:#111b2b;--ink:#eef4fe;--muted:#b7c8dc;--line:#374b65;--soft:#1a2b44;
--accent:#98c1ff;--pass:#93e6bb;--box:#17392f}}
*{box-sizing:border-box}
body{margin:0 auto;width:min(60rem,100% - 2rem);color:var(--ink);background:var(--bg);
font:1rem/1.6 system-ui,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
header,.heading,.brand,.badge{display:flex;align-items:center;flex-wrap:wrap;gap:.5rem 1rem}
header,.heading{justify-content:space-between}
header,footer{color:var(--muted);font-size:.9rem;padding:1.25rem 0}
header{border-bottom:1px solid var(--line)}
.brand{gap:.625rem;font-size:1.25rem;font-weight:750;letter-spacing:-.03em;color:var(--ink)}
.brand i{font-style:normal;text-align:center;color:var(--bg);background:var(--accent);
border-radius:.45rem;width:1.7em;line-height:1.7}
h1,h2,p,dl,dd,ol,ul{margin:0;padding:0}
h1,h2{letter-spacing:-.035em;line-height:1.35}
h1{font-size:1.75rem}h2{font-size:1.18rem}
.heading{margin:1.75rem 0 .5rem}
.badge{font-size:.94rem;gap:.4rem;background:var(--box);color:var(--pass);padding:.375rem .75rem;border-radius:2rem}
p,li,dt,dd{color:var(--muted)}
.scores{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));background:var(--soft);
border-left:.25rem solid var(--accent);margin:1.25rem 0 1.75rem;padding:1.125rem 0}
.scores div{padding:0 1.5rem}
.scores div+div{border-left:1px solid var(--line)}
.scores dt{font-size:.94rem}
.scores dd{color:var(--ink);font-size:1.65rem;font-weight:740;line-height:1.35;margin-top:.25rem}
.scores div:last-child dd,.scores div:last-child dt,.steps li::marker{color:var(--accent);font-weight:750}
.details{display:grid;grid-template-columns:1fr 1fr;gap:1.5rem 2rem}
@supports(grid-template-rows:subgrid){
.details section,.details dl{display:grid;grid-template-rows:subgrid;row-gap:0}
.details section{grid-row:span 4}.details dl{grid-row:span 3}}
.details h2{border-bottom:2px solid var(--ink);padding-bottom:.75rem}
.details dl>div{display:grid;grid-template-columns:5.5rem 1fr;gap:.25rem .5rem;
padding:.875rem 0;border-bottom:1px solid var(--line)}
.details dt{color:var(--ink);font-weight:650}
.next{margin:1.75rem 0 1.25rem}
.steps{margin-top:.625rem;padding-left:1.625rem}
.steps li{padding-left:.25rem;margin:.375rem 0}
.steps b{color:var(--ink);margin-right:.25rem}
footer{border-top:1px solid var(--line)}
@media screen and (max-width:48rem){.details{grid-template-columns:1fr}.scores div{padding:0 1rem}}
@media screen and (max-width:36rem){
header{align-items:flex-start;flex-direction:column;padding:.875rem 0}
h1{font-size:1.5rem}
.scores{grid-template-columns:1fr;padding:.25rem 1rem}
.scores div{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.25rem .5rem;padding:.65rem 0}
.scores div+div{border-left:none;border-top:1px solid var(--line)}
.scores dd{font-size:1.25rem;margin:0}.details dl>div{grid-template-columns:1fr;padding:.625rem 0}}
@page{size:A4;margin:14mm}
@media print{
:root{font-size:10.5pt;--ink:#000;--muted:#222;--pass:#000;--accent:#000;--line:#888}
body{width:100%}header,footer{padding:.75rem 0}.brand i{display:none}.badge{border:1px solid}
.scores{border:1px solid;margin:1rem 0 1.25rem}.scores div{padding:0 1rem}
.details{gap:1.25rem}.details dl>div{grid-template-columns:4.8rem 1fr;padding:.6rem 0}
section,dl,li,footer{break-inside:avoid}.heading,.next{margin-top:1.25rem}}
"""


def render(receipt: dict) -> bytes:
    """Return a printable report without interpolating raw fields."""
    edition, cpu = _labels(receipt)
    login = ("Google 연동은 로컬 설정만 확인했습니다. 시험용 Google 계정으로 로그인과 수강 명단 연결을 확인하세요."
             if receipt["edition"] == "google" else
             "학생과 교수자의 시험 계정으로 로그인하고 담당 분반의 자료만 보이는지 확인하세요.")
    policy = b64encode(sha256(_STYLE.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{policy}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>모의 수업 점검 결과 · {edition} · {cpu} | Autograde</title>
<style>{_STYLE}</style></head>
<body>
<header><span class="brand"><i aria-hidden="true">A</i>Autograde</span>
<span>R10.49.61 · {edition} · Ubuntu 24.04 {cpu}</span></header>
<main>
<div class="heading"><h1>모의 수업 점검 결과</h1>
<strong class="badge"><span aria-hidden="true">✓</span>복원·재제출 통과</strong></div>
<p>두 번째 제출 후 수업을 백업했습니다. 원본에 접근할 수 없는 상태에서 새로 설치한 서버에 복원하고 다시 제출했습니다.</p>
<dl class="scores" aria-label="모의 제출 순서와 점수">
<div><dt>첫 제출</dt><dd>60점</dd></div>
<div><dt>재제출 · 이전 최고점</dt><dd>100점</dd></div>
<div><dt>복원 후 제출 · 최신 점수</dt><dd>60점</dd></div>
</dl>
<div class="details">
<section><h2>복원 후 확인한 내용</h2><dl>
<div><dt>계정</dt><dd>교수자 다중 인증이 유지됐고 이전 IDE 세션은 차단됐습니다.</dd></div>
<div><dt>실습 자료</dt><dd>IDE 저장본과 승인 확장, 학생별 PDF와 다운로드 이력을 확인했습니다.</dd></div>
<div><dt>제출 결과</dt><dd>포털과 API의 점수 이력이 같았습니다. 성적표와 제출 파일도 검증했습니다.</dd></div>
</dl></section>
<section><h2>거부한 요청 7건</h2><dl>
<div><dt>기록 발급</dt><dd>백업 지문 불일치, 백업 후 파일 추가, 기존 기록 경로 재사용</dd></div>
<div><dt>복원 연습</dt><dd>기록 지문 불일치, 수업 보관·삭제 대장 변경</dd></div>
<div><dt>복원 실행</dt><dd>다른 백업 ID로 승인 시도, 이미 복원한 위치에 중복 복원</dd></div>
</dl></section>
</div>
<section class="next"><h2>실제 수업 전에 직접 확인할 일</h2>
<ol class="steps">
<li><b>접속과 권한</b> 실습실에서 포털 주소와 인증서를 점검하세요. {login}</li>
<li><b>좌석 교대</b> IDE 종료 후 다른 계정으로 접속해 이전 답안이나 로그인 정보가 남지 않는지 확인하세요.</li>
<li><b>장비 교체</b> 다른 장비에서 복원한 뒤 마지막 제출과 권한 변경, 파기 이력을 별도 대장과 대조하세요.</li>
</ol></section>
</main>
<footer>모의 자료로 승인 절차를 시험했습니다. 복원 시 최신 원본을 대조하지 않았습니다. 담당자의 운영 승인은 별도입니다.</footer>
</body></html>
""".encode("utf-8")
