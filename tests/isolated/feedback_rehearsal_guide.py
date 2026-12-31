"""Build a self-contained walkthrough from this trial's synthetic screenshots."""
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

STEPS = (
    ("desk-1366", "수업 시작", "같은 60점, 어디서 틀렸을까요?",
     "수업 전환 창에서 ‘교수자’를 선택하고 자전거 대여료 과제의 ‘테스트 3’에서 ‘실패 3명’을 엽니다. 세 학생 모두 무료 시간 30분을 막 넘긴 경우를 틀렸습니다. ‘공통 피드백 작성’을 누르세요."),
    ("compose", "대상 선택", "3명 중 2명에게만 힌트 주기",
     "‘공통 피드백 작성’에서 990001과 990002만 선택합니다. 수업 전환 창에서 ‘예시 복사’를 누르고 두 학생에게 보낼 힌트를 붙여 넣습니다."),
    ("confirm", "공개 전 확인", "분반과 두 학번을 다시 확인합니다",
     "‘미리보기’에서는 학생에게 보이지 않습니다. 명단과 내용을 확인한 뒤 ‘2명에게 공개’를 누릅니다. 다른 답안이 들어왔다면 최신 명단에서 다시 선택합니다."),
    ("student", "학생의 확인", "학생 A만 피드백 확인을 알렸습니다",
     "학생 A의 ‘내 점수’에서 ‘교수자 피드백 보기’를 열고 ‘확인했어요’를 누릅니다. B에게는 같은 힌트가 보이고, 선택하지 않은 C에게는 보이지 않습니다. 확인 응답은 점수에 영향을 주지 않습니다."),
    ("retry", "재제출", "A의 최신 점수 100점, 이전 최고 60점",
     "A가 코드를 수정해 다시 제출했습니다. B와 C의 기록은 바뀌지 않았습니다. A는 공식 제출 이력에서 버전 1의 피드백과 확인 기록을 다시 볼 수 있습니다."),
)

FOLLOWUP = (
    ("followup-1366", "교수자 확인", "다음에 도울 학생은 누구일까요?",
     "교수자 창에서 ‘피드백 이후 변화’를 누릅니다. A는 60점에서 100점으로 올랐고 테스트 3과 4를 통과했습니다. ‘재제출 대기’를 누르면 B만 남습니다. C는 피드백을 받지 않아 여기에는 나오지 않습니다."),
    ("followup-comparison", "코드 비교", "어떤 코드가 점수를 바꿨을까요?",
     "‘피드백 대상’을 눌러 전체로 돌아오고 A의 ‘코드 비교’를 엽니다. 초과 시간을 10으로 나눈 나머지가 있을 때 요금을 한 구간 더 부과합니다. 40분과 41분의 요금이 왜 다른지 학생에게 설명해 보도록 하세요."),
)

GUIDED = (
    ("guided-comparison", "입력 비교", "왜 첫 답안은 40분과 41분의 요금이 같을까요?",
     "학생 A의 첫 답안은 무료 30분을 넘긴 시간을 10으로 나눈 몫만 셉니다. 41분을 빌리면 11분이 초과되는데, 마지막 1분이 계산에서 빠집니다."),
    ("guided-correction", "코드 수정", "남은 1분도 한 구간으로 계산하기",
     "학생 A의 편집기에서 blocks를 계산하는 줄과 return 사이에 아래 두 줄을 넣습니다. if는 return과 같은 위치에서 시작하고, 그 안의 줄은 공백 네 칸을 더 들여씁니다."),
)

CORRECTION = "    if extra_minutes % 10 != 0:\n        blocks += 1"

DESK = (
    ("review-form", "직접 실습 기록", "교수님이 직접 해 보신 단계는 어디까지인가요?",
     "관찰에 동의하신 경우에만 진행자가 기록합니다. 수업 전환 창의 ‘단계별 안내 표시’를 끄고 교수님께 같은 과정을 부탁하세요. 안내가 필요했다면 ‘도움 후 완료’, 관찰하지 못한 단계는 ‘미기록’입니다. 서버는 수업 상태만 확인합니다. 다른 답안을 제출하기 전에 기록을 저장하고, 보관할 경우 ‘받은 파일 → 교수자’에서 시연 폴더 밖으로 복사하세요."),
    ("third-submission", "점수 해석", "다시 60점을 받았는데 왜 ‘변동 없음’일까요?",
     "세 학생이 60점 → 100점 → 60점을 받는 추가 시험입니다. A의 최신 점수는 3차 60점이고 이전 최고는 2차 100점입니다. 피드백을 받은 1차 60점과 최신 점수가 같아 ‘변동 없음’으로 표시됩니다. B는 피드백을 확인하지 않고 제출했고, C는 처음부터 피드백을 받지 않았습니다."),
)

