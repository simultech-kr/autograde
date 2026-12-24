"""Assemble the R10.39 Python faculty demo from two reviewed offline inputs."""
from __future__ import annotations

import argparse
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import zipfile

if __package__:
    from . import build_portal_delivery as delivery
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_portal_delivery as delivery

RELEASE = "R10.39"
OUTPUT = f"Autograde-Python-Demo-{RELEASE}.zip"
PREVIOUS = "R10.38"
CHECKER = "Autograde-Semester-Check.html"
CHECKER_SIZE = 57149
CHECKER_SHA256 = "ccf928b67de0f920849b365db1918de33dc5d704e436cea9d78cedbd9096b8cc"
PAIRS = {f"{policy}.{suffix}" for policy in ("latest", "best") for suffix in ("csv", "zip")}

# The practice editor, runtime, portal tour, previous classroom performance
# report, and original student downloads stay byte-identical. Only the landing
# page changes. Its links never carry an instructor file into student downloads.
HEADER = """<header>
<div class="mark"><strong class="brand">autograde</strong><span class="muted">Python 입문 · 교수자 시연 R10.39</span></div>
<nav aria-label="시연 메뉴"><a href="#rehearsal">5분 실습</a><a href="#export">정산 자료</a>
<a href="#bicycle">자전거 예제</a><a href="#flow">수업 화면</a><a href="#guide">수업 중 도움말</a>
<a href="web-class.html">60명 동시 제출 시험 ↗</a></nav>
</header>"""

INTRO = """<section id="rehearsal" aria-labelledby="demo-title">
<div class="intro">
<div><div class="eyebrow">Python 3.12　/　오프라인 모의 수업</div>
<h1 id="demo-title">과제 출제부터 학기 정산까지</h1>
<p>Chrome에서 설치나 로그인 없이 진행합니다. 실제 수업과 학생 성적에는 영향을 주지 않습니다.</p></div>
<div class="tour"><a class="btn" href="PORTAL-TOUR.html">포털 수업 3분 둘러보기</a>
<small>R10.38 모의 수업 화면</small></div>
</div>
<div class="top"><h2>5분 실습 · 부호가 있는 두 정수의 합</h2>
<span class="muted">각 화면에서 브라우저의 뒤로 가기로 돌아오세요.</span></div>
<div class="workshop">
<section class="activity" aria-labelledby="author-title">
<div class="step">01　출제와 모의 채점 <span>2분</span></div>
<h3 id="author-title">어디서 40점을 잃었을까요?</h3>
<p>첫 덧셈 예제에서 <strong>모의 채점 열기 → 세 코드 실행</strong>을 누르세요. 정답 100점, 예시 오답 60점, 시작 코드 0점을 비교하고 부호 확인 항목을 살펴보세요.</p>
<div class="bottom"><p class="warning">정답이 보입니다. 화면 공유를 먼저 멈추세요.</p>
<a class="btn cta" href="MAKE-LESSON.html">내 수업 과제 만들기</a></div>
</section>
<section class="activity selection" aria-labelledby="select-title">
<div class="step">02　재제출과 점수 반영 <span>1분</span></div>
<h3 id="select-title">어느 제출본을 남길까요?</h3>
<p>모의 학생 01이 세 번 제출했습니다. 아래 두 기준을 번갈아 선택해 보세요.</p>
<ol class="attempts" aria-label="제출 이력"><li>1차 <b>60점</b></li><li id="second">2차 <b>100점</b></li><li id="third" aria-current="true">3차 <b>60점</b></li></ol>
<div class="criteria" role="group" aria-label="점수 반영 기준"><button data-policy="latest" aria-pressed="true">최신 제출</button><button data-policy="best" aria-pressed="false">공개 최고점</button></div>
<div class="bottom"><p id="decision" role="status">3차 제출 · 60점</p><a href="#export" id="pair-link">최신 제출 자료 보기 ↓</a></div>
</section>
<section class="activity" aria-labelledby="audit-title">
<div class="step">03　학기 정산 <span>2분</span></div>
<h3 id="audit-title">점수와 코드가 맞을까요?</h3>
<p>대조 도구에서 <strong>최신 제출</strong>과 <strong>공개 최고점</strong>을 차례로 눌러 보세요. <strong>두 기준 섞기</strong>로 서로 다른 정산 파일을 받았을 때의 경고도 확인하세요.</p>
<div class="bottom"><p class="muted">파일을 따로 받을 필요 없이 바로 시작합니다.</p>
<a class="btn" href="Autograde-Semester-Check.html">정산 파일 대조하기</a></div>
</section>
</div>
<p class="muted separation">출제 예제와 모의 분반은 별도 자료입니다. 편집한 과제는 모의 학생의 제출 기록을 바꾸지 않습니다.</p>
</section>"""

