"""Build a standalone instructor tour from five visually reviewed, synthetic Chrome screenshots."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import stat
import struct

# Order belongs to the review digest. Never pick up other evidence (especially receipt screens).
SCREENS = ("faculty/editor-1366.png", "faculty/review-1366.png", "faculty/readiness.png",
           "custom-60.png", "custom-100.png")
REVIEWED = "2b50f7239377cec3d1eec184a5216fbb96fb976535b3e0467d4c0a0240388a0e"
STUDIO_REVIEWED = "418697a84e71b0cff40a251e98bfa14f46f292a7d04f4efd8d75a7b6a7092772"
CLASS_SCREENS = ("trial-1366.png", "second-published.png", "scores.png", "comparison-1366.png", "class-1366.png")
CLASS_VERSION = "10.49.0"
CLASS_PREVIOUS = "55988500b4da2697e04be99c0f721c92639dd631299c8cd3dd39639f20ce782c"
CLASS_REVIEWED = "342bf98d4231d8b09dcc0eb5f1f7cab396954cc6b8f98fa17d74c13fddbac118"
CLASS_10492_REVIEWED = "c59b8d8a6a4e55e8744e13c4b97f1cbfd5272faf04bb9847301f851546be16ba"
CLASS_1048_REVIEWED = "f736f17ff01abdbaf2f832e1b1e3c2010489f2d142a0ed3387105d5b02944f1c"
CLASS_TRIAL = {
    "release": "R" + CLASS_VERSION, "synthetic": True, "local": True, "passed": True,
    "production_approved": False, "reentry_during_grading": True,
    "application_sha256": "ea83a11c4f10c1fc6962c6237797398f94074af31e73d306f1dfc38d9a9a3d67",
    "scores": [60, 100, 60], "distinct_submissions": 3, "peer_scores": [60, 100],
    "class_submitted": 2, "class_missing": 1, "cohort_submissions": 5, "compared_cases": 5,
    "all_students_csv_and_sources": True, "exports": ["latest", "best"],
}

CLASS_10492_TRIAL = dict(
    CLASS_TRIAL, release="R10.49.2", verified_exit_bundle=True, pending_export_blocked=True,
    temporary_directories_removed=True, recovery_with_fresh_profiles=True,
    application_sha256="82db94f8e4ee2bf45cd28457e9452eb57c549510f361e8d0dfff35a17280f672",
    guide_sha256="3d043a3f5698461e1e82993aa9cfa0e60712fc394d32dcad259db85fa6dd1fa1",
)


def _check_trial(root, fingerprint):
    # The approval digest covers only the five images. Separately require the
    # matching local run, even when an operator reviews a new set of captures.
    path = root.absolute() / "trial.json"
    expected = CLASS_10492_TRIAL if fingerprint == CLASS_10492_REVIEWED else CLASS_TRIAL
    if fingerprint == CLASS_1048_REVIEWED:
        expected = dict(CLASS_TRIAL, release="R10.48.0",
                        application_sha256="f500a87912f33296afcca79be431e525ed522528e6d67ff2860c74fea8de36e0")
    version = expected["release"].removeprefix("R")
    error = "Use the original synthetic Mac " + version + " trial.json and screenshots."
    if (fingerprint == CLASS_PREVIOUS or not path.is_file() or path.resolve(strict=True) != path
            or path.stat().st_nlink != 1 or not 0 < path.stat().st_size <= 32768):
        raise ValueError(error)
    report = json.loads(path.read_bytes())
    if not isinstance(report, dict) or any(
            json.dumps(report.get(k)) != json.dumps(value) for k, value in expected.items()):
        raise ValueError(error)
    return version


def _screens(root: Path, names=SCREENS):
    root = root.absolute()
    images = []
    digest = sha256()
    for name in names:
        path = root / name
        if path.resolve(strict=True) != path:
            raise ValueError("Use the original reviewed screenshots without links.")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 45 <= info.st_size <= 2**21:
            raise ValueError("Expected small regular PNG files.")
        data = path.read_bytes()
        width, height = struct.unpack(">II", data[16:24])
        if (not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") or not data.endswith(b"IEND\xaeB\x60\x82")
                or not 480 <= width <= 2600 or not 120 <= height <= 2000):
            raise ValueError("Unexpected screenshot format.")
        digest.update(name.encode() + b"\0" + sha256(data).digest())
        images.append(data)
    return digest.hexdigest(), images


def _approval(faculty_studio, mac_class):
    if faculty_studio and mac_class:
        raise ValueError("Choose one tour.")
    return CLASS_REVIEWED if mac_class else STUDIO_REVIEWED if faculty_studio else REVIEWED


def reviewed_tour(screens: Path, approved_sha256=None, *, faculty_studio=False, mac_class=False, practice=None):
    default = _approval(faculty_studio, mac_class)
    fingerprint, images = _screens(screens, CLASS_SCREENS if mac_class else SCREENS)
    if approved_sha256 is None:
        approved_sha256 = fingerprint if mac_class and fingerprint in (
            CLASS_1048_REVIEWED, CLASS_10492_REVIEWED) else default
    if fingerprint != approved_sha256:
        raise ValueError("Unapproved screenshots. Review all five for identifiers and teaching content before approval.")
    version = _check_trial(screens, fingerprint) if mac_class else None
    if practice is not None and version not in ("10.49.0", "10.49.2"):
        raise ValueError("코드 실행은 검증한 10.49.0 또는 10.49.2 모의 수업과 연결해 주세요.")
    page = _classroom_page(version, practice) if mac_class else _studio_page() if faculty_studio else PAGE
    for index, data in enumerate(images):
        tag = f"@@{index}@@"
        if page.count(tag) != 1:
            raise ValueError("Check the screenshot order.")
        page = page.replace(tag, "data:image/png;base64," + b64encode(data).decode("ascii"))
    for tag in ("style", "script"):
        code = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        page = page.replace(f"@@{tag}@@", "sha256-" + b64encode(sha256(code.encode()).digest()).decode("ascii"))
    if practice is not None:
        # The runtime JSON is inert and separate from the one CSP-pinned script.
        if page.count("@@lab@@") != 1:
            raise ValueError("Missing student practice area")
        page = page.replace("@@lab@@", practice["payload"])
    return page.encode(), fingerprint, version


def render(screens: Path, approved_sha256=None, *, faculty_studio=False, mac_class=False):
    return reviewed_tour(screens, approved_sha256, faculty_studio=faculty_studio, mac_class=mac_class)[0]


def build(screens: Path, output: Path, approved_sha256=None, *, faculty_studio=False, mac_class=False):
    output = output.absolute()
    if output.parent.resolve(strict=True) != output.parent or output.suffix.lower() != ".html":
        raise ValueError("Choose a new HTML file in an existing directory without links.")
    data, fingerprint, _ = reviewed_tour(screens, approved_sha256, faculty_studio=faculty_studio,
                                         mac_class=mac_class)
    with os.fdopen(os.open(output, os.O_EXCL | os.O_WRONLY | os.O_CREAT, 0o600), "wb") as out:
        out.write(data)
    return dict(sha256=sha256(data).hexdigest(), screens_sha256=fingerprint, bytes=len(data))


PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; base-uri 'none'; connect-src 'none'; form-action 'none'; style-src '@@style@@'; script-src '@@script@@'">
<title>Python 수업 3분 시연 · Autograde R10.35</title>
<style>
:root{--bg:#f4f6fa;--paper:#fff;--ink:#142541;--soft:#50617a;--edge:#d2dbe8;--blue:#174fc3;--on:white;--tint:#eaf1ff;}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#0f1829;--paper:#18263c;--ink:#edf3ff;--soft:#bfcee5;--edge:#394d6c;--blue:#abc9ff;--on:#11233d;--tint:#243b62;}}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{width:min(1180px,93%);margin:auto;padding:18px 0}
header,footer,.row,.pair{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header,footer,small,.sub{color:var(--soft);font-size:14px}
header b{font-size:25px;color:var(--ink);letter-spacing:-.06em}
header strong{font-size:15px;color:var(--ink);margin:0 auto 0 0}
nav{display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin:18px 0 24px}
button{font:inherit;color:var(--ink);font-weight:650;border:1px solid var(--edge);background:var(--paper);border-radius:8px;padding:9px 15px;cursor:pointer;min-height:44px}
button:hover{border-color:var(--blue)}
button:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
nav button{display:flex;align-items:center;justify-content:space-between;gap:6px}
nav span{font-size:13px;font-variant-numeric:tabular-nums}
[aria-current=step],#next{background:var(--blue);border-color:var(--blue);color:var(--on)}
[aria-pressed=true]{background:var(--tint);border-color:var(--blue);color:var(--blue)}
[hidden]{display:none!important}
h1,h2,h3,p,figure{margin:0}
h1{font-size:clamp(25px,3.2vw,38px);letter-spacing:-.055em;line-height:1.32}
h2{font-size:21px;letter-spacing:-.035em;line-height:1.4}
h3{font-size:16px}
.kicker{font-weight:700;color:var(--blue);font-size:14px;margin-bottom:5px}
.grid{display:grid;grid-template-columns:minmax(0,2.25fr) minmax(275px,1fr);gap:18px;align-items:start;margin:20px 0}
article,aside{padding:22px;border:1px solid var(--edge);border-radius:13px;background:var(--paper)}
article>.row{margin-bottom:16px}
aside{display:grid;gap:14px}
ol{margin:0;padding-left:1.3rem}li+li{margin-top:10px}
.tip{border-radius:7px;background:var(--tint);padding:13px;font-size:15px}
.note{color:var(--soft);font-size:14px;margin-top:10px}
.shot{display:block;width:100%;padding:0;overflow:hidden;background:white;cursor:zoom-in}
.shot img{display:block;width:100%;height:auto;max-height:57vh;object-fit:contain}
figure+figure{margin-top:16px}
figcaption{font-size:14px;margin-top:6px;color:var(--soft)}
.switch{display:flex;gap:6px;flex-wrap:wrap}
.switch button{padding:7px 12px;font-size:15px}
.value{font-size:clamp(25px,3vw,36px);letter-spacing:-.045em;line-height:1.3;font-weight:750;color:var(--blue)}

.metrics{display:grid;gap:18px;grid-template-columns:1fr 1fr;border-block:1px solid var(--edge);padding:22px 0;margin:14px 0}
.metrics p{margin-top:4px}
.pair{margin-top:16px}
.track{display:grid;gap:5px;grid-template-columns:repeat(5,1fr);margin:14px 0}
.track span{border-radius:6px;background:var(--tint);padding:12px 2px;text-align:center;font-size:14px;font-weight:700}
.track .miss{background:#fff0d5;color:#7e4900}
footer{border-top:1px solid var(--edge);padding-top:14px}
footer small{margin:auto}
button:disabled{opacity:.45;cursor:default}
dialog{padding:14px;width:min(96vw,1550px);max-width:96vw;max-height:95vh;border-radius:12px;border:1px solid var(--edge);background:var(--paper);color:var(--ink)}
dialog::backdrop{background:#06152bd9}
dialog img{display:block;margin:10px auto 0;width:max(100%,980px)}
dialog div:last-child{overflow:auto;max-height:77vh}
@media(min-width:821px) and (max-height:840px){main{padding:8px 0}nav{margin:8px 0 12px}h1{font-size:30px}.grid{margin:12px 0}article,aside{padding:15px}article>.row{margin-bottom:10px}.shot img{max-height:48vh}article>figure+figure img{max-height:18vh}article>h2+figure img{max-height:25vh}footer{padding-top:8px}}
@media(max-width:820px){.grid{grid-template-columns:1fr;gap:12px}nav span{display:none}nav button{justify-content:center;font-size:14px;padding:5px}nav{gap:3px;margin:14px 0}article,aside{padding:15px}.grid{margin-top:14px}header{gap:3px 12px}footer small{display:none}}
@media(max-width:480px){footer button{font-size:14px;padding:8px}.track span{font-size:12px}nav button{padding:4px 1px}header small{font-size:13px}.metrics{gap:8px}}
</style>
</head>
<body>
<main>
<header><b>autograde</b><strong>Python 수업 3분 시연</strong><small>R10.35 · 합성 수업 화면 · 오프라인 안내</small></header>
<nav aria-label="시연 단계">
<button aria-current="step">출제<span>0:00</span></button><button>검증<span>0:30</span></button><button>연습<span>1:00</span></button><button>채점<span>1:50</span></button><button>정산<span>2:30</span></button>
</nav>
<section>
<p class="kicker">01 / 05　교수자 · 수업 준비</p>
<h1>예제 하나로 첫 Python 과제를 만듭니다</h1>
<div class="grid"><article>
<div class="row"><h2>과제 관리 → 새 과제 만들기</h2><small>화면을 누르면 확대됩니다</small></div>
<figure><button class="shot"><img src="@@0@@" alt="오프라인에서 Python 과제 만들기와 편집기 받기 버튼"></button>
<figcaption>교수자 화면 · 정답이 들어 있는 편집기와 ZIP은 교수자 전용 기기에만 저장하세요.</figcaption></figure>
</article>
<aside><h2>두 정수의 합부터 시작하세요</h2>
<ol><li>교수자 포털에서 <b>Python 과제 편집기 받기</b>를 선택합니다.</li><li>Chrome에서 편집기를 열고 예제 12개 중 ‘부호가 있는 두 정수의 합’을 고릅니다.</li><li>학생용 시작 코드와 힌트를 확인하고 <b>교수자용 ZIP 받기</b>로 저장합니다.</li></ol>
<p class="tip">이 안내는 합성 계정으로 촬영한 화면입니다. 실제 수업이나 학생 계정에 연결되지 않습니다.</p>
</aside></div></section>
<section hidden>
<p class="kicker">02 / 05　교수자 · 공개 전 확인</p><h1>배점과 학생이 볼 범위를 먼저 확인합니다</h1>
<div class="grid"><article><h2>교수자용 ZIP 가져오기</h2>
<figure><button class="shot"><img src="@@1@@" alt="덧셈 과제의 공개 테스트 한 개와 비공개 테스트 한 개, 총점 100점과 오답 기대 60점"></button><figcaption>저장 전 확인 · 테스트 구성과 결과 공개 방식이 맞는지 검토합니다.</figcaption></figure>
<figure><button class="shot"><img src="@@2@@" alt="학생 화면 미리보기의 연습 예제, 학생용 ZIP, 실습 서버 점검 3개 통과"></button><figcaption>서버 검증 뒤 학생 화면 미리보기에서 세 항목을 확인합니다.</figcaption></figure>
</article><aside><h2>공개할 때 확인할 사항</h2>
<ol><li>ZIP을 선택하고 <b>저장 전 확인</b>을 누릅니다. 마감일을 정하고 비공개 초안으로 가져옵니다.</li>
<li>정답과 오답을 검토하고 <b>현재 저장 버전 검증 시작</b>을 누릅니다. 정답 100점, 오답 60점인지 확인합니다.</li>
<li>미리보기에서 점검한 뒤 <b>학생에게 과제 공개</b>를 선택합니다.</li></ol>
<p class="tip">수령 기간이 시작되면 <b>브라우저 실습 설정</b>에서 연습 ZIP 공유와 웹 제출의 성적 반영을 별도로 허용합니다.</p>
</aside></div></section>
<section hidden>
<p class="kicker">03 / 05　학생 · 브라우저 연습</p><h1>41분을 탔다면 요금은 얼마일까요?</h1>
<div class="grid"><article>
<div class="row"><h2>캠퍼스 자전거 대여료 계산하기</h2>
<div class="switch" role="group" aria-label="연습 코드 비교"><button aria-pressed="true">수정 전</button><button aria-pressed="false">수정 후</button></div></div>
<figure><button class="shot"><img src="@@3@@" alt="수정 전 브라우저 연습에 41을 입력해 500을 출력한 화면"></button></figure>
<figure hidden><button class="shot"><img src="@@4@@" alt="수정 후 남은 1분을 한 구간 더 계산하여 1000을 출력한 화면"></button></figure>
<p class="note">다른 예제인 자전거 과제로 전환했습니다. 화면을 누르면 코드를 크게 볼 수 있습니다.</p>
</article><aside><h2>직접 입력 → 입력 실행</h2>
<p>처음 30분은 무료입니다. 이후 10분당 500원이고 남은 시간이 1분이라도 있으면 한 구간을 더 계산합니다.</p>
<div><small>입력 41분 · 실행 결과</small><p class="value" id="output" aria-live="polite">500원</p></div>
<p id="why">11분을 10으로 나눈 몫만 계산했습니다. 수정 후를 눌러 남은 1분이 요금에 미치는 영향을 보세요.</p>
<p class="tip">브라우저 연습은 점수에 반영되지 않습니다. 채점받으려면 <b>제출 전 확인하기</b>를 누르고 공식 제출까지 마쳐야 합니다.</p>
</aside></div></section>
<section hidden>
<p class="kicker">04 / 05　학생 · 내 점수</p><h1>피드백을 읽고 고쳐서 다시 제출합니다</h1>
<div class="grid"><article><div class="row"><h2>캠퍼스 자전거 대여료 계산하기</h2><div class="switch" role="group" aria-label="공식 제출 비교"><button aria-pressed="true">첫 제출</button><button aria-pressed="false">재제출</button></div></div>
<div class="metrics"><div><small>이번 제출 점수</small><p class="value" id="score" aria-live="polite">60 / 100점</p></div><div><small>이전 제출 중 최고점</small><p id="previous" class="value">없음</p></div></div>
<div class="pair"><b>테스트별 배점 · 각 20점</b><strong id="change">수정 필요 2개</strong></div>
<div class="track" aria-label="테스트별 점수"><span>20점</span><span>20점</span><span class="miss">0점</span><span class="miss">0점</span><span>20점</span></div>
<p class="tip" id="feedback">테스트 3 · 31분을 이용하면 유료 시간은 1분입니다. 1을 10으로 나눈 몫만으로 첫 구간을 셀 수 있을까요?</p>
<p class="note">합성 수업의 실제 채점 결과를 요약했습니다. 화면의 버튼으로 두 제출본을 비교하세요.</p>
</article><aside><h2>수업에서 짚어 볼 질문</h2><p>40분과 41분은 무료 시간을 뺀 뒤 10으로 나눈 몫이 같습니다. 두 경우의 요금이 다른 이유를 설명해 보세요.</p>
<p>제출 전 본인이 작성한 코드를 확인하고 <b>이 코드로 공식 제출</b>을 선택합니다. 접수 후에는 ‘내 점수’에서 결과를 확인합니다.</p>
<p class="tip">재제출을 누르면 이번 제출 점수와 과거 제출 중 최고점을 따로 확인할 수 있습니다.</p></aside></div></section>
<section hidden>
<p class="kicker">05 / 05　교수자 · 학기 과제 정산</p><h1>학기 말에는 어떤 점수를 반영할까요?</h1>
<div class="grid"><article><div class="row"><h2>점수 산정 기준 비교</h2><div class="switch" role="group" aria-label="점수 산정 기준"><button aria-pressed="true">최신 제출</button><button aria-pressed="false">공개 최고점</button></div></div>
<p>과제 한 개의 모든 점수가 공개된 경우를 가정합니다. 기준을 바꾸면 어떤 점수가 선택되는지 확인하세요.</p>
<div class="metrics"><div><small>시연 학생 · 60 → 100점</small><p class="value">100점</p><small>두 기준 모두 두 번째 제출</small></div>
<div><small>비교 예시 · 100 → 60점</small><p class="value" id="policy" aria-live="polite">60점</p><small id="version">두 번째 제출 반영</small></div></div>
<p class="note">정산 원리를 설명하는 가상 예시입니다. 수업의 실제 점수나 설정은 바뀌지 않습니다.</p>
</article><aside><h2>분반 전체 결과 확인</h2>
<ol><li><b>학기 과제 정산</b>에서 반영할 과제와 점수 산정 기준을 선택합니다.</li><li>미제출과 채점 대기를 확인합니다. 점수가 없는 항목이 있으면 과제 합계는 미확정입니다.</li><li>분반 전체 또는 학생별 ZIP으로 제출 원본과 점수 CSV를 보관합니다.</li></ol>
<p class="tip">시험과 출석을 포함한 최종 성적은 별도로 관리합니다.</p></aside></div></section>
<footer><button id="back" disabled>← 이전</button><small>키보드 ← → 로 이동</small><span id="counter" aria-live="polite">1 / 5</span><button id="next">다음 · 검증 →</button></footer>
</main>
<dialog aria-labelledby="caption"><div class="row"><b id="caption">화면 확대</b><button id="close" autofocus>닫기</button></div><div><img id="large" alt=""></div></dialog>
<script>
"use strict";
const all=q=>Array.from(document.querySelectorAll(q)), id=k=>document.getElementById(k);
const pages=all("section"), nav=all("nav button"), modal=document.querySelector("dialog");
let index=0;
function go(i){
  if(i<0||i>=pages.length)return;
  index=i;
  pages.forEach((p,n)=>{p.hidden=n!==i; nav[n].removeAttribute("aria-current");});
  nav[i].setAttribute("aria-current","step");
  id("back").disabled=i===0;
  id("counter").textContent=(i+1)+" / "+pages.length;
  id("next").textContent=i===pages.length-1?"처음부터 ↺":"다음 · "+nav[i+1].firstChild.data+" →";
  window.scrollTo(0,0);
}
function select(group,after){
  Array.from(group.children).forEach((button,n)=>button.setAttribute("aria-pressed",String(n===Number(after))));
  if(group.closest("section")===pages[2]){
    pages[2].querySelectorAll("figure").forEach((f,i)=>f.hidden=i!==Number(after));
    id("output").textContent=after?"1,000원":"500원";
    id("why").textContent=after?"무료 시간을 뺀 11분에 대해 한 구간과 나머지 1분을 더한 두 구간의 요금을 계산합니다.":"11분을 10으로 나눈 몫만 계산했습니다. 수정 후를 눌러 남은 1분이 요금에 미치는 영향을 보세요.";
  }else if(group.closest("section")===pages[3]){
    id("score").textContent=after?"100 / 100점":"60 / 100점";
    id("previous").textContent=after?"60 / 100점":"없음";
    id("change").textContent=after?"모두 통과 · +40점":"수정 필요 2개";
    all(".track span").slice(2,4).forEach(s=>{s.classList.toggle("miss",!after);s.textContent=after?"20점":"0점";});
    id("feedback").textContent=after?"나머지가 있을 때 한 구간을 더했습니다. 31분과 41분처럼 경계 바로 다음 값도 정확히 계산합니다.":"테스트 3 · 31분을 이용하면 유료 시간은 1분입니다. 1을 10으로 나눈 몫만으로 첫 구간을 셀 수 있을까요?";
  }else{
    id("policy").textContent=after?"100점":"60점";
    id("version").textContent=after?"첫 번째 제출 반영":"두 번째 제출 반영";
  }
}
nav.forEach((btn,i)=>btn.onclick=()=>go(i));
all(".switch").forEach(group=>Array.from(group.children).forEach((b,n)=>b.onclick=()=>select(group,n===1)));
id("next").onclick=()=>{
  if(index===pages.length-1)all(".switch").forEach(group=>select(group,false));
  go((index+1)%pages.length);
};
id("back").onclick=()=>go(index-1);
document.addEventListener("keydown",e=>{
  if(modal.open||e.altKey||e.metaKey||e.ctrlKey)return;
  if(e.key==="ArrowRight")go(index+1);
  if(e.key==="ArrowLeft")go(index-1);
});
all(".shot").forEach(btn=>btn.onclick=()=>{
  const image=btn.firstElementChild;
  id("large").src=image.src;
  id("large").alt=image.alt;
  modal.showModal();
  id("large").parentElement.scrollTo(0,0);
});
id("close").onclick=()=>modal.close();
</script>
</body>
</html>
"""


