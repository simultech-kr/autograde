"""A projection-only view of one student-facing criterion. No dashboard chrome or scripts."""
from html import escape
from importlib.resources import files


_TOKENS = files("autograde").joinpath("web_tokens.css").read_text(encoding="utf-8")
_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:var(--surface);color:var(--text);font:1rem/1.55 var(--font-sans);
  word-break:keep-all;overflow-wrap:anywhere;-webkit-font-smoothing:antialiased}
.frame{width:min(90%,72rem);margin-inline:auto}
header{border-bottom:1px solid var(--border)}
header .frame,.brand,.share,.context,nav,.numbers,summary{display:flex;align-items:center}
header .frame,.context,summary{justify-content:space-between;gap:1rem}
header .frame{min-height:4.5rem;padding-block:.75rem;flex-wrap:wrap;gap:.5rem}
.brand{gap:.75rem;font-size:1.15rem;font-weight:750}
.brand span{display:grid;place-items:center;width:2.1rem;height:2.1rem;background:var(--accent);
  color:var(--on-accent);border-radius:var(--radius-md);font:bold 1.1rem var(--font-mono)}
.share{gap:.5rem;color:var(--muted);font-weight:550}
.screen{display:inline-block;position:relative;width:1.2rem;height:.86rem;border:2px solid;
  border-radius:2px;margin-bottom:4px}
.screen::after{content:"";position:absolute;width:.65rem;left:50%;transform:translateX(-50%);
  bottom:-6px;border-bottom:2px solid}
p,h1,h2,pre,figure{margin:0}
main{padding-block:clamp(1.25rem,4vh,3rem) 3rem}
.context{align-items:baseline;flex-wrap:wrap;gap:.8rem 1.5rem}
.assignment{font-size:clamp(1.15rem,1.85vw,1.6rem);font-weight:650;color:var(--muted);letter-spacing:-.02em}
nav{font-size:1rem;gap:.75rem;color:var(--muted);max-width:100%;margin-left:auto}
.numbers{flex-wrap:wrap;gap:.45rem}
a,summary{color:var(--link);cursor:pointer;min-height:var(--control-target);font-weight:650}
a{display:grid;place-items:center;min-width:var(--control-target);padding:.25rem;
  font-size:1.125rem;text-decoration:none;border:1px solid var(--border);border-radius:var(--radius-md)}
summary{list-style:none}
summary::-webkit-details-marker{display:none}
summary::after{content:"";display:block;flex:none;width:.48em;height:.48em;border:solid currentColor;
  border-width:0 .1em .1em 0;transform:translateY(-.12em) rotate(45deg);margin-inline:.3rem}
details[open]>summary::after{transform:translateY(.12em) rotate(225deg)}
nav details{max-width:100%}
nav details[open] .numbers{padding:.5rem 0;justify-content:flex-end}
nav summary{justify-content:flex-end}
summary:hover,a:hover{background:var(--soft)}
a[aria-current]{color:var(--on-accent);background:var(--accent);border-color:var(--accent);font-weight:800}
:focus-visible{outline:3px solid var(--focus);outline-offset:4px}
article{margin-top:clamp(1.75rem,5vh,4rem)}
.label{color:var(--link);font-size:clamp(1.05rem,1.55vw,1.25rem);font-weight:700;margin-bottom:.6rem}
h1{font-size:clamp(1.75rem,3.6vw,3.15rem);line-height:1.32;letter-spacing:-.035em;
  text-wrap:balance;white-space:pre-wrap;unicode-bidi:plaintext}
figure{margin-top:clamp(1.4rem,4vh,3rem);padding:1rem clamp(1rem,2vw,1.6rem);background:var(--soft);
  border-inline-start:5px solid var(--accent)}
figcaption{font-weight:650;color:var(--link);font-size:clamp(1.05rem,1.45vw,1.25rem);margin-bottom:.35rem}
pre{color:var(--text);font:650 clamp(1.6rem,3vw,2.6rem)/1.32 var(--font-mono);white-space:pre-wrap;
  word-break:normal;overflow-wrap:anywhere;tab-size:4;unicode-bidi:plaintext}
code{font:inherit}
.blank{font-size:1.1rem;color:var(--muted)}
h2{font-size:clamp(1.3rem,2.35vw,2rem);line-height:1.45;letter-spacing:-.02em;text-wrap:balance;
  margin-block:clamp(1.5rem,4.5vh,3.5rem) 1.2rem}