SAMPLES = """<section id="export" aria-labelledby="pair-title">
<div class="top"><h2 id="pair-title">덧셈 과제 · 모의 분반 정산 자료</h2>
<span class="muted">학생 3명 · 제출 2명 · 미제출 1명</span></div>
<p>모의 학생 01의 점수와 코드가 함께 바뀝니다. 미제출 학생의 합계는 비워 둡니다.</p>
<div class="pair-row" id="pair-latest" aria-current="true"><div><strong>최신 제출</strong><span>3차 코드 · 60점</span></div>
<a class="btn" href="samples/semester-latest.csv" download>최신 제출 CSV</a>
<a class="btn" href="samples/semester-latest.zip" download>최신 제출 ZIP</a></div>
<div class="pair-row" id="pair-best"><div><strong>공개 최고점</strong><span>2차 코드 · 100점</span></div>
<a class="btn" href="samples/semester-best.csv" download>공개 최고점 CSV</a>
<a class="btn" href="samples/semester-best.zip" download>공개 최고점 ZIP</a></div>
<p>같은 줄의 CSV와 ZIP을 저장하고 <a href="Autograde-Semester-Check.html">대조 도구 열기</a>에서 두 파일을 선택하세요.
실제 정산 시에는 포털의 <strong>학기 과제 정산</strong>에서 두 파일과 전용 대조 도구를 함께 받아야 서버 원본과 비교할 수 있습니다.</p>
</section>"""

SWITCH = """
const rules = document.querySelectorAll("button[data-policy]");
function reflectPolicy(best) {
  for (const choice of rules) choice.setAttribute("aria-pressed", String((choice.dataset.policy === "best") === best));
  for (const key of ["second","third","pair-best","pair-latest"]) {
    if (["second","pair-best"].includes(key) === best) id(key).setAttribute("aria-current","true");
    else id(key).removeAttribute("aria-current");
  }
  id("decision").textContent = best ? "2차 제출 · 100점" : "3차 제출 · 60점";
  id("pair-link").textContent = (best ? "공개 최고점" : "최신 제출") + " 자료 보기 ↓";
}
for (const rule of rules) rule.onclick = () => {
  const best = rule.dataset.policy === "best";
  reflectPolicy(best);
  // Preserve only the chosen example on Back, never a real class or file.
  history.replaceState({best}, "");
};
reflectPolicy(history.state?.best === true);
window.addEventListener("hashchange", () => {
  if (typeof history.state?.best === "boolean") reflectPolicy(history.state.best);
  else history.replaceState({best: id("second").hasAttribute("aria-current")}, "");
});
"""

