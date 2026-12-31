"""Make the offline teaching walkthrough from check_first_course's synthetic screenshots only."""
import argparse
import base64
import html
from pathlib import Path
import struct

# No authentication, code issuance or account recovery screens may be included.
STEPS = (
    ("grant", "기관 관리자", "담당 교수자 지정", "교수자에게 분반을 배정합니다",
     "교과목과 첫 분반을 만든 뒤 분반 홈에서 <b>담당 교수자 배정</b>을 엽니다. "
     "교수자 개인 계정을 만들고 <b>담당 분반 추가</b>에서 계정과 분반을 고릅니다. "
     "인증을 마치면 담당 교수자는 다시 로그인합니다.",
     "관리자와 교수자의 비밀번호, 인증 앱 설정, 복구 코드는 화면에 공유하지 마세요."),
    ("prepare", "담당 교수자", "수업 준비", "수업을 열기 전에 준비 상태를 봅니다",
     "준비 중인 분반의 첫 화면에서 <b>수강 명단 등록</b>을 선택합니다. "
     "학번을 한 줄에 하나씩 적은 UTF-8 CSV를 올립니다. 앞에 0이 있다면 스프레드시트에서 텍스트 형식으로 저장하세요."
     "<pre><code>학번\n0012701\n0012702</code></pre>",
     "이 예시는 포털 개인 계정을 사용합니다. 외부 명단 연동을 쓰는 분반은 학번과 이메일을 함께 등록합니다."),
    ("roster", "담당 교수자", "명단 검토", "추가할 학생과 제외할 학생을 확인합니다",
     "미리보기에서 <b>새 학번 2명</b>과 중복·제외 인원을 확인하고 <b>검토한 명단 반영</b>을 누릅니다. "
     "수업을 열 준비가 되었으면 운영 상태에서 확인란을 선택하고 <b>수업 운영 시작</b>을 누릅니다.",
     "운영을 시작하면 준비 중으로 되돌릴 수 없습니다. 다른 사람이 먼저 수업 상태를 바꾸면 최신 명단을 다시 검토하세요."),
    ("invite", "담당 교수자", "초대 안내", "학생에게 이 분반의 링크를 보냅니다",
     "분반 홈에서 <b>학생 초대 링크와 수강 안내</b>를 엽니다. <b>수강 안내 복사</b>로 수업명과 분반, "
     "가입 방법을 함께 전달할 수 있습니다. 복사가 차단되면 자동 선택된 내용을 직접 복사하세요.",
     "이미지 속 주소는 시연용입니다. 127.0.0.1은 같은 컴퓨터에서만 열립니다. 수업 전 학생 PC에서 기관 포털의 주소를 확인하세요."),
    ("join", "학생과 교수자", "수강 신청", "신청할 분반을 학생이 직접 확인합니다",
     "학생 전용 브라우저에서 초대 링크를 열고 회원가입하거나 로그인합니다. "
     "수업명과 학기·분반을 확인한 뒤 <b>이 수업 수강 신청</b>을 누릅니다. "
     "교수자는 <b>학생 명단 관리</b>에서 신청자 본인을 확인하고 일회용 코드를 개별 전달합니다. 학생은 15분 안에 계정을 활성화합니다.",
     "수강 허용 명단이 2명이고 한 사람만 활성화했다면 분반 홈에는 ‘등록 2명’, ‘이용 가능 1명’이 표시됩니다."),
    ("access", "담당 교수자", "과제 공개", "브라우저에서 실습하고 제출하게 합니다",
     "<b>새 과제 만들기 → 덧셈 초안 만들기</b>를 선택합니다. 문제와 마감을 검토한 뒤 저장된 버전을 검증합니다. "
     "정답 100점, 검증용 오답 60점을 확인하고 과제를 공개합니다. "
     "<b>브라우저 실습 설정</b>에서 연습 ZIP과 웹 공식 제출을 모두 허용합니다.",
     "‘브라우저 실습 준비 완료 · 2/2’가 표시되면 별도 IDE 설치 없이 학생 포털에서 실습할 수 있습니다."),
    ("hint", "학생", "첫 제출", "예제가 맞았는데 왜 60점일까요?",
     "두 정수의 합을 구하는 과제입니다. <b>브라우저에서 실습</b>을 열어 다음 답안을 실행하고 공식 제출합니다."
     "<pre><code>x, y = map(int, input().split())\nprint(abs(x + y))</code></pre>"
     "공개 예제는 통과합니다. 결과에서 <b>평가 항목·수정 힌트 보기</b>를 열고 부호에 대한 힌트를 읽습니다.",
     "학생에게 질문해 보세요. 두 수의 합이 음수라면 abs 함수가 출력값을 어떻게 바꿀까요?"),
    ("result", "학생", "수정과 재제출", "한 줄을 고치고 두 점수를 비교합니다",
     "<b>과제로 돌아가기 → 작성한 코드 이어서 실습</b>으로 돌아가 마지막 줄을 바꿉니다."
     "<pre><code>print(x + y)</code></pre>"
     "예제 실행 후 공식 제출할 코드를 확인하고 다시 제출합니다. 결과에서 이번 제출, 이전 최고점, 증감을 함께 확인합니다.",
     "이번 제출은 100점, 이전 최고점은 60점입니다. 첫 시도에 비해 40점 올랐습니다."),
    ("class", "담당 교수자", "수업 결과", "같은 학생이 두 번 제출했습니다",
     "교수자 창에서 해당 과제의 결과를 엽니다. <b>제출 학생 1명</b>과 그 학생의 최신 점수를 확인합니다. "
     "과제의 제출 이력에서 첫 답안과 수정 답안을 비교해 보세요.",
     "두 번 제출한 한 학생입니다. 아직 신청하지 않은 명단의 다른 학생과 구분하세요."),
)

