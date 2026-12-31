"""Offline Korean summary for validated R10.49.54 field rehearsals."""

import base64
import hashlib


_EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
_CPUS = {"ubuntu-arm64": "ARM64", "ubuntu-amd64": "x86-64"}
_STYLE = """
:root{color-scheme:light;--ink:#16273e;--muted:#475d73;--bg:#fff;--soft:#f2f6fb;--line:#d8e1ed;--accent:#1458c7;--warning:#ae3717}
@media screen and (prefers-color-scheme:dark){
:root{color-scheme:dark;--ink:#ecf1fa;--muted:#bdcce2;--bg:#121b29;--soft:#1a293e;--line:#364962;--accent:#94c0ff;--warning:#ffac97}}
*{box-sizing:border-box}
body{margin:auto;width:min(920px,92%);background:var(--bg);color:var(--ink);word-break:keep-all;overflow-wrap:anywhere;
font:16px/1.6 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;font-variant-numeric:tabular-nums}
header,.brand,.title{display:flex;align-items:center;gap:8px 14px;justify-content:space-between;flex-wrap:wrap}
header{padding:18px 0;border-bottom:1px solid var(--line);color:var(--muted);font-size:.9em}
.brand{color:var(--ink);font-weight:780;font-size:1.42em;letter-spacing:-.03em;gap:11px}
.brand:before{content:'A';display:grid;place-items:center;background:var(--accent);color:var(--bg);width:1.7em;height:1.7em;border-radius:.4em}
h1,h2,p,dl,dd,ul{margin:0}
.title{margin:1.6em 0 .45em}
h1,h2{line-height:1.35;letter-spacing:-.035em}
h1{font-size:clamp(26px,4vw,34px)}
h2{font-size:1.3em;margin:1.3em 0 .55em}
.title strong{color:var(--accent);border:1px solid;border-radius:6px;padding:.2em .7em;font-size:.93em}
p,dt,td,li{color:var(--muted)}
dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1em;margin-top:1.2em;
padding:1em 1.3em;border-left:4px solid var(--accent);background:var(--soft)}
dt{font-size:.9em}
dd{font-size:1.45em;font-weight:740}
table{border-collapse:collapse;width:100%;text-align:left;border-top:2px solid var(--ink)}
th,td{vertical-align:top;padding:.65em 0;border-bottom:1px solid var(--line)}
th{width:9em;padding-right:1em}
ul{list-style:none;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.85em 2em}
li{position:relative;padding-left:1.55em}
li:before{content:'';position:absolute;top:.35em;left:0;width:.8em;height:.8em;border:1.5px solid var(--muted);border-radius:2px}
li strong{display:block;color:var(--ink)}
footer{margin:1.6em 0 2em;padding-top:1em;border-top:1px solid var(--line);color:var(--warning);font-weight:650}
@media screen and (max-width:640px){
body{width:90%}header,.title{align-items:flex-start;flex-direction:column}
dl{gap:.65em;padding:.85em}dd{font-size:1.18em}dt{font-size:.83em}
th{width:6.7em;padding-right:.7em}ul{grid-template-columns:1fr}}
@page{size:A4;margin:14mm}
@media print{
body{width:100%;font-size:10.5pt;line-height:1.45}
header{padding:0 0 8pt}.brand:before{display:none}
.title{margin:14pt 0 4pt}h1{font-size:19pt}h2{margin:12pt 0 6pt}
dl{margin-top:9pt;padding:7pt 12pt;border-block:1px solid var(--line)}
th,td{padding-block:6pt}ul{gap:7pt 16pt}footer{margin:12pt 0 0;padding-top:8pt}
tr,li,dl,footer{break-inside:avoid}}
"""