STYLE = """
nav{gap:16px}nav a{font-size:14px}
h1{font-size:clamp(30px,3.5vw,46px);margin:0 0 12px;line-height:1.22}
h2{font-size:clamp(21px,2.1vw,26px)}.hero h2{font-size:clamp(26px,3.5vw,39px);line-height:1.24;margin:0 0 14px}
.hero{border-top:1px solid var(--line);padding:28px 0}
.intro{display:flex;gap:20px;flex-wrap:wrap;align-items:center;justify-content:space-between;padding:38px 0 32px}
.intro .eyebrow{margin-bottom:8px}.tour{display:grid;gap:4px;text-align:center}.tour small{font-size:14px}
.workshop{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:14px 0 10px}
.activity{display:flex;flex-direction:column;gap:12px;background:var(--white);border:1px solid var(--line);border-radius:10px;padding:22px}
.activity h3{font-size:clamp(19px,1.6vw,22px);margin:0}.activity strong{color:var(--ink)}
.activity p:not(.muted){font-size:15px}.step{display:flex;justify-content:space-between;gap:6px;color:var(--brand);font-size:14px;font-weight:710}
.step span{color:var(--sub);font-weight:560}
.bottom{margin-top:auto;display:grid;gap:8px}.bottom a{width:100%;text-align:center}
.bottom .warning{font-size:14px!important;color:#8b460a;font-weight:620}
.attempts{list-style:none;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin:0;gap:6px;padding:0}
.attempts li{padding:7px 2px;text-align:center;color:var(--sub);font-size:14px;border-radius:6px;border:1px solid var(--line)}
.attempts b{display:block;font-size:19px;line-height:1.35;font-variant-numeric:tabular-nums;color:var(--ink)}
.attempts [aria-current]{background:var(--green);border-color:var(--good);color:var(--good)}
.attempts [aria-current] b,#decision{color:var(--good)}
.criteria{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.criteria button{padding:7px;font-size:15px}.selection .bottom{text-align:center;gap:0}#decision{font-weight:740}
#pair-link{display:flex;align-items:center;justify-content:center;font-size:14px;min-height:44px}
.separation{margin-bottom:26px}.pair-row{display:grid;grid-template-columns:minmax(0,1fr) repeat(2,165px);gap:12px;align-items:center;margin:14px 0;padding:12px 14px;border:1px solid var(--line);border-radius:8px}
.pair-row[aria-current]{border-color:var(--good);background:var(--green)}
.pair-row[aria-current] strong:after{content:" · 선택";font-size:14px;color:var(--good)}
.pair-row>div{display:flex;gap:15px;flex-wrap:wrap;align-items:center}
.pair-row span{font-size:15px;color:var(--sub)}.pair-row a.btn{text-align:center;padding:8px 4px;font-size:15px}
#legacy{margin-bottom:22px}.tour a.btn{color:var(--brand);border-color:var(--brand)}
@media(prefers-color-scheme:dark){.bottom .warning{color:#ffcc92}}
@media(max-width:1030px){.workshop{gap:10px}.activity{padding:15px}}
@media(max-width:880px){
  .workshop{grid-template-columns:minmax(0,1fr)}.intro{padding:24px 0}.activity{padding:20px}
  .tour{display:flex;flex-wrap:wrap;align-items:center;gap:10px}.activity h3{font-size:21px}
  nav{gap:2px 16px}nav a{padding:10px 0}header{padding:14px 0 8px}
}
@media(max-width:650px){
  .pair-row{gap:8px;grid-template-columns:repeat(2,minmax(0,1fr));padding:10px}.pair-row>div{grid-column:1/-1;gap:8px}
  .pair-row a.btn{font-size:14px}#legacy .flex{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  #legacy a.btn{font-size:14px;padding:9px 4px}#legacy .btn:last-child{grid-column:1/-1}
}
@media(max-width:420px){.activity{padding:16px}.hero .flex{grid-template-columns:minmax(0,1fr)}.intro{gap:14px}}
"""


def _hash(block):
    return "sha256-" + b64encode(sha256(block.encode("utf-8")).digest()).decode("ascii")


