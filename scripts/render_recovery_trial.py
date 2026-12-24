"""Offline, one-page Korean summary of a completed synthetic recovery trial."""
from __future__ import annotations

import math
import re
from string import Template


_FIELDS = frozenset({
    "schema", "release", "mode", "synthetic", "production_approved", "passed",
    "kit_sha256", "source_seconds", "recovery_seconds", "checks",
})
_BOTH = frozenset({
    "separate_host", "source", "tls", "mfa", "integrity", "repeat",
    "session", "draft", "history", "semester", "material", "logout",
})
_CHECKS = {"latest": _BOTH | {"rotation", "withdrawal"}, "ledger": _BOTH | {"review"}}
_ERROR = "모의 수업의 원본 준비와 복원 시험이 모두 완료된 기록을 확인하세요."


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError(_ERROR)


def _duration(value: object) -> str:
    _require(type(value) in (int, float) and value > 0)
    try:
        _require(math.isfinite(value))
    except OverflowError:
        raise ValueError(_ERROR) from None
    if value < 0.1:
        return "0.1초 미만"
    return (f"{value:,.1f}" if value < 1_000_000 else f"{value:.4g}") + "초"


def render(report: dict) -> str:
    """Reject partial, cross-mode or production records. Never echo extra fields."""
    _require(type(report) is dict and report.keys() == _FIELDS)
    _require(all(type(report[k]) is str for k in ("schema", "release", "mode", "kit_sha256")))
    _require(report["schema"] == "autograde.recovery-trial.v1" and report["release"] == "R10.11"
             and report["synthetic"] is True and report["production_approved"] is False
             and report["passed"] is True and re.fullmatch("[0-9a-f]{64}", report["kit_sha256"]) is not None)
    mode, checks = report["mode"], report["checks"]
    _require(mode in _CHECKS and type(checks) is list and len(checks) == len(_CHECKS[mode])
             and all(type(item) is str for item in checks) and set(checks) == _CHECKS[mode])
    # Only a validated digest, formatted numbers and fixed copy reach the page.
    return _PAGE.substitute(
        release=report["release"], kit=report["kit_sha256"], count=len(checks),
        source=_duration(report["source_seconds"]), recovery=_duration(report["recovery_seconds"]),
        mode="최신 자료 대조" if mode == "latest" else "파기 대장 대조",
        assessment=_LATEST if mode == "latest" else _LEDGER,
    )


_LATEST = """<aside aria-labelledby="scope">
<h2 id="scope">최신 자료 대조</h2>
<p>원본 서버의 최신 사본과 대조했습니다. 좌석 인증 정보가 교체되기 전의 백업과
공개를 철회한 강의자료가 여전히 공개된 백업은 복원을 차단했습니다.</p>
</aside>"""

_LEDGER = """<aside class="review" aria-labelledby="scope">
<h2 id="scope">파기 대장 대조 · 권한 확인은 모의 승인</h2>
<p>승인이 없거나 승인 값이 맞지 않으면 복원을 차단했습니다.
파기 대장만으로는 회수된 접근 권한이나 공개를 철회한 자료를 확인할 수 없습니다.
실제 복원 전에는 담당자가 최신 권한과 자료 공개 상태를 별도 기록과 대조해야 합니다.</p>
</aside>"""

