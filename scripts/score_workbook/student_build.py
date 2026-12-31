"""Re-use the pinned public exercise runner with workbook navigation and code-only saves."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PUBLIC_SHELL = "ef796a6d58bcf6bc40a44512e74ebee8bb02bfd03b798c244560e31794295270"


def _replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Expected the reviewed student lab structure")
    return text.replace(old, new)


def _digest(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode()


def _script(app):
    workbook = (HERE / "student.js").read_text(encoding="utf-8")
    for old, new in (
        ('const assigned = data.lessons.length === 1 && data.lessons[0].id === "assigned";',
         'const assigned = data.lessons.length >= 1 && data.lessons.length <= 3 &&\n'
         '  data.lessons.every(task => task.id === "assigned" && typeof task.starter === "string");\n'
         'if (!assigned) throw new Error("실습 파일을 확인하세요.");'),
        ('const symbols = ["for","if","[ ]","{ }"];', ''),
        ('$("lessons").hidden = assigned;', ''),
        ('...(assigned ? [] : data.lessons).map((item,i) => {\n'
         '    const tab = button(item.topic, () => switchTo(i));\n'
         '    tab.prepend(element("span",symbols[i]));\n'
         '    return tab;\n  })', '...data.lessons.map(lessonTab)'),
        ('  Array.from($("lessons").children).forEach((node,i) => {\n'
         '    const draft = drafts[i];\n'
         '    const done = draft.history[0]?.code === draft.code && draft.history[0].count === data.lessons[i].cases.length;\n'
         '    node.setAttribute("aria-current",String(state===draft));\n'
         '    node.classList.toggle("done",done);\n'
         '    node.firstChild.textContent = done ? "✓" : symbols[i];\n  });',
         '  progress();'),
        ('  for (const line of problemText().split("\\n")) {',
         '  for (const line of problemText().split("\\n")) {\n'
         '    if (line.startsWith("|")) {\n'
         '      if (line === "| 확인할 내용 | 입력 | 출력 |") article.append(publicExamples());\n'
         '      continue;\n    }'),
        ('문제 전체와 출력 규칙 보기 ↗', '문제와 구현 힌트 보기 ↗'),
        ('return item.hint || line+', 'return item.hint || publicHint(item,actual) || line+'),
        ('function busy(value) {', 'function busy(value) {\n  workbookBusy(value);'),
        ('draft.code !== draft.confirmedCopy;', 'draft.code !== draft.confirmedCopy && draft.code !== draft.backupCode;'),
        ('    imported ? "파일에서', '    state.backupCode === state.code ? "전체 풀이 파일에 보관된 코드 · 공식 제출은 별도입니다." :\n    imported ? "파일에서'),
        ('"공용 PC에서는 다음 사용자가 저장한 코드를 볼 수 있습니다.',
         'lesson.title + " 코드만 받습니다. 각 문제의 main.py는 다른 폴더에 보관하세요. 공용 PC에서는 다음 사용자가 저장한 코드를 볼 수 있습니다.'),
        ('"이 과제의 "', '"연습장 전체의 "'),
        ('필요한 코드는 취소 후 과제별로 먼저 저장하세요.', '코드가 필요하면 취소 후 ‘풀이 보관’에서 저장하세요.'),
        ('    paragraph("이 탭을 닫기 전',
         '    element("h3","5. 전체 풀이 옮기기"),paragraph("풀이 보관에서 문제별 코드를 JSON 한 파일에 담을 수 있습니다. 같은 연습장에서 열면 모든 코드가 바뀝니다. 실행 기록과 직접 입력은 저장되지 않습니다."),\n'
         '    paragraph("이 탭을 닫기 전'),
        ('window.addEventListener("pagehide",reset);', workbook + '\nwindow.addEventListener("pagehide",reset);'),
    ):
        app = _replace(app, old, new)
    return app


def shell(payload: dict) -> dict:
    """Return the public shell only. Never inspect or serialize the private lesson rows."""
    before, tail, footer = (payload[key] for key in ("before", "tail", "footer"))
    if sha256((before + tail + footer).encode()).hexdigest() != PUBLIC_SHELL:
        raise ValueError("Unexpected public practice runtime")
    css = before.split("<style>")[1].split("</style>")[0]
    app = footer.split("<script>")[1].split("</script>")[0]
    new_css = css + "\n" + (HERE / "student.css").read_text(encoding="utf-8")
    new_app = _script(app)
    if re.search("</script", new_app, re.I) or re.search("</style", new_css, re.I):
        raise ValueError("Workbook script or style contains an inline closing tag")
    before = _replace(before, _digest(app), _digest(new_app))
    before = _replace(before, _digest(css), _digest(new_css))
    before = _replace(before, css, new_css)
    logo = before.split('<strong class="brand">')[1].split('</strong>')[0]
    before = _replace(before, logo, '<span class="logo" aria-hidden="true"><i></i><i></i><i></i></span>Autograde')
    before = _replace(before, '<span class="product">Python 실습실</span>',
                      '<span class="product">Python 연습장</span>')
    before = _replace(before, '<button id="guide">',
                      '<button id="backup" aria-haspopup="dialog">풀이 보관</button><button id="guide">')
    before = _replace(before, '<nav id="lessons" aria-label="연습할 주제"></nav>',
                      '<div class="workbook"><nav id="lessons" aria-label="문제별 공개 예제 통과 현황"></nav>'
                      '<strong id="completed" role="status"></strong></div>')
    before = _replace(before, '새로고침하거나 창을 닫으면 작성한 코드와 실행 기록이 사라집니다.',
                      '창을 닫으면 코드와 기록이 사라집니다. 여러 문제의 코드를 이어서 쓰려면 ‘풀이 보관’을 이용하세요.')
    return {"before": before, "tail": tail, "footer": _replace(footer, app, new_app)}