def _welcome(raw: bytes) -> bytes:
    page = raw.decode("utf-8")
    head, tail = page.split("<header>")
    _, body = tail.split("<main>")
    hero, below = body.split('<section class="demo" id="flow">')
    before, rest = hero.split('<div class="flex start-actions">')
    _, aside = rest.split('<aside class="example"')
    before = (before.replace('<section class="hero">', '<section class="hero" id="bicycle">')
              .replace("<h1>", "<h2>").replace("</h1>", "</h2>")
              .replace("Python 3.12　 /　조건문과 정수 나눗셈", "두 번째 실습　/　조건문과 정수 나눗셈"))
    lab = (before + '<div class="flex"><a class="btn cta" href="Autograde-Python-Teaching.html">'
           '직접 실행하고 채점하기</a></div><p class="muted">예시 답안을 채점한 후 '
           '<strong>예시 코드 선택 → 수정본</strong>을 눌러 다시 채점하세요.</p></div><aside class="example"' + aside)
    below = (below.replace('<section id="export">', '<section id="legacy">')
             .replace("모든 학생의 제출물을 한 번에", "자전거 과제 · 수정 전후 제출물")
             .replace("모의 학생 3명 · 과제 1개 · 최신 제출 기준", "기존 예시 · 파일별 검증값 없음")
             .replace('location.hash="export";document.querySelector("#export a")',
                      'location.hash="legacy";document.querySelector("#legacy a")')
             .replace("기관 설치 시험 · 모의 수업", "이전 버전 시험 기록 · R10.38"))
    page = (head.replace("Python 수업 시연 · 자전거 대여료", "Python 수업 시연 · 출제부터 정산까지") +
            HEADER + "<main>" + INTRO + SAMPLES + lab + '<section class="demo" id="flow">' + below)
    for tag, extra in [("style", STYLE), ("script", SWITCH)]:
        _, body = page.split(f"<{tag}>")
        updated, _ = body.split(f"</{tag}>")
        old = _hash(raw.decode().split(f"<{tag}>")[1].split(f"</{tag}>")[0])
        if page.count(old) != 1:
            raise ValueError("교수자 화면의 실행 정책을 확인하세요.")
        page = page.replace(f"</{tag}>", extra + f"</{tag}>").replace(old, _hash(updated + extra))
    return page.encode("utf-8")


def samples(checker: bytes) -> dict[str, bytes]:
    """Only decode the exact public class. Never accept a user-supplied gradebook."""
    if len(checker) != CHECKER_SIZE or sha256(checker).hexdigest() != CHECKER_SHA256:
        raise ValueError("검토된 모의 분반용 대조 도구를 선택하세요.")
    options, _ = json.JSONDecoder().raw_decode(checker.decode().split("\nconst settings=", 1)[1])
    if set(options) != {"examples"} or set(options["examples"]) != PAIRS:
        raise ValueError("모의 분반 예제 구성을 확인하세요.")
    return {"samples/semester-" + name: b64decode(data, validate=True)
            for name, data in options["examples"].items()}


def bundle(teacher: Path, checker: Path) -> bytes:
    source = delivery._read(teacher.absolute(), delivery.RELEASES[PREVIOUS]["instructor"][1])
    delivery._entry("instructor", source, PREVIOUS)
    page = delivery._read(checker.absolute(), CHECKER_SIZE)
    additions = samples(page)
    with zipfile.ZipFile(BytesIO(source)) as package:
        if sorted(package.namelist()) != sorted(delivery.PREVIEWS[PREVIOUS]):
            raise ValueError("교수자 시연 ZIP의 파일 구성이 일치하지 않습니다.")
        files = {name: package.read(name) for name in package.namelist()}
    files["START-HERE.html"] = _welcome(files["START-HERE.html"])
    files[CHECKER] = page
    files.update(additions)
    return delivery._pack_preview(files)


def build(teacher: Path, checker: Path, output: Path):
    output = output.absolute()
    if output.name != OUTPUT or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("새 교수자 ZIP 경로와 파일명을 확인하세요.")
    data = bundle(teacher, checker)
    entry = delivery._entry("instructor", data, RELEASE)
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(data)
    return entry


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--teacher", type=Path, required=True)
    parser.add_argument("--checker", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.teacher, args.checker, args.output), ensure_ascii=False))
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
