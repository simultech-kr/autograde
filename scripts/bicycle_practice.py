"""Make the R10.49.32 classroom projection from the public editor export only."""

from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path


# Pin the single public document, independently of ZIP compression. Never reuse
# the teacher editor, its bank of tests or its solutions as a page template.
STUDENT_HTML = "9093de6ce286dcdd0be27e08f56b85ab9df58f54571448e973a8f5c265e896e0"
ATTEMPT = "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d"
PARTIAL = Path(__file__).resolve().parents[1] / "src/autograde/workshops/python_bicycle/instructor/partial.py"

# Keep the public assignment's rules and examples, but distinguish this
# intentionally flawed attempt from the students' TODO scaffold.
PROMPT = "처음 30분은 무료입니다. 이후 10분에 500원씩, 1분만 남아도 한 구간을 더 셉니다. 최대 요금은 3,000원입니다."
PRACTICE = """## 함께 고쳐 보기

1. 예제 실행을 누르고 30분, 50분, 31분의 출력을 비교하세요.
2. 초과 시간이 10분으로 나누어떨어지지 않으면 몇 구간으로 계산해야 할까요?
3. 코드를 고친 뒤 다시 실행하세요. 직접 입력으로 40분과 41분도 비교해 보세요.

시연용 코드는 학생용 과제의 시작 코드와 다릅니다. 이 연습은 성적에 반영되지 않습니다."""

STYLE = """
.assigned .heading{margin-top:1rem}
.assigned #task{max-height:none}
.toolbar:has(#saveNote){min-height:0;padding-block:.4rem}
#result-title,#count{font-size:1.11rem}
#count{margin-right:.35rem}
#locate{margin-top:.8rem;border-color:currentColor;color:var(--blue);min-height:44px}
#source::selection{background:#b5d6ff;color:#10233e}
.io pre{font-size:1.25rem}
#cases button,#feedback,#status{font-size:1rem}
#cases button[aria-pressed=true]{border-width:2px}
.code,#source{height:clamp(272px,41vh,420px)}
@media(min-width:1150px){
  .code pre,.code textarea{font-size:1.125rem;line-height:1.42}
  .code,#source{height:clamp(294px,42vh,430px)}
  #cases button,#feedback,#status{font-size:1.06rem}
}
@media(min-width:581px){
  .assigned .io{grid-template-columns:repeat(3,minmax(0,1fr))}
  .assigned .io div:first-child{grid-column:auto;border:0}
  .assigned .io div:nth-child(2){border-left:1px solid var(--line)}
}
@media(max-width:580px){
  #result-title,#count,#cases button{font-size:.88rem}
  .toolbar{flex-wrap:wrap}
  .code pre,.code textarea{font-size:clamp(.8rem,3.6vw,.91rem)}
  .code pre{width:28px}
  .assigned #cases button{flex-basis:4.5rem}
}
"""

# Only offer the shortcut for this exact attempt, on the real failed public
# example. Arbitrary edits, syntax errors and reruns retain the lab's feedback.
GUIDE = """
  const probe = selected === 2 && state.code === lesson.starter && !issue && !ok &&
    result?.stdout === "0\\n";
  $("locate").hidden = !probe;
  if (probe) {
    feedback.label = "31분을 빌렸는데 요금이 0원입니다.";
    feedback.advice = "무료 시간을 빼면 1분이 남습니다. 1 // 10의 몫은 0인데, 요금은 몇 구간으로 계산해야 할까요?";
  }
"""
SELECT = """
$("locate").onclick = () => {
  if (active || source.value !== lesson.starter) return;
  const expression = "extra_minutes // 10";
  const start = source.value.indexOf(expression);
  source.focus();
  source.setSelectionRange(start, start + expression.length);
  source.scrollTop = 0;
  source.scrollLeft = Math.max(0, source.scrollWidth - source.clientWidth);
};
"""


def _hash(text: str) -> str:
    return "'sha256-" + b64encode(sha256(text.encode()).digest()).decode() + "'"