_STUDIO_FIRST = """<section>
<p class="kicker">01 / 05　교수자 · 출제와 모의 채점</p>
<h1>같은 덧셈 문제에서 왜 60점이 나올까요?</h1>
<div class="grid"><article>
<div class="row"><h2>과제 관리 → 새 과제 등록</h2><small>화면을 누르면 확대됩니다</small></div>
<figure><button class="shot"><img src="@@0@@" alt="교수자 전용 기기 확인란과 모의 채점 편집기 받기, Python 과제 편집기 받기 버튼"></button></figure>
<div class="pair"><b>모의 채점 결과 비교</b><small>코드를 선택하세요</small></div>
<div id="trials" role="group" aria-label="덧셈 문제 모의 채점 결과 비교">
<button aria-pressed="false">정답 <b>100점</b></button>
<button aria-pressed="true">예시 오답 <b>60점</b></button>
<button aria-pressed="false">시작 코드 <b>0점</b></button>
</div>
<p class="tip" id="trial-explanation" aria-live="polite"></p>
</article>
<aside><h2>부호가 있는 두 정수의 합</h2>
<ol><li>화면 공유를 멈추고 전용 기기 확인란을 선택한 뒤 <b>모의 채점 편집기 받기</b>를 누릅니다.</li>
<li>Chrome에서 <b>MAKE-LESSON.html</b>을 열면 12개 예제 중 첫 덧셈 문제가 나옵니다.</li>
<li><b>모의 채점 열기 → 세 코드 실행</b>을 누르고 각 테스트의 배점과 힌트를 확인합니다.</li></ol>
<p class="tip">코드 실행 없이 문제만 편집하려면 <b>Python 과제 편집기 받기</b>를 선택하세요.</p>
<p class="sub">이 화면은 오프라인 시연용입니다. 실제 제출이나 성적 변경은 없습니다.</p>
</aside></div></section>
"""