# The optional rehearsal follows the same opening and grading sequence.
# Replace the original join/access pair with the full enrollment and setup flow.
READINESS_STEPS = STEPS[:4] + (
    ("join", "학생과 교수자", "수강 신청", "학생이 초대받은 분반을 확인합니다",
     "학생은 초대 링크를 열어 가입하거나 로그인합니다. 수업명과 학기·분반이 맞으면 <b>이 수업 수강 신청</b>을 누릅니다. "
     "본인 확인이 필요하면 교수자가 <b>학생 명단 관리</b>에서 신청자를 확인하고 일회용 코드를 개별 전달합니다.",
     "학생은 자신의 화면에서 코드를 입력하고 ‘계정 활성화’를 누릅니다. 코드를 수업 화면이나 단체 대화방에 공유하지 마세요."),
    ("connections", "담당 교수자", "수강 연결", "두 명 중 한 명이 수업을 이용할 수 있습니다",
     "분반 홈의 <b>현재 명단 2명 중 1명 이용 가능</b>을 확인하세요. "
     "<b>명단 확인 필요 1명 보기</b>를 누르면 현재 명단에서 수강 연결을 확인할 학생만 표시됩니다.",
     "명단에 학번을 등록한 뒤 학생이 수강 신청과 본인 확인을 마쳐야 이 분반의 과제를 열 수 있습니다."),
    ("waiting", "담당 교수자", "가입 안내", "아직 가입하지 않은 학생에게 안내합니다",
     "<b>현재 명단 · 확인 필요</b>로 좁혀진 수강생 목록에서 <b>이용 상태</b>와 <b>다음 조치</b>를 함께 읽으세요. "
     "이 예시에는 ‘회원 가입 필요’인 한 명만 남습니다. 해당 학생에게 분반 초대 링크와 가입 방법을 개별 안내하세요.",
     "학생마다 필요한 조치가 다를 수 있습니다. ‘상태 상세’를 열어 이유를 확인하세요. 실제 수강생 목록은 강의 화면에 띄우지 마세요."),
    ("browser-needed", "담당 교수자", "과제 공개", "덧셈 과제를 공개하고 실습 설정을 엽니다",
     "분반 홈에서 <b>새 과제 만들기 → 덧셈 초안 만들기</b>를 선택합니다. 문제와 마감을 검토하고 검증을 실행합니다. "
     "정답 100점과 오답 60점을 확인한 뒤 기본 설정으로 공개하세요. "
     "분반 홈의 <b>Python 브라우저 실습</b>에서 과제 제목을 확인하고 <b>실습 설정</b>을 누릅니다.",
     "‘설정 확인 1개’는 브라우저 실습에 필요한 권한을 확인할 과제가 한 개라는 뜻입니다. IDE로만 제출받을 때는 그대로 두세요."),
    ("access", "담당 교수자", "실습 권한", "연습 파일 배포와 공식 제출을 모두 허용합니다",
     "시작 코드와 공개 예제를 <b>연습 ZIP</b>으로 공유할지, <b>웹 공식 제출</b>을 성적에 반영할지 각각 확인합니다. "
     "이 실습에서는 두 항목을 선택하고 <b>브라우저 실습 허용</b>을 누릅니다. "
     "<b>브라우저 실습 준비 완료 · 2/2</b>가 표시되면 <b>학생 수령 안내 확인</b>을 엽니다.",
     "이미 받은 ZIP은 회수할 수 없습니다. 학생에게 공개할 자료를 먼저 확인하세요."),
    ("browser-ready", "담당 교수자", "준비 확인", "분반 홈에서 두 권한을 다시 확인합니다",
     "분반 홈으로 돌아와 <b>연습 ZIP 배포와 웹 공식 제출이 모두 허용</b>되었다는 안내를 확인하세요. "
     "이제 학생은 과제 링크에서 <b>브라우저에서 실습</b>을 선택해 코드를 작성하고 제출할 수 있습니다.",
     "아직 ‘설정 확인’이 보이면 해당 과제의 ‘실습 설정’을 다시 여세요. 연습 ZIP은 ‘배포 중’, 웹 공식 제출은 ‘허용 중’인지 확인합니다."),
) + STEPS[6:]