def _change(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Expected one reviewed projection marker: {old!r}")
    return text.replace(old, new, 1)


def build(student_html: bytes) -> bytes:
    """Return TRY-BICYCLE.html. The input ZIP and its TODO starter stay untouched."""
    if sha256(student_html).hexdigest() != STUDENT_HTML:
        raise ValueError("Expected the reviewed single-lesson bicycle student export")
    partial = PARTIAL.read_bytes()
    if sha256(partial).hexdigest() != ATTEMPT:
        raise ValueError("Unexpected bicycle attempt")

    head, tag, rest = student_html.decode().partition('<script type="application/json" id="data">')
    payload, close, tail = rest.partition("</script>")
    # Copy the worker, assets, isolation bridge and notices byte for byte.
    intro = '{"lessons":'
    lessons, after = json.JSONDecoder().raw_decode(payload, len(intro))
    lesson, = lessons
    lesson["starter"] = partial.decode()
    task = lesson["task"]
    lesson["task"] = "# " + lesson["title"] + "\n\n" + PROMPT + "\n\n" + (
        task[task.index("## 입력과 출력"):task.index("## 구현과 제출")] + PRACTICE
    )
    data = json.dumps(lessons, ensure_ascii=False, separators=(",", ":"))
    payload = intro + data.replace("<", "\\u003c") + payload[after:]

    old_style = head.split("<style>")[1].split("</style>")[0]
    head = _change(head, _hash(old_style), _hash(old_style + STYLE))
    head = _change(head, "</style>", STYLE + "</style>")
    head = _change(head, "오프라인 연습 · 성적 미반영", "수업 시연 · 오프라인 · 성적 미반영")
    head = _change(head, "연습 결과", "공개 예제")
    head = _change(head, '<div id="issue"', '<button id="locate" hidden>3행 계산식 선택</button>\n        <div id="issue"')
    head = _change(head, 'id="run"', 'id="run" aria-keyshortcuts="Control+Enter Meta+Enter"')

    prefix, start, content = tail.partition("<script>")
    original, end, suffix = content.partition("</script>")
    script = original
    for marker, replacement in (
        ('"시작 코드 · " + saveKey', '"모의 학생의 첫 풀이 · " + saveKey'),
        ("과제 시작 코드로 되돌리기", "시연 첫 풀이로 되돌리기"),
        ("코드를 작성한 뒤 공개 예제 ", "예제 실행을 눌러 공개 예제 "),
        ('+n+"개를 실행해 보세요."', '+n+"개를 비교하세요."'),
        ("과제 설명을 읽고 main.py를 작성하세요.", "모의 학생의 첫 풀이에서 31분의 요금을 예상해 보세요."),
        ("공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 수업의 제출 안내를 확인하세요.",
         "공개 예제를 모두 통과했습니다. 직접 입력에서 40분과 41분의 요금도 비교해 보세요."),
        ('"예제 "+(i+1)+" · "+status', 'lesson.cases[i].input.trim()+"분 · "+status'),
        ('"예제 "+(i+1)+(last?', 'lesson.cases[i].input.trim()+"분"+(last?'),
        ('selected:0, input:item.cases[0].input', 'selected:2, input:item.cases[0].input'),
        ("state.selected = Math.max(0,matches.indexOf(false));",
         "state.selected = matches.includes(false) ? matches.indexOf(false) : 2;"),
        ('"실행 "+last.number+"회"+', '"실행 "+last.number+"회 · "+last.count+"개 통과"+'),
        ('["run","replace","history"', '["run","locate","replace","history"'),
        ("  renderFeedback(kind,feedback,item,result);", GUIDE + "  renderFeedback(kind,feedback,item,result);"),
        ('$("jump").onclick =', SELECT + '$("jump").onclick ='),
    ):
        script = _change(script, marker, replacement)
    # Replace just the modified hashes. Keep the sandbox bridge hash and all
    # network restrictions from the checked public runtime.
    head = _change(head, _hash(original), _hash(script))
    return (head + tag + payload + close + prefix + start + script + end + suffix).encode()