_STUDIO_PUBLISH = """<aside><h2>두 ZIP의 용도를 구분하세요</h2>
<p>학생용 미리보기에서 내용과 공개 범위를 확인합니다.</p>
<p class="tip"><b>학생용 연습 ZIP 받기</b><br>학생에게는 공개 예제와 시작 코드가 있는 연습 파일만 보냅니다.</p>
<p><b>교수자용 ZIP 받기</b><br>정답과 비공개 테스트가 들어 있습니다. 포털에서 <b>교수자용 ZIP 가져오기</b>를 선택하세요.</p>
<ol><li>마감을 정하고 <b>저장 전 확인</b>을 거쳐 비공개 초안으로 가져옵니다.</li>
<li>서버 검증에서 정답 100점과 오답 60점을 확인합니다. 학생 화면을 점검한 뒤 공개합니다.</li></ol>
<p class="sub">수령 기간에는 <b>브라우저 실습 설정</b>에서 연습 ZIP 공유와 웹 제출 성적 반영을 허용하세요.</p>
</aside></div></section>
"""

_STUDIO_SETTLEMENT = """<p>처음 출제한 덧셈 문제로 돌아왔습니다. 한 학생이 세 번 제출했고 세 점수가 모두 공개됐습니다.</p>
<div class="metrics"><div><small>제출 순서</small><p class="value">60 → 100 → 60점</p><small>첫 제출 · 수정 · 다시 수정</small></div>
<div><small>과제 정산에 반영되는 점수</small><p class="value" id="policy" aria-live="polite">60점</p>
<small id="version" aria-live="polite">세 번째 제출 반영</small></div></div>
<p class="tip">기준을 바꾸면 점수 CSV와 전체 학생 제출물 ZIP에 반영되는 코드 버전도 함께 바뀝니다.</p>
"""