def screenshot(root, key, width):
    path = root / f"{key}-{width}.png"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 3_000_000:
        raise ValueError(path.name)
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(path.name)
    w, h = struct.unpack(">II", data[16:24])
    if not (0 < w <= width and 0 < h < 4000):
        raise ValueError(path.name)
    return "data:image/png;base64," + base64.b64encode(data).decode(), w, h

STYLE = """
:root{--paper:#f6f8fa;--fg:#10263a;--ink:#40566a;--line:#cbd6de;--accent:#075a54;
--tag:#d1f8ec;--blue:#2350ae;--wash:#e9f0f8}
*{box-sizing:border-box}body{font:17px/1.7 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;
word-break:keep-all;overflow-wrap:anywhere;background:var(--paper);color:var(--fg);margin:0}
header{background:#0c2638;color:white}header>div,nav,main,footer{margin:auto;width:min(1180px,90%)}
header>div{padding:38px 0 52px}.brand{font-weight:760;display:flex;align-items:center;justify-content:space-between}
.brand span{border:1px solid #96bdcc;border-radius:4px;padding:4px 11px;font-size:.8rem}
header p{color:#d4e8ed;margin:0}header h1{margin:38px 0 10px;font-size:clamp(2.1rem,4vw,3.7rem);letter-spacing:-.05em;
line-height:1.2}header em{color:#87efd1;font-style:normal}h2,h3{letter-spacing:-.03em;line-height:1.35;margin:16px 0}
h2{font-size:clamp(1.5rem,2.1vw,2.1rem)}nav{padding:32px 0 38px}
nav ol{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;margin:0;padding:0;
border:1px solid var(--line);background:var(--line);list-style:none}
a{color:var(--blue);text-underline-offset:4px}nav li a{display:flex;align-items:center;min-height:54px;padding:12px 18px;
gap:14px;text-decoration:none;background:white;color:var(--fg);font-weight:650}
nav a:hover{background:var(--tag)}a:focus-visible{outline:3px solid #bd5600;outline-offset:3px}
nav span,.number{font-variant-numeric:tabular-nums;color:var(--accent);font-weight:720}nav p{margin:12px 0 0;color:var(--ink);font-size:.91rem}
section{padding:42px 0;border-top:1px solid var(--line);scroll-margin-top:10px}
.layout{display:grid;grid-template-columns:minmax(300px,4fr) minmax(0,6fr);gap:5%;align-items:start}
.layout>div{min-width:0}section:target{border-top:3px solid var(--accent)}section:target .number{background:var(--tag)}
.number{padding:6px 12px;background:#e2f1ed;display:inline-block;font-size:.9rem;border-radius:3px}
p{margin:0 0 18px}section p{color:var(--ink)}b{color:var(--fg)}
aside{background:var(--wash);border-left:3px solid var(--blue);padding:14px 18px;font-size:.95rem}
figure{margin:0;background:#fff;border:1px solid var(--line);padding:12px}
figcaption{font-size:.82rem;color:var(--ink);text-align:center;margin-top:9px}
img{display:block;max-width:100%;height:auto;margin:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;
font:15px/1.65 ui-monospace,Menlo,Consolas,monospace;background:#112a40;color:#bdf5dd;padding:15px}
.links{display:flex;gap:20px;flex-wrap:wrap;margin:18px 0 0;font-size:.91rem}
.links a{padding:9px 0}footer{padding:18px 0 42px;border-top:1px solid var(--line);font-size:.9rem;color:var(--ink)}
@media(max-width:900px){.layout{display:block}figure{margin-top:16px}section{padding:28px 0}}
@media(max-width:620px){nav ol{grid-template-columns:repeat(2,minmax(0,1fr))}nav li:last-child{grid-column:1/-1}nav li a{padding:10px 8px;
font-size:14px;gap:6px}header>div{padding:20px 0 30px}header h1 em{display:block;margin-top:8px}
body{font-size:16px}figure{padding:4px}header h1{margin-top:25px}.links a{padding:10px 0}}
@media(max-width:355px){nav ol{grid-template-columns:1fr}}
@media print{.links,nav{display:none}header,header p,header em{background:white;color:#122d40}
section{break-before:page;padding-top:5mm}.layout{display:block}figure{border:0}img{max-height:55vh}}
"""