def render(data: dict) -> bytes:
    """Render only after check_fit_release.linux_install verified the complete field receipt."""
    edition, target = data.get("edition"), data.get("target")
    # Keep this view specific to the verified synthetic exercise. Never embed arbitrary
    # receipt fields, including hashes, paths, account identifiers or diagnostics.
    if ("tcg" in data or data.get("ok") is not True or data.get("synthetic") is not True
            or data.get("production_approved") is not False or data.get("external_google_account_tested") is not False
            or data.get("release") != "R10.49.54" or edition not in _EDITIONS or target not in _CPUS
            or data.get("google_local_check") is not (edition == "google")
            or (target == "ubuntu-amd64") != ("grader" in data)
            or data.get("portal_and_api_history") != [60, 100, 60] or data.get("previous_best") != 100
            or data.get("restored_course_count") != 1):
        raise ValueError("현장 수업 점검 결과를 확인해 주세요.")
    google_row = ""
    google_action = "표준판은 연동 대상에서 제외합니다. 연동판을 도입할 때 별도로 점검하세요."
    if edition == "google":
        google_row = "<tr><th scope=\"row\">Google 연동</th><td>서버 내부 설정을 점검했습니다. 실제 계정으로 로그인하지 않았습니다.</td></tr>"
        google_action = "전용 시험 계정으로 로그인하고 수업 명단과 계정이 정확히 연결되는지 확인하세요."
    grader = "x86-64 채점기 이미지도 확인했습니다." if target == "ubuntu-amd64" else ""
    css_hash = base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{css_hash}'">
<title>수업 준비 점검 결과 · {_EDITIONS[edition]} · {_CPUS[target]} · Autograde</title>
<style>{_STYLE}</style>
</head>
<body>
<header><span class="brand">Autograde</span><span>R10.49.54 · {_EDITIONS[edition]} · Ubuntu 24.04 · {_CPUS[target]}</span></header>
<main>
<div class="title"><h1>수업 준비 점검 결과</h1><strong>자동 점검 통과</strong></div>
<p>이 서버에서 가상 학생과 시험용 수업으로 설치부터 제출, 백업, 복원까지 확인했습니다.</p>
<dl>
<div><dt>최신 점수</dt><dd>60점</dd></div>
<div><dt>이전 최고점</dt><dd>100점</dd></div>
<div><dt>복원한 수업</dt><dd>1개</dd></div>
</dl>
<section aria-labelledby="verified">
<h2 id="verified">서버에서 확인한 항목</h2>
<table aria-labelledby="verified"><tbody>
<tr><th scope="row">설치와 기동</th><td>신규 설치와 재설치 후 모두 수업 준비 상태에 도달했습니다. {grader}</td></tr>
<tr><th scope="row">로그인과 권한</th><td>교수자 다중 인증(MFA)으로 로그인하고 운영 화면의 접근 제한을 확인했습니다.</td></tr>
<tr><th scope="row">제출과 점수</th><td>세 번 제출한 점수가 포털과 API에서 모두 60점 → 100점 → 60점 순으로 표시됐습니다.</td></tr>
<tr><th scope="row">수업과 복원</th><td>점수 CSV와 제출물 ZIP을 확인했습니다. 백업에서 수업과 제출 이력을 복원한 뒤 이전 IDE 세션의 접속이 차단됐습니다.</td></tr>
<tr><th scope="row">메뉴와 이동</th><td>수업 메뉴와 학생의 돌아가기 경로, 성적 필터 유지 여부를 확인했습니다.</td></tr>
<tr><th scope="row">HTTPS 접속</th><td>설치 후와 복원 후에 서버 내부에서 교수자·학생 포털과 채점 API의 HTTPS 응답을 확인했습니다.</td></tr>
{google_row}
</tbody></table>
</section>
<section aria-labelledby="pending">
<h2 id="pending">수업 전 현장에서 별도로 확인할 항목</h2>
<ul>
<li><strong>교내망</strong>학생 좌석에서 기관 주소로 접속해 인증서 경고 없이 포털과 API가 열리는지 확인하세요.</li>
<li><strong>브라우저</strong>수업에 쓸 브라우저에서 교수자와 학생의 메뉴를 열고 과제와 점수 화면을 확인하세요.</li>
<li><strong>실기기와 IDE</strong>실습실 PC에서 과제를 받아 제출한 뒤 좌석을 바꿔도 이전 학생의 자료가 남지 않는지 확인하세요.</li>
<li><strong>Google 실계정</strong>{google_action}</li>
</ul>
</section>
</main>
<footer>운영·판매 승인 전입니다. 현장 점검 결과를 검토한 뒤 별도 승인 절차를 진행하세요.</footer>
</body>
</html>
""".encode("utf-8")