_STUDIO_SCRIPT = """const trials=all("#trials button");
function showTrial(selected){
  trials.forEach((button,i)=>button.setAttribute("aria-pressed",String(i===selected)));
  id("trial-explanation").textContent=[
    "기본 덧셈 60점과 부호 확인 40점을 모두 받았습니다. 합이 음수일 때도 부호를 유지합니다.",
    "기본 덧셈은 통과했지만 합을 절댓값으로 바꿔 부호 확인에서 40점을 잃었습니다.",
    "입력만 읽고 결과를 출력하지 않아 두 테스트 모두 통과하지 못했습니다."
  ][selected];
}
trials.forEach((button,i)=>button.onclick=()=>showTrial(i));
showTrial(1);
"""


def _comparison():
    """Use only student-facing feedback from the fixed bicycle lesson, never private I/O."""
    instructor = Path(__file__).resolve().parents[1] / "src/autograde/workshops/python_bicycle/instructor"
    tests = json.loads((instructor / "tests.json").read_text(encoding="utf-8"))["tests"]
    # Results in the approved 2nd → 3rd submission screenshot, in rubric order.
    scores = (20, 20, 0, 0, 20)
    if ([case["public"] for case in tests] != [True, True, True, False, False]
            or any(case["weight"] != 20 for case in tests)):
        raise ValueError("Review the bicycle rubric against the approved comparison.")
    buttons = []
    details = []
    for i, (case, score) in enumerate(zip(tests, scores, strict=True), 1):
        visibility = "공개" if case["public"] else "비공개"
        buttons.append(f'<button aria-controls="case-comparison" aria-label="테스트 {i}, 3차 {score}점">'
                       f'{i}번<b>{score}점</b></button>')
        feedback = (f'<p class="tip"><b>학생 힌트</b> {escape(case["hint"])}</p>' if not score else "")
        details.append(f'<div hidden><b>테스트 {i} · {visibility} · 20점 → {score}점</b>'
                       f'<p>{escape(case["evaluation"])}</p>{feedback}</div>')
    return f"""<h2>2차 100점 → 3차 60점</h2>
<p>테스트를 눌러 감점 이유를 확인하세요.</p>
<div class="switch" id="cases" role="group" aria-label="테스트별 3차 점수">{"".join(buttons)}</div>
<div id="case-comparison" aria-live="polite" aria-atomic="true">
<div id="case-feedback">{"".join(details)}</div>
<table id="practice" aria-label="연습 입력으로 비교한 두 답안의 요금">
<thead><tr><th>연습 입력</th><th>2차 요금</th><th>3차 요금</th></tr></thead>
<tbody></tbody></table></div>"""