PERMISSIONS = (
    ("permissions", "웹 실습 권한", "과제 공개 후 학생이 실습하고 제출할 수 있나요?",
     "검증을 마친 과제를 공개하고 수업 전환 창에서 ‘새 과제로 전환’을 누릅니다. 허용이 필요한 항목이 있으면 ‘웹 실습 권한 설정’을 눌러 선택한 과제의 설정으로 이동합니다. 제목과 미제출 인원을 확인하세요."),
)

ASSIGNMENT = (
    ("studio", "직접 출제", "두 번째 과제 만들기",
     "새 모의 수업에서 시작합니다. 수업 전환 창에서 ‘과제 만들기’를 누르세요. 자전거 예제의 제목을 ‘2주차 · 자전거 이용료’로 고치고 ‘모의 채점 열기 → 세 코드 실행’을 누릅니다. 정답, 오답, 학생에게 줄 시작 코드의 결과를 비교하세요."),
    ("prepared", "ZIP 연결", "방금 만든 교수자용 파일 선택하기",
     "‘학생용 문제 확인’을 열고 정답이나 비공개 테스트가 보이지 않는지 검토합니다. 확인한 뒤 ‘교수자용 ZIP 받기’를 누르고 수업 전환 창에 돌아와 ‘방금 만든 ZIP 검토’를 누르세요. 학생에게는 학생용 연습 ZIP만 전달합니다."),
    ("zip-review", "검토", "마감과 결과 공개 기준 확인하기",
     "미래 마감을 정한 뒤 ‘저장 전 확인’을 누르세요. 테스트 수, 연습 예제와 배점이 맞으면 ‘비공개 초안으로 가져오기’를 누릅니다. 연결이 끊겼다면 같은 탭에서 ‘저장 여부 확인’을 눌러 기존 초안을 먼저 찾으세요."),
    ("setup-ready", "공개", "학생에게 브라우저 실습 허용하기",
     "초안의 코드를 검토하고 검증에 통과하면 직접 공개합니다. 과제 관리에서 연습 ZIP 배포와 웹 공식 제출을 모두 허용하고 2/2를 확인하세요."),
    ("lesson-1366", "과제 전환", "같은 학생의 두 과제 비교하기",
     "수업 전환 창에서 방금 공개한 과제를 선택하고 학생 A로 실습합니다. 공식 제출 뒤 A가 100점이고 B와 C는 미제출입니다. 처음 과제를 다시 선택하면 세 학생의 원래 60점이 보입니다. 과제와 역할을 오가도 열어 둔 편집 창은 유지됩니다."),
)