.reveal{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:1rem;align-items:start}
article details{border:1px solid var(--control-border);border-radius:var(--radius-md)}
article details:only-child{grid-column:1/-1}
article summary{font-size:clamp(1.15rem,1.7vw,1.45rem);padding:.75rem 1.25rem}
article details[open]>summary{background:var(--soft)}
article details p,article details pre{margin:1rem 1.25rem}
article details p{white-space:pre-wrap;unicode-bidi:plaintext;font-size:clamp(1.2rem,1.8vw,1.55rem)}
@media(max-width:44rem){
  .frame{width:calc(100% - 2rem)}
  header .frame{min-height:3.75rem}
  .brand{font-size:1rem;gap:.5rem}.brand span{width:1.85rem;height:1.85rem;font-size:1rem}
  .share{font-size:.875rem}
  nav{margin-left:0}nav .prompt{display:none}nav details[open] .numbers,nav summary{justify-content:flex-start}
  .numbers{gap:.4rem}
  .reveal{grid-template-columns:minmax(0,1fr);gap:.75rem}
  article summary{padding:.75rem 1rem}
  article details p,article details pre{margin:.85rem 1rem}
}
@media(forced-colors:active){a[aria-current]{outline:3px double LinkText;outline-offset:-5px;text-decoration:underline}}
@media print{nav,.share,article details:not([open]){display:none}}
"""


def _case_links(indices, selected, label):
    # Only validated numeric indices go into links. Do not embed other topics,
    # even in accessible labels, tooltips or collapsed controls.
    links = []
    for number in indices:
        current = ' aria-current="page"' if number == selected else ""
        links.append(f'<a href="{number}" aria-label="{label} {number}"{current}>{number}</a>')
    row = '<div class="numbers">' + "".join(links) + '</div>'
    if len(indices) > 6:
        row = f'<details><summary>다른 항목 선택</summary>{row}</details>'
    elif len(indices) > 1:
        row = '<span class="prompt">항목 선택</span>' + row
    return f'<nav aria-label="{label} 선택">{row}</nav>'


def _sample(text, *, is_input):
    # Wrapping text in code prevents the HTML parser dropping an initial LF.
    label = "연습 입력" if is_input else "예상 출력"
    marker = ' data-testid="lesson-input"' if is_input else ""
    body = f'<pre{marker} aria-label="{label}"><code>{escape(text)}</code></pre>'
    if not text:
        note = "입력 없이 실행합니다." if is_input else "아무것도 출력하지 않습니다."
        body += f'<p class="blank">{note}</p>'
    elif not text.strip():
        body += '<p class="blank">공백 문자만 있습니다.</p>'
    return body


def render_lesson(title: str, cases: list[dict], selected: int) -> str:
    """Render an already authorized, student-facing projection, by original case index."""
    return _render(title, cases, selected, "수업 설명", "평가 요소")


def render_practice(title: str, examples: list[dict], selected: int) -> str:
    """Only IDE examples, renumbered without revealing the hidden tests between them."""
    topics = [dict(index=n) for n in range(1, len(examples) + 1)]
    if not 1 <= selected <= len(topics):
        raise ValueError("연습 예제를 확인하세요.")
    example = examples[selected - 1]
    topics[selected - 1].update(evaluation=example["title"] or "실행 결과를 예측해 보세요.",
                                hint="", example=example)
    return _render(title, topics, selected, "제출 전 연습", "연습 예제")


def _render(title, cases, selected, heading, label):
    if not 1 <= len(cases) <= 50 or type(selected) is not int:
        raise ValueError("설명할 항목을 확인하세요.")
    indices = [case.get("index") for case in cases]
    if (any(type(i) is not int or not 1 <= i <= 50 for i in indices)
            or indices != sorted(set(indices)) or selected not in indices):
        raise ValueError("설명할 항목을 확인하세요.")
    topic = cases[indices.index(selected)]
    evaluation = topic["evaluation"].strip() or "실행 결과가 과제의 조건에 맞는지 확인해 보세요."
    hint = topic["hint"].strip()
    example = topic["example"]
    actions = []
    if hint:
        actions.append('<details data-testid="lesson-hint"><summary>힌트 보기</summary>'
                       f'<p>{escape(hint)}</p></details>')
    practice = ""
    question = "이 조건을 확인하려면 어떤 입력을 선택해야 할까요?"
    if example is not None:
        source = example["input"]
        question = ("이 입력으로 실행하면 무엇이 출력될까요?" if source
                    else "입력 없이 실행하면 무엇이 출력될까요?")
        practice = ('<figure><figcaption>연습 입력</figcaption>'
                    + _sample(source, is_input=True) + '</figure>')
        actions.append('<details data-testid="lesson-output"><summary>예상 출력 보기</summary>'
                       + _sample(example["output"], is_input=False) + '</details>')
    reveal = '<div class="reveal">' + "".join(actions) + '</div>' if actions else ""
    body = f"""<div class="context"><p class="assignment">{escape(title)}</p>{_case_links(indices, selected, label)}</div>
<article aria-labelledby="criterion">
<p class="label">{label} {selected}</p>
<h1 id="criterion" data-testid="lesson-topic">{escape(evaluation)}</h1>
{practice}
<h2>{question}</h2>
{reveal}
</article>"""
    return _screen(heading, body)


def _screen(heading, body, styles=""):
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{heading} · Autograde</title>
<style>{_TOKENS}{_STYLE}{styles}</style>
</head>
<body>
<header><div class="frame">
<div class="brand"><span aria-hidden="true">&gt;_</span>{heading}</div>
<p class="share"><span class="screen" aria-hidden="true"></span>이 탭만 공유하세요</p>
</div></header>
<main class="frame">
{body}
</main>
</body>
</html>"""