def _classroom_page(version=CLASS_VERSION, practice=None):
    """Reuse the reviewed offline tour shell, keyboard navigation and enlargement."""
    head, body = PAGE.split("<header>", 1)
    _, footer = body.split("<footer>", 1)
    start, remainder = footer.split("function select(group,after){", 1)
    _, navigation = remainder.split("nav.forEach((btn,i)=>btn.onclick=()=>go(i));", 1)
    head = head.replace("Python 수업 3분 시연 · Autograde R10.35", f"Python 수업 미리보기 · Autograde {version}")
    head = head.replace("</style>", """
:root{--blue:#006c59;--tint:#e2f5ef;--bg:#f2f6f7;--ink:#12293b}
@media(prefers-color-scheme:dark){:root{--blue:#72dfba;--tint:#123c36;--bg:#0f1b23;--ink:#e7f5ff}}
nav button{gap:4px} .switch button{flex:1;padding:7px 6px}
.price{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.price div{padding:10px;background:var(--bg);border-radius:8px}
.price b{font-size:22px;display:block}
table{width:100%;border-collapse:collapse;font-size:15px;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid var(--edge);padding:6px 0;text-align:right}
td:first-child,th:first-child{text-align:left}
@media(max-width:480px){nav button{font-size:13px}}
</style>""")
    saving = ("<b>시연 종료 → 정산 기준 선택 → 세 파일 한 번에 저장</b>을 누르세요. "
              "저장한 폴더의 check.html에서 점수와 답안을 대조할 수 있습니다." if version == "10.49.2" else
              "<b>학기 과제 정산 열기 → 전체 학생</b>을 선택하세요.")
    panels = [
        ("실습", "학생 실습", "무료 30분을 넘긴 첫 1분도 계산했나요?", "캠퍼스 자전거 대여료 계산하기",
         "제출 전 학생 실습 화면과 아직 비어 있는 최신 점수, 최고점", "실제 앱에서 60점 예시를 열고 먼저 예제 실행을 누릅니다.",
         """<h2>이용 시간을 바꿔 보세요</h2>
<p>30분까지 무료입니다. 이후 10분당 500원으로, 남는 시간도 한 구간으로 셉니다. 최대 요금은 3,000원입니다.</p>
<div class="switch" id="minutes" role="group" aria-label="이용 시간 예시">
<button>30분</button><button>31분</button><button>40분</button><button>41분</button><button>50분</button></div>
<label class="custom-time">직접 입력 (1~1,440분)<input id="duration" type="text" inputmode="numeric"
 autocomplete="off" aria-describedby="why"></label>
<div id="calculation" aria-live="polite" aria-atomic="true">
<div class="price"><div>첫 코드<b id="bug"></b></div><div>기대 요금<b id="right"></b></div></div>
<p class="tip" id="why"></p></div>"""),
        ("재제출", "학생 피드백", "나머지를 반영하면 31분과 41분의 요금이 어떻게 달라질까요?", "학생이 다시 연 과제 점수",
         "학생 화면에 공개된 2차 점수 100점, 이전 최고점 60점, 직전 대비 40점 상승", "채점 중에는 이전 최고점만 보입니다. 채점이 끝나고 결과가 공개되면 이번 점수와 증감이 표시됩니다.",
         """<h2>60점에서 100점으로</h2>
<ol><li>첫 답안은 초과 시간을 10으로 나눈 <b>몫</b>만 계산합니다. 평가 항목을 펼쳐 두 곳에서 놓친 조건을 확인합니다.</li>
<li>정수 나눗셈 후 <b>나머지가 있으면</b> 한 구간을 더합니다. 31분은 500원, 41분은 1,000원입니다.</li>
<li>두 번째로 제출하면 테스트 5개를 모두 통과합니다.</li></ol>
<p class="tip">수업 질문 · 41분과 50분의 요금이 같은 이유를 설명할 수 있나요?</p>"""),
        ("점수", "결과 읽기", "다시 제출한 뒤에도 최고점은 남습니다", "모의 학생 990002의 제출 이력",
         "세 번 제출한 학생의 최신 60점과 최고 100점", "3차 예시는 비교를 위해 첫 코드에 주석을 넣었습니다. 직접 작성한 답안은 보호됩니다.",
         """<h2>제출 차수를 선택하세요</h2>
<div class="switch" id="attempt" aria-label="제출 차수"><button>1차</button><button>2차</button><button>3차</button></div>
<div class="price" aria-live="polite"><div>이번 점수<b id="latest"></b></div><div>이전 최고점<b id="before"></b></div></div>
<p id="summary"></p><p class="tip">학생 화면의 이전 최고점은 이번 제출을 제외합니다. 시연 안내의 최고점에는 이번 점수도 반영됩니다.</p>"""),
        ("비교", "교수자 검토", "어떤 변경으로 40점을 잃었을까요?", "교수자 검토 → 직전 제출과 비교",
         "2차와 3차를 비교한 테스트별 결과와 나머지 조건이 사라진 코드", "3차 답안에서는 나머지를 검사하고 한 구간을 더하는 두 줄이 빠졌습니다.",
         _comparison()),
        ("정산", "분반 현황", "정산 기준을 바꾸면 어떤 답안을 받게 될까요?", "제출 2명 · 미제출 1명 · 제출물 5건",
         "분반 제출 현황과 학기 과제 정산 열기 버튼", "앱에서 학기 과제 정산을 열고 기준을 적용하면 CSV와 ZIP에 같은 제출본이 반영됩니다.",
         f"""<h2>정산 기준 선택</h2>
<div class="switch" id="basis" aria-label="정산 기준"><button>최신 제출</button><button>공개 최고점</button></div>
<table aria-label="정산 미리보기"><thead><tr><th>모의 학생</th><th>코드</th><th>점수</th></tr></thead>
<tbody><tr><td>990001</td><td>2차</td><td>100점</td></tr><tr><td>990002</td><td id="version"></td><td id="policy"></td></tr>
<tr><td>990003</td><td>미제출</td><td>—</td></tr></tbody></table>
<p class="tip" id="export" aria-live="polite"></p><p class="sub">앱에서 {saving} CSV에는 3명 모두 표시되고 미제출 점수는 공란입니다. 제출물 ZIP에는 제출한 두 명의 코드가 담깁니다.</p>
<p class="sub">다음 학기에 문제를 다시 쓰려면 <b>학기 수업 보관</b>에서 교수자용 ZIP을 따로 저장하세요. 정답과 비공개 테스트가 들어 있습니다.</p>"""),
    ]
    folder = Path(__file__).resolve().parent / "faculty_tryout"
    style = (folder / "facilitator.css").read_text(encoding="utf-8")
    style += (folder / "bicycle.css").read_text(encoding="utf-8")
    if practice:
        style += practice["css"]
        head = head.replace("script-src '@@script@@'", "script-src '@@script@@' "
                            + practice["bridge_hash"] + " 'wasm-unsafe-eval'; worker-src blob:; frame-src 'self'")
    head = head.replace("</style>", style + "</style>")
    html = ['<header><b>Autograde</b><strong>Python 수업 미리보기</strong>'
            f'<small>{version} · 모의 수업 캡처 · 제출 및 채점은 앱에서 진행</small>'
            '<button id="open-debrief" aria-controls="debrief">교수자 실습 점검</button></header>',
            (folder / "facilitator.html").read_text(encoding="utf-8"),
            '<nav aria-label="시연 순서">']
    for i, (name, *_) in enumerate(panels, 1):
        html.append(f'<button>{name}<span>0{i}</span></button>')
    html.append('</nav>')
    for i, (_, label, title, subtitle, alt, note, content) in enumerate(panels):
        if practice and not i:
            html.append(practice["panel"])
            continue
        if practice:
            label += " · 모의 수업 기록 (연습 코드와 별도)"
        html.append(f"""<section><p class="kicker">0{i+1} / 05　{label}</p><h1>{title}</h1>
<div class="grid"><article><div class="row"><h2>{subtitle}</h2><small>누르면 확대됩니다</small></div>
<figure><button class="shot"><img src="@@{i}@@" alt="{alt}"></button><figcaption>{note}</figcaption></figure>
</article><aside>{content}</aside></div></section>""")
    interactions = (folder / "bicycle.js").read_text(encoding="utf-8") + """
function select(group,n){
  Array.from(group.children).forEach((b,i)=>b.setAttribute("aria-pressed",String(n===i)));
  if(group.id==="minutes"){
    if(n>=0)id("duration").value=String(parseInt(group.children[n].textContent,10));
    showFee();
  }else if(group.id==="cases"){
    compareCase(n);
  }else if(group.id==="attempt"){
    id("latest").textContent=["60점","100점","60점"][n];
    id("before").textContent=["없음","60점","100점"][n];
    id("summary").textContent=["처음 제출한 60점이 최고점입니다.","두 항목을 더 통과해 40점 올랐습니다.",
      "다시 60점을 받았습니다. 최고점은 2차의 100점입니다."][n];
  }else{
    id("version").textContent=n?"2차":"3차";
    id("policy").textContent=n?"100점":"60점";
    id("export").textContent=n?"990002의 최고점 답안은 나머지 처리가 들어 있는 2차 코드입니다.":
      "990002의 가장 최근 답안은 주석이 들어 있는 3차 코드입니다.";
  }
}
function reset(){
  select(id("minutes"),1);select(id("attempt"),2);select(id("cases"),2);select(id("basis"),0);
}
reset();go(0);
nav.forEach((btn,i)=>btn.onclick=()=>go(i));
all(".switch").forEach(group=>Array.from(group.children).forEach((b,n)=>b.onclick=()=>select(group,n)));
id("next").onclick=()=>{
  if(index===pages.length-1)reset();
  go((index+1)%pages.length);
};
"""
    interactions += (folder / "facilitator.js").read_text(encoding="utf-8")
    keys = navigation.split('id("back").onclick=', 1)[1].replace(
        'if(modal.open||', 'if(e.target===id("duration")||!id("debrief").hidden||modal.open||')
    if practice:
        html.append('<script type="application/json" id="lab-data">@@lab@@</script>')
        keys = keys.replace('if(e.target===id("duration")||', 'if(e.target===id("code")||e.target===id("duration")||')
        # Let the editor display only the output from its current run. The
        # simulation's values still drive the two fixed submissions in step 4.
        interactions = interactions.replace("    showFee();", '    id("duration").dispatchEvent(new Event("practicechange"));')
        interactions += "\n(()=>{\n" + practice["script"] + "\n})();\n"
    return head + "".join(html) + "<footer>" + start + interactions + 'id("back").onclick=' + keys