INSTRUCTIONS = {
    "guided-comparison": (
        "<ol><li>학생 A의 점수 화면에서 ‘과제로 돌아가기’를 누르고 ‘서버 제출본으로 이어서 실습’을 엽니다.</li>"
        "<li>‘교수자 피드백 보기’로 앞서 확인한 버전 1의 힌트를 다시 읽습니다. 다시 확인을 알릴 필요는 없습니다.</li>"
        "<li>‘입력 비교’에서 입력 A에 <b>40</b>, 입력 B에 <b>41</b>을 넣고 ‘비교 실행’을 누릅니다.</li></ol>"
        "<p class='outputs'><b>수정 전</b><span>입력 A · 40분 → 500원</span><span>입력 B · 41분 → 500원</span></p>"
    ),
    "guided-correction": (
        f'<pre aria-label="추가할 Python 코드"><code>{escape(CORRECTION)}</code></pre>'
        "<p class='outputs'><b>다시 ‘비교 실행’</b><span>입력 A · 40분 → 500원</span><span>입력 B · 41분 → 1,000원</span></p>"
        "<ol><li>‘공개 예제 3개’를 선택하고 ‘예제 실행’을 눌러 세 예제의 통과 여부를 확인합니다. 여기까지는 점수가 바뀌지 않습니다.</li>"
        "<li>‘제출 전 확인하기’를 누르고 코드와 과제명을 확인합니다. 확인란에 체크한 뒤 ‘이 코드로 공식 제출’을 누릅니다.</li></ol>"
    ),
}

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Autograde · Python 수업 시연 안내</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1200px;padding:0 4vw 40px;color:#132c49;font:16px/1.6 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.7rem;padding:1rem 0}
strong{font-size:1.3rem;color:#1854ad}header span,small{color:#196652;font-weight:650}
nav{display:flex;flex-wrap:wrap;gap:.4rem;background:white;padding:8px 0;border-block:1px solid #d5dfeb;z-index:1}
a{padding:.52rem .65rem;border-radius:5px;text-decoration:none;color:#164990;background:#edf4fe;font-weight:650;min-height:44px}
a:hover,a:focus-visible{color:white;background:#164990}h1{font-size:clamp(1.4rem,3vw,2rem);margin:.6rem 0}
h2{font-size:clamp(1.3rem,2.5vw,1.8rem);margin:.35rem 0}p{margin:0 0 1em;color:#39536a}
section{padding:1.6rem 0;border-top:1px solid #d5dfeb}
ol{padding-inline-start:1.5rem}li+li{margin-top:.4rem}
pre{background:#122c48;color:white;overflow:auto;padding:1rem;line-height:1.6;border-radius:6px}
.outputs{display:flex;flex-wrap:wrap;gap:.35rem 1.5rem;background:#edf8f4;color:#135644;padding:.7rem 1rem;font-variant-numeric:tabular-nums}
figure{margin:0}figcaption{display:flex;align-items:center;justify-content:space-between;gap:.6rem;flex-wrap:wrap}
label{display:inline-flex;align-items:center;gap:.5rem;min-height:44px;color:#164990;cursor:pointer}
input{width:1.1rem;height:1.1rem;accent-color:#164990}
.photo{overflow:auto;max-height:72vh;margin-top:.5rem;outline-offset:2px}
img{display:block;max-width:100%;height:auto;max-height:70vh;margin:auto;border:1px solid #cad6e2}
figure:has(input:checked) img{max-width:none;max-height:none}
.photo:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid #196652;outline-offset:2px}
@media(min-width:72rem){nav{position:sticky;top:0}a{flex:none}section{scroll-margin-top:9rem}}
@media(max-width:710px){a{padding:.5rem}pre{padding:.6rem;font-size:.8rem}}
@media print{header,nav,aside,figcaption{display:none}section{border:0;break-inside:avoid}section+section{break-before:page}pre{color:black;background:none}img,figure:has(input:checked) img{max-width:100%;max-height:55vh}}
</style><header><strong>Autograde</strong><span>Python 수업 · 모의 계정으로 촬영한 화면</span></header>
<aside><h1>오답에서 다음 제출까지</h1>
<p>모의 학생 3명의 오답을 살펴보고, 힌트를 받은 학생의 코드와 점수가 어떻게 달라지는지 확인합니다. 이 안내는 인터넷 없이 열립니다.</p>
<p><b>직접 실습하기</b>　준비된 Mac에서 Docker Desktop을 켜고 설치 폴더의 <b>피드백 수업 시작.command</b>를 더블클릭하세요. Chrome과 터미널을 열어 두세요. 학생 창에 선택 안내가 나오면 ‘나중에 선택’을 누르세요.</p>
<p><b>마치기</b>　수업 전환 창에서 ‘시연 종료’ → ‘종료하고 삭제’를 선택합니다. 임시 수업은 사라지고 직접 저장한 파일은 남습니다.</p></aside>
"""


# Each scene uses a capture from the same completed, synthetic three-seat trial.
RECIPIENTS = (
    ("compose", "힌트 보내기", "같은 60점도 같은 이유로 틀렸을까요?",
     "세 학생 모두 무료 시간을 초과한 대여료를 잘못 계산했습니다. 교수자는 ‘답안 확인’에서 학생별 코드를 살펴봅니다. A와 B에게만 40분과 41분의 요금을 비교해 보라는 힌트를 보냅니다.",
     "답안은 새 탭에서 열립니다. 작성 중인 문구는 그대로 두고 학생별 풀이를 확인한 뒤 미리보기에서 두 학번과 내용을 확인합니다."),
    ("focus-waiting", "대상 확인", "힌트를 받은 두 학생만 보기",
     "공개를 마치고 ‘이번 대상 2명 확인’을 열었습니다. 아직 두 학생 모두 새 답안을 내지 않았습니다. C는 이 안내를 받지 않았습니다.",
     "990001은 A, 990002는 B입니다. ‘확인 응답 없음’은 확인 버튼을 누르지 않았다는 뜻입니다. 메시지를 읽지 않았다고 단정할 수 없습니다."),
    ("focus-1366", "재제출", "누가 테스트 3을 통과했을까요?",
     "A가 안내를 확인하고 수정한 코드를 공식 제출했습니다. 교수자가 ‘새로고침’을 눌렀을 때의 화면입니다. ‘해당 항목 통과’와 ‘재제출 대기’를 비교하세요.",
     "A가 60점에서 100점으로 올라 테스트 3을 통과했습니다. B는 아직 재제출 전입니다. 다른 테스트에서 점수가 오르더라도 테스트 3에서 또 틀리면 ‘다시 살펴보기’에 남습니다."),
    ("followup-comparison", "코드 비교", "41분의 요금이 달라진 이유는 무엇일까요?",
     "교수자가 A의 피드백 당시 답안과 다음 제출본을 비교했습니다. 무료 시간 30분을 제외하면 40분 대여는 10분, 41분 대여는 11분이 남습니다.",
     "10으로 나눈 몫만 쓰면 두 경우 모두 500원입니다. 나머지가 있을 때 한 구간을 더하면 40분은 500원, 41분은 1,000원이 됩니다. 학생에게 50분과 51분도 설명해 달라고 해 보세요."),
    ("third-score", "학생 점수", "100점 뒤에 다시 60점이 나오면?",
     "A가 처음의 코드를 다시 제출한 장면입니다. 학생에게 보이는 최신 점수, 직전 버전과의 차이, 이전 제출 중 최고점을 구분해 보세요.",
     "최신 제출은 60점, 직전 제출보다 40점 하락했고, 이전 최고는 100점입니다. 어떤 점수를 성적에 반영할지는 수업 평가 기준에서 정합니다."),
    ("focus-repeat", "다음 지도", "다시 설명할 학생을 어떻게 찾을까요?",
     "모의 학생 세 명 모두 60점, 100점, 60점 순서로 제출했습니다. 교수자는 처음 피드백을 보낸 명단에서 ‘다시 살펴보기’를 엽니다.",
     "A와 B가 최신 답안에서 다시 테스트 3을 틀렸습니다. 처음 피드백을 받은 1차와 최신 3차는 모두 60점이라 증감은 0점입니다. 직전 2차와 비교한 학생 화면의 40점 하락과는 비교 기준이 다릅니다. C의 기록은 과제 전체에서 확인합니다."),
)


HISTORY = (
    ("history-1366", "다음 수업", "다시 로그인하면 지난번 두 학생을 어떻게 찾을까요?",
     "같은 교수자 계정으로 로그인합니다. ‘제출·채점 현황’에서 그 과제를 선택한 뒤 ‘피드백 이후 변화 → 내가 보낸 공통 피드백’을 엽니다. 공개 시각과 테스트 번호를 확인하고 ‘2명 변화 보기’를 누르세요.",
     "예전 탭의 링크는 새 로그인에서 열리지 않습니다. 내 기록에서 열면 지난번 A와 B의 피드백 당시 답안과 최신 제출을 비교할 수 있습니다. 공유 계정이나 기능 도입 전에는 이 기록이 남지 않습니다. 모의 수업을 종료하고 삭제하면 해당 수업의 기록도 사라집니다."),
)


def write_guide(screens: Path, target: Path, *, followup=False, guided=False, assignment=None, desk=False,
                recipients=False, history=False):
    if history and not recipients:
        raise ValueError("개인 교수자 기록은 이번 대상 안내에서만 사용할 수 있습니다.")
    steps = STEPS[:-1] + GUIDED + STEPS[-1:] if guided else STEPS
    if followup:
        steps += FOLLOWUP
    if desk:
        if not (guided and followup and assignment):
            raise ValueError("수업 전환 안내에는 직접 실습과 새 과제 화면이 모두 필요합니다.")
        steps += DESK
    page = PAGE
    if recipients:
        if followup or guided or assignment or desk:
            raise ValueError("이번 대상 사진은 별도 안내 파일로 생성하세요.")
        steps = RECIPIENTS + HISTORY if history else RECIPIENTS
        page = PAGE.split("<aside>", 1)[0].replace("Python 수업 시연 안내", "피드백 이후 변화") + (
            "<aside><h1>두 학생에게 힌트를 보낸 뒤</h1>"
            "<p>자전거 대여료를 계산하는 Python 수업입니다. 실제 채점기로 모의 답안 9건을 처리한 화면입니다. "
            "원하는 장면을 누르고 사진 아래에서 해설을 열어 보세요. 이 파일은 인터넷 없이 볼 수 있습니다.</p></aside>")
        css = ("details{margin:1rem 0;padding:.7rem 1rem;background:#edf8f4;color:#124b48}"
               "summary{cursor:pointer;font-weight:650;padding:.55rem 0}details p{margin:0 0 .65rem}"
               "summary:focus-visible{outline:3px solid #196652}nav{position:static}"
               "section{scroll-margin-top:.25rem}figcaption{margin-bottom:.45rem}")
        page = page.replace("</style>", css + "</style>")
        styles = page.split("<style>", 1)[1].split("</style>", 1)[0]
        digest = b64encode(sha256(styles.encode()).digest()).decode()
        page = page.replace("'unsafe-inline'", f"'sha256-{digest}'")
    first_count = len(steps)
    if assignment:
        steps += ASSIGNMENT[:3] + (PERMISSIONS if desk else ()) + ASSIGNMENT[3:]
        page = page.replace("피드백 수업 시작.command", "Python 수업 시작.command").replace(
            "이 안내는 인터넷 없이 열립니다.", f"{first_count+1}단계부터 새 과제를 만들어 채점합니다. 이 안내에는 비공개 채점 기준이 포함되어 있습니다. 교수자만 열어 보세요.").replace(
            "오답에서 다음 제출까지", "오답 지도부터 새 과제 출제까지").replace(
            "임시 수업은 사라지고 직접 저장한 파일은 남습니다.",
            "수업과 임시 다운로드가 함께 삭제됩니다. 필요한 자료는 ‘Finder에서 자료 열기 → 받은 파일’에서 다른 폴더로 먼저 복사하세요.")
    links, sections = [], []
    for index, (key, label, heading, text, *answer) in enumerate(steps, 1):
        source = assignment if index > first_count else screens
        raw = (source / (key + ".png")).read_bytes()
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(key)
        links.append(f'<a href="#p{index}">{index} {escape(label)}</a>')
        explanation = ''
        if answer:
            dest, title = (f'p{index + 1}', '다음 장면 →') if index < len(steps) else ('steps', '처음으로 ↑')
            explanation = (f'<details><summary>{escape(label)} 해설 보기</summary><p>{escape(answer[0])}</p></details>'
                           f'<a href="#{dest}">{title}</a>')
        sections.append(f'<section id="p{index}"><small>{index} / {len(steps)} · {escape(label)}</small>'
                        f'<h2>{escape(heading)}</h2><p>{escape(text)}</p>{INSTRUCTIONS.get(key, "")}'
                        f'<figure><figcaption><label><input type="checkbox" aria-controls="shot{index}">'
                        f'원본 크기로 보기</label><a class="contents" href="#steps">순서로 돌아가기</a></figcaption>'
                        f'<div class="photo" tabindex="0" role="region" aria-label="{escape(label)} 화면" id="shot{index}">'
                        f'<img alt="{escape(heading)}" src="data:image/png;base64,{b64encode(raw).decode()}"></div></figure>'
                        f'{explanation}</section>')
    with target.open("x", encoding="utf-8") as stream:
        stream.write(page + '<nav id="steps" aria-label="시연 순서">' + ''.join(links) + '</nav><main>' +
                     ''.join(sections) + '</main></html>')