READINESS_STYLE = """
nav li:last-child{grid-column:1/-1}.zoom{display:none}
@media screen and (min-width:901px){
  @supports selector(:has(*)){
    .zoom{display:inline-flex;align-items:center;gap:6px;min-height:44px;margin-left:16px;color:var(--blue);cursor:pointer}
    .zoom input{width:16px;height:16px}
    .layout:has(.zoom input:checked){display:block}
    .layout:has(.zoom input:checked)>div{max-width:78ch;margin-bottom:20px}
  }
}
"""


def build(root, output, *, readiness=False):
    steps = READINESS_STEPS if readiness else STEPS
    start = "browser-needed" if readiness else "access"
    labels = {}
    menu, sections = [], []
    for index, (key, role, name, title, description, note) in enumerate(steps, 1):
        compact, cw, ch = screenshot(root, key, 375)
        large, w, h = screenshot(root, key, 1366)
        menu.append(f'<li><a href="#{key}"><span>{index:02d}</span>{name}</a></li>')
        labels[key] = f"{index:02d} {name}"
        advance = (f'<a href="#{steps[index][0]}">다음 · {steps[index][2]} →</a>'
                   if index < len(steps) else '<a href="#hint">첫 제출과 비교하기</a>')
        zoom = (f'<label class="zoom"><input type="checkbox" aria-label="{name} 화면 크게 보기">화면 크게 보기</label>'
                if readiness else "")
        sections.append(f"""<section id="{key}" aria-labelledby="heading-{key}">
<div class="layout"><div><span class="number">{index:02d} &nbsp; {role}</span>
<h2 id="heading-{key}">{title}</h2><div>{description}</div><br><aside>{note}</aside></div>
<figure><picture><source media="(max-width: 620px)" width="{cw}" height="{ch}" srcset="{compact}">
<img width="{w}" height="{h}" src="{large}" alt="{html.escape(name)} 단계의 {role} 화면"></picture>
<figcaption>{role} 화면 · {name}{zoom}</figcaption></figure></div>
<div class="links"><a href="#steps">목차로</a>{advance}</div></section>""")
    style = STYLE + READINESS_STYLE if readiness else STYLE
    page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>첫 Python 수업 · Autograde</title>
<style>{style}</style></head><body>
<header><div><div class="brand">Autograde <span>교수자 시연 가이드</span></div>
<h1>첫 Python 수업 <em>60점에서 100점까지</em></h1>
<p>학생이 예제를 통과한 뒤에도 놓친 조건을 찾아 답안을 고치는 과정을 살펴보세요.</p></div></header>
<nav id="steps" aria-label="단계별 목차"><ol>{''.join(menu)}</ol>
<p>수업이 준비되어 있다면 <a href="#{start}">{labels[start]}</a>부터,
학생 피드백만 보려면 <a href="#hint">{labels["hint"]}</a>부터 시작하세요.</p></nav>
<main>{''.join(sections)}</main>
<footer>Autograde · 기관 평가용 안내서<br>
시험 분반과 합성 계정으로 촬영한 화면입니다. 그림 속 버튼과 URL은 예시이며, 이 파일은 서버에 접속하지 않습니다.</footer>
</body></html>"""
    with output.open('x', encoding='utf-8') as stream:
        stream.write(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--readiness", action="store_true",
                        help="Include enrollment and browser setup screens from check_first_course.py --readiness")
    args = parser.parse_args()
    build(args.evidence, args.output, readiness=args.readiness)
