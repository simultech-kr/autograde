"""Build the standalone teacher example from the same public views as the classroom tab."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import sys


# -I excludes both the checkout and the current working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from autograde.assignment_admin import practice_examples
    from autograde.instructor_case_insights import lesson_topics
    from autograde.instructor_teaching import render_lesson, render_practice as practice_page, render_python_precheck
    from autograde.python_workshop import build_workshop
finally:
    sys.path.pop(0)


TOPICS = (1, 2, 3, 4, 5)
START = 3
PRACTICE_TOPICS = (1, 2, 3)
UNITS = '<p class="units">이용 시간(분)을 입력하면 대여료(원)를 출력합니다.</p>'
RULES = ('<p class="units"><strong>요금 규칙</strong> · 처음 30분은 무료입니다. '
         '초과 시간은 10분 단위로 올림하고 한 구간마다 500원을 더합니다. 최대 요금은 3,000원입니다.</p>')
STYLE = """
.example{display:inline-block;margin-right:.7rem;padding:.18rem .55rem;border-radius:var(--radius-md);
  color:var(--link);background:var(--soft);font-size:.9rem;font-weight:700;vertical-align:.15em}
.units{font-size:clamp(1rem,1.5vw,1.2rem);color:var(--muted);margin-top:.35rem}
nav button{appearance:none;display:grid;place-items:center;cursor:pointer;font:650 1.125rem var(--font-sans);
  min-height:var(--control-target);min-width:var(--control-target);padding:.25rem;
  color:var(--link);background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-md)}