_PAGE = Template("""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Python 모의 수업 복원 결과 · $mode · Autograde</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:light dark;--page:#f5f7fb;--paper:#fff;--ink:#152339;--muted:#4c6079;--rule:#d6dfeb;
--accent:#174eb6;--info:#eaf1ff;--pass:#00664d;--pale:#dbf5eb;--warn:#864000;--caution:#fff2de}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{background:var(--paper);border-bottom:1px solid var(--rule)}
header>div,main{max-width:988px;padding-inline:28px;margin:auto}
header>div,.row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px 16px;font-size:14px}
header>div{padding-block:15px;color:var(--muted)}
header b{font-size:19px;letter-spacing:-.5px;color:var(--ink)}
header b span{display:inline-block;background:#174eb6;color:#fff;border-radius:7px;padding:4px 5px;
font:bold 17px monospace;vertical-align:2px;margin-right:9px}
main{padding-block:28px}
h1,h2,p,ol,dl,dd{margin:0}
h1,h2{line-height:1.35;letter-spacing:-.04em;text-wrap:balance}
h1{font-size:clamp(25px,3.8vw,34px);margin-block:10px 6px}
h2{font-size:20px;margin-bottom:10px}
p,dd,footer{color:var(--muted)}
.row{color:var(--accent);font-weight:700}
.row span{color:var(--pass);background:var(--pale);padding:4px 10px;border-radius:6px}
.panel{margin-block:22px;background:var(--paper);border:1px solid var(--rule);border-radius:12px;padding:18px 22px}
ol,.pair,.times{display:grid;grid-template-columns:1fr 1fr;gap:24px}
ol{grid-template-columns:repeat(3,1fr);list-style:none;padding:0;margin:14px 0;gap:0}
li{color:var(--muted);font-size:14px}
li+li{padding-left:24px;border-left:1px solid var(--rule)}
li b{display:block;font-size:28px;color:var(--ink);line-height:1.4}
li:last-child b{color:var(--accent)}
.panel p{padding-top:12px;border-top:1px solid var(--rule)}
.panel strong{color:var(--ink)}
dt{font-weight:700}
dd{font-size:15px}
dd+dt{margin-top:10px}
aside{margin-block:22px;padding:16px 20px;border-left:4px solid var(--accent);background:var(--info)}
aside h2{color:var(--accent);font-size:18px;margin-bottom:6px}
aside p{color:var(--ink);font-size:15px}
.review{--accent:var(--warn);--info:var(--caution)}
.times>div{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:2px 8px}
.times dt,.note,footer{font-size:14px;color:var(--muted)}
.times dd{font-weight:700;font-size:21px;color:var(--ink)}
.note{margin-top:6px}footer{border-top:1px solid var(--rule);padding-top:14px;margin-top:20px}
code{display:block;word-break:break-all;font-size:13px}
@media screen and (prefers-color-scheme:dark){
:root{--page:#101925;--paper:#182538;--ink:#eff4ff;--muted:#bdcde2;--rule:#3a4c62;--accent:#a6c8ff;
--info:#1c304f;--pass:#93eed0;--pale:#123e35;--warn:#ffd39c;--caution:#392a1c}
}
@media screen and (max-width:680px){
header>div,main{padding-inline:16px}header>div{padding-block:10px}header b{font-size:17px}
main{padding-block:18px}.pair,.times{grid-template-columns:1fr}.pair{gap:20px}.times{gap:4px}
.panel,aside{padding:14px 16px;margin-block:18px}h2{font-size:19px}
li+li{padding-left:12px}li b{font-size:23px}
}
@media screen and (max-width:500px){
ol{grid-template-columns:1fr;gap:5px}li,li+li{border:0;padding:0;display:flex;align-items:center;justify-content:space-between}
}
@page{size:A4;margin:13mm}
@media print{
:root{color-scheme:light;--page:white;--rule:#808080;--muted:#313a46;--ink:black;--accent:black}
header>div,main{padding-inline:0}header>div{padding-block:6px}main{padding-block:13px}
body,dd,aside p{font-size:13px}h1{font-size:24px}h2,aside h2{font-size:17px;margin-bottom:6px}
.row,li,.times dt,.note,footer{font-size:12px}li b,.times dd{font-size:19px}
.panel,aside{margin-block:15px;padding:10px 14px;break-inside:avoid}
ol{margin:8px 0}.panel p{padding-top:7px}footer{margin-top:12px;padding-top:8px}code{font-size:11px}
header b span{color:black}
}
</style>
</head>
<body>
<header><div><b><span aria-hidden="true">&gt;_</span>Autograde</b>기관 평가판 · $release</div></header>
<main>
<div class="row">Python 모의 수업 · 복원 시험<span>${count}개 항목 통과</span></div>
<h1>교체 서버에서 재제출까지 확인했습니다</h1>
<p>원본 서버에서 준비한 모의 수업을 별도 서버에 복원했습니다. 학생이 다시 제출한 뒤에도 이전 최고점이 유지됐습니다.</p>
<section class="panel">
<h2>학생의 제출 이력</h2>
<ol role="list">
<li>복원 전 · 첫 제출 <b>60점</b></li>
<li>복원 전 · 재제출 <b>100점</b></li>
<li>복원 후 · 재제출 <b>60점</b></li>
</ol>
<p>학기 정산에서 <strong>최신 제출 60점</strong>과 <strong>최고점 100점</strong>을 각각 선택해
성적표 CSV와 제출물 ZIP의 원본 코드를 대조했습니다.</p>
</section>
<div class="pair">
<section><h2>교수자 확인 사항</h2>
<dl><dt>과제 초안과 미리보기</dt><dd>60점과 40점으로 배점한 테스트 두 개를 확인하고 교수자 화면과 학생 미리보기의 공개 범위를 대조했습니다.</dd>
<dt>강의자료</dt><dd>Git에 보관한 강의 파일이 복원 후에도 원본과 일치했습니다.</dd></dl></section>
<section><h2>전산 담당자 확인 사항</h2>
<dl><dt>백업과 접속 권한</dt><dd>검사값이 다른 백업과 중복 복원을 차단했습니다.
다중 인증(MFA) 로그인과 로그아웃을 확인했고 이전 IDE 토큰은 거부됐습니다.</dd>
<dt>서버 연결</dt><dd>같은 설치 경로에 새 인증서를 적용하고 내부 연결과 HTTPS 루프백으로 경로 8개를 확인했습니다.</dd></dl></section>
</div>
$assessment
<section><h2>서버별 시험 시간</h2>
<dl class="times"><div><dt>원본 서버 준비</dt><dd>$source</dd></div>
<div><dt>교체 서버 복원·검증</dt><dd>$recovery</dd></div></dl>
<p class="note">각 서버에 프로그램을 설치할 때부터 측정했습니다. 이미지·캐시 준비, 파일 전송과 담당자 승인 시간은 제외했습니다.</p>
</section>
<footer><p>모의 학생으로 진행한 시험입니다. 실제 학교의 운영 승인과 교내망 접속 확인은 별도로 진행해야 합니다.</p>
기관 설치 파일 SHA-256<code>$kit</code></footer>
</main>
</body></html>
""")