def _studio_page():
    """Keep the R10.35 template reproducible while sharing its navigation and zoom."""
    page = PAGE.replace("R10.35", "R10.38")
    for start, end, replacement in (
        ("<section>", "<section hidden>", _STUDIO_FIRST),
        ("<aside><h2>공개할 때 확인할 사항", '<section hidden>\n<p class="kicker">03', _STUDIO_PUBLISH),
        ("<p>과제 한 개의 모든 점수", "</article><aside><h2>분반 전체 결과 확인", _STUDIO_SETTLEMENT),
    ):
        if page.count(start) != 1:
            raise ValueError("Check the faculty tour sections.")
        head, tail = page.split(start)
        _, marker, tail = tail.partition(end)
        if not marker:
            raise ValueError("Check the faculty tour section order.")
        page = head + replacement + marker + tail
    css = """#trials{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin:8px 0}
#trials button{padding:7px 3px}
#trials b{font-variant-numeric:tabular-nums}
@media(min-width:821px) and (max-height:960px){
section:first-of-type .shot img{max-height:max(160px,100vh - 504px)}
article>h2+figure .shot img{max-height:27vh}
article>figure+figure .shot img{max-height:18vh}
aside{gap:10px}li+li{margin-top:6px}
}
@media(max-width:600px){#trials button{font-size:14px}#trials b{display:block}}
"""
    for old, new in (
        ("</style>", css + "</style>"),
        ("(max-height:840px)", "(max-height:960px)"),
        ("let index=0;", _STUDIO_SCRIPT + "let index=0;"),
        ('after?"첫 번째 제출 반영":"두 번째 제출 반영"', 'after?"두 번째 제출 반영":"세 번째 제출 반영"'),
        ('id("next").onclick=()=>{', 'id("next").onclick=()=>{\n  if(index===pages.length-1)showTrial(1);'),
    ):
        if page.count(old) != 1:
            raise ValueError("Check the faculty tour controls.")
        page = page.replace(old, new)
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--screens", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--fingerprint", action="store_true", help="List review inputs and digest only. No approval.")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--faculty-studio", action="store_true", help="Show the installed R10.38 grading studio.")
    variant.add_argument("--mac-class", action="store_true", help=f"Show the Mac {CLASS_VERSION} Python classroom.")
    parser.add_argument("--approved-sha256",
                        help="Digest of a separately reviewed synthetic screenshot set.")
    args = parser.parse_args()
    try:
        if args.fingerprint:
            names = CLASS_SCREENS if args.mac_class else SCREENS
            result = {"screens": names, "sha256": _screens(args.screens, names)[0]}
        else:
            result = build(args.screens, args.output, args.approved_sha256, faculty_studio=args.faculty_studio,
                           mac_class=args.mac_class)
        print(json.dumps(result))
    except (OSError, ValueError) as error:
        parser.error(str(error))