nav button:hover{background:var(--soft)}
nav button[aria-pressed=true]{background:var(--accent);color:var(--on-accent);border-color:var(--accent);font-weight:800}
@media(forced-colors:active){nav button[aria-pressed=true]{outline:3px double ButtonText;outline-offset:-5px;text-decoration:underline}}
@media(min-width:48rem) and (max-height:48rem){
  article{margin-top:1.5rem}h1{font-size:clamp(1.75rem,3.4vw,2.7rem)}
  figure{margin-top:1.2rem;padding-block:.75rem}h2{margin-block:1.4rem 1rem}
}
"""

# Templates contain only server-rendered, escaped public material. The script is
# constant so the CSP can authorize it by digest, even in a sandboxed srcdoc.
SCRIPT = """(() => {
  const stage = document.getElementById('lesson-stage');
  const buttons = Array.from(document.querySelectorAll('nav button[data-topic]'));
  const initial = buttons.find(button => button.getAttribute('aria-pressed') === 'true');
  const originals = new Map([[initial.dataset.topic, stage.firstElementChild.cloneNode(true)]]);
  for (const panel of document.querySelectorAll('template[data-panel]')) {
    originals.set(panel.dataset.panel, panel.content.firstElementChild);
  }
  function show(button) {
    const article = originals.get(button.dataset.topic).cloneNode(true);
    for (const disclosure of article.querySelectorAll('details')) disclosure.open = false;
    stage.replaceChildren(article);
    for (const item of buttons) item.setAttribute('aria-pressed', String(item === button));
  }
  buttons.forEach((button, i) => {
    button.addEventListener('click', () => show(button));
    button.addEventListener('keydown', event => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const n = buttons.length;
      const target = {ArrowLeft:(i+n-1)%n, ArrowRight:(i+1)%n, Home:0, End:n-1}[event.key];
      if (!Number.isInteger(target)) return;
      event.preventDefault();
      buttons[target].focus();
      show(buttons[target]);
    });
  });
  window.addEventListener('pageshow', () => show(initial));
})();"""


def _once(source, marker, replacement):
    if source.count(marker) != 1:
        raise ValueError("수업 설명 화면의 구조가 변경되었습니다. 시연 화면을 다시 검토하세요.")
    return source.replace(marker, replacement)


def render() -> bytes:
    """No input paths, assignment overrides, network access or grading assets."""
    fields = build_workshop()["document"]
    pages = {}
    for index in TOPICS:
        topics = lesson_topics(fields, index)
        if (tuple(t["index"] for t in topics) != TOPICS
                or (topics[index - 1]["example"] is not None) != (index in PRACTICE_TOPICS)):
            raise ValueError("자전거 과제의 연습 예제 구성을 확인하세요.")
        pages[index] = render_lesson(fields["title"], topics, index)
    return _standalone(pages, START, "수업 설명", "평가 요소", UNITS)


def render_practice() -> bytes:
    """Render only the three examples students get before their first submission."""
    fields = build_workshop()["document"]
    examples = practice_examples(fields)
    positions = tuple(i for i, case in enumerate(fields["tests"], 1) if case.get("practice") is True)
    if len(examples) != len(PRACTICE_TOPICS) or positions != PRACTICE_TOPICS:
        raise ValueError("자전거 과제의 연습 예제 구성을 확인하세요.")
    pages = {i: practice_page(fields["title"], examples, i) for i in PRACTICE_TOPICS}
    return _standalone(pages, 1, "제출 전 연습", "연습 예제", UNITS + RULES)


def _standalone(pages, selected, heading, label, context):
    panels = {}
    for index, page in pages.items():
        before, start, rest = page.partition("<article ")
        article, end, after = rest.partition("</article>")
        if not start or not end or "<article " in rest:
            raise ValueError("수업 설명 본문을 확인하세요.")
        panels[index] = start + article + end
        if index == selected:
            head, tail = before, after

    # Replace server navigation completely: no relative URLs or browsing history.
    prefix, start, rest = head.partition("<nav ")
    _, end, suffix = rest.partition("</nav>")
    if not start or not end:
        raise ValueError("수업 항목 선택 화면을 확인하세요.")
    buttons = "".join(
        f'<button type="button" data-topic="{n}" aria-controls="lesson-stage" '
        f'aria-label="{label} {n}" aria-pressed="{str(n == selected).lower()}">{n}</button>'
        for n in panels
    )
    nav = (f'<nav aria-label="{label} 선택"><span class="prompt">항목 선택</span>'
           f'<div class="numbers">{buttons}</div></nav>')
    head = prefix + nav + suffix
    head = _once(head, f"<title>{heading}", f"<title>{heading} 예시")
    head = _once(head, '<p class="assignment">',
                 '<p class="assignment"><span class="example">수업 예시</span>')
    head = _once(head, "</style>", STYLE + "</style>")
    digest = b64encode(sha256(SCRIPT.encode()).digest()).decode("ascii")
    head = _once(head, "default-src 'none';", f"default-src 'none'; script-src 'sha256-{digest}';")
    stage = context + f'<div id="lesson-stage" aria-live="polite" aria-atomic="true">{panels[selected]}</div>'
    templates = "".join(f'<template data-panel="{n}">{body}</template>'
                        for n, body in panels.items() if n != selected)
    tail = _once(tail, "</body>", f"{templates}\n<script>{SCRIPT}</script>\n</body>")
    return (head + stage + tail).encode("utf-8")


def render_precheck():
    return render_python_precheck().encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Python 수업 설명 예시를 오프라인 HTML로 저장합니다.",
                                     allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--practice", action="store_const", dest="build", const=render_practice,
                      help="제출 전 연습용 공개 예제 세 개만 저장합니다.")
    mode.add_argument("--precheck", action="store_const", dest="build", const=render_precheck,
                      help="학생 자료 없이 문법 점검과 제출 파일 예시를 저장합니다.")
    parser.set_defaults(build=render)
    parser.add_argument("--output", required=True, type=Path, help="새 HTML 파일 경로")
    args = parser.parse_args()
    try:
        handout = args.build()
        args.output.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        with args.output.open("xb") as stream:
            stream.write(handout)
    except (OSError, ValueError):
        parser.error("수업 예제와 새 출력 파일의 경로를 확인하세요. 기존 파일은 덮어쓰지 않습니다.")
    print(sha256(handout).hexdigest())