# All examples are independent of the current course. Never pass student
# source, compiler output, grade counts, or instructor-entered text here.
_PRECHECK_EXAMPLES = (
    ("콜론", "조건문은 어디에서 시작할까요?",
     'n = 7\nif n > 5\n    print(n)',
     "조건식과 그 아래에서 실행할 문장을 구분하는 기호를 찾아보세요.",
     'n = 7\nif n > 5:\n    print(n)',
     "조건식 끝에 콜론을 붙이면 7이 출력됩니다."),
    ("들여쓰기", "반복할 문장은 어느 줄인가요?",
     'for n in range(3):\nprint(n)',
     "for 문 아래에서 반복할 문장은 한 단계 들여쓰세요. 공백 네 칸을 사용해 보세요.",
     'for n in range(3):\n    print(n)',
     "0, 1, 2가 한 줄에 하나씩 출력됩니다."),
    ("괄호", "어떤 함수의 괄호가 열려 있을까요?",
     'nums = [4, 6]\nprint(sum(nums)',
     "안쪽 sum부터 닫고 바깥쪽 print의 닫는 괄호가 있는지 확인하세요.",
     'nums = [4, 6]\nprint(sum(nums))',
     "합계를 구한 다음 10이 출력됩니다."),
    ("제출 파일", "서버는 어떤 파일을 실행할까요?",
     '과제 폴더/\n  README.md\n  main.py.txt',
     "파일 확장자를 표시하고 과제 폴더의 첫 단계에서 파일 이름을 끝까지 읽어 보세요.",
     '과제 폴더/\n  README.md\n  main.py',
     "수정한 코드를 최상위 main.py에 저장하고 그 파일을 실행한 뒤 공식 제출하세요."),
)

_PRECHECK_STYLE = """
.topics{border:0;margin:0;padding:0;min-inline-size:0;display:flex;flex-wrap:wrap;gap:.5rem}
.topics legend{padding:0;margin-bottom:.75rem;color:var(--muted);font-size:1.05rem;font-weight:650}
.topics input{position:absolute;inline-size:1px;block-size:1px;clip-path:inset(50%)}
.topics label{cursor:pointer;border:1px solid var(--border);padding:.6rem 1.2rem;
  min-height:var(--control-target);border-radius:var(--radius-md);font-size:1.15rem;font-weight:650}
.topics input:checked + label{background:var(--accent);color:var(--on-accent);border-color:var(--accent)}
.topics input:focus-visible + label{outline:3px solid var(--focus);outline-offset:3px}
.topics label:hover{border-color:var(--accent)}
.topics article{display:none;order:1;width:100%;margin-top:clamp(1rem,3vh,2rem)}
.topics input:checked + label + article{display:block}
.topics h1{font-size:clamp(1.8rem,3vw,2.75rem)}
.compare{display:grid;gap:1.25rem;grid-template-columns:repeat(2,minmax(0,1fr));margin-top:1.5rem}
.compare figure{margin:0;padding:1rem 1.25rem;border:0;border-radius:var(--radius-md)}
.compare pre{font-size:clamp(1rem,2vw,1.7rem);line-height:1.55}
.compare figcaption{margin-bottom:.85rem}
.compare details + details{margin-top:.85rem}
.compare details[open] pre{color:var(--success)}
.compare details p{font-size:clamp(1.1rem,1.6vw,1.35rem)}
.check-note{margin-top:1.7rem;color:var(--muted);font-size:clamp(1rem,1.5vw,1.2rem)}
@media(max-width:50rem){.compare{grid-template-columns:1fr;gap:1rem}.topics label{padding:.65rem .9rem;font-size:1rem}}
@media(forced-colors:active){.topics input:checked + label{outline:3px double LinkText;outline-offset:-5px}}
@media print{.topics input:not(:checked) + label{display:none}}
"""


def render_python_precheck():
    """A script-free presentation with no access to any record or assignment."""
    examples = []
    for i, (name, question, sample, hint, fixed, effect) in enumerate(_PRECHECK_EXAMPLES):
        checked = ' checked' if i == 0 else ''
        examples.append(f"""
<input type="radio" id="example-{i}" name="example"{checked}>
<label for="example-{i}">{escape(name)}</label>
<article aria-labelledby="question-{i}">
<h1 id="question-{i}">{escape(question)}</h1>
<div class="compare">
<figure><figcaption>함께 고칠 예시</figcaption><pre><code>{escape(sample)}</code></pre></figure>
<div>
<details><summary>힌트 보기</summary><p>{escape(hint)}</p></details>
<details><summary>수정 예시 보기</summary><pre><code>{escape(fixed)}</code></pre><p>{escape(effect)}</p></details>
</div>
</div>
</article>""")
    body = ('<fieldset class="topics" data-testid="python-precheck">'
            '<legend>수업용 예시 선택</legend>' + ''.join(examples) + '</fieldset>'
            '<p class="check-note">내 코드에서는 오류가 표시된 줄과 바로 위 줄을 함께 확인하세요. '
            '수정 후 저장하고 예제를 다시 실행해 보세요.</p>')
    return _screen("Python 문법 점검", body, _PRECHECK_STYLE)
