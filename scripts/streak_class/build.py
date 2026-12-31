"""Compose one offline quiz from a verified institutional Python runtime.

The exercise runs in the same isolated iframe/worker as the course download.
No teacher files, example solutions, or grade records enter the student page.
"""
from __future__ import annotations

import argparse
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from autograde import python_lab_browser as lab
from scripts.score_workshop.build import _row

SERVER = "3a64475ca3c05cd4691d3e3de18148876fb291dd645451418ef089ca07aa38b5"
PUBLIC = "d731dc626303da91b78030faa3928d9d66f1bc32bf7a6e061a8f05be32604cd4"
INSTRUCTOR = "1812a7819b142c1ad8f80d7f9b167c19b489d80d252976b8bce2a913f07196c6"
STARTER = "9ba95f39249716bb8efa3225dacf9e6633fb50ed079e6ac8da6754c32ecbdd24"
STUDENT = "Autograde-Python-Streak.html"


def verified(data, digest):
    if sha256(data).hexdigest() != digest:
        raise ValueError("검토된 수업 자료의 지문이 다릅니다.")
    return data


def server_pin(target):
    if target == 45:
        return SERVER
    if target == 46:
        from scripts.build_fast_classroom import ARCHIVES
        return ARCHIVES["standard"]
    raise ValueError("지원하지 않는 수업 판입니다.")


def read_server(path, target=45):
    physical = path.absolute()
    if (physical != physical.resolve(strict=True) or not physical.is_file()
            or physical.stat().st_nlink != 1 or physical.stat().st_size > 12 << 20):
        raise ValueError("표준판 설치 파일을 확인하세요.")
    with tarfile.open(fileobj=BytesIO(verified(physical.read_bytes(), server_pin(target))), mode="r:gz") as archive:
        bundle = archive.extractfile("Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip").read()
    with ZipFile(BytesIO(verified(bundle, lab.PACKAGE_SHA256))) as z:
        return lab.validate_template(z.read(lab.PAGE))


def once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("연습장 기준 화면을 확인하세요. " + before[:32])
    return source.replace(before, after)


def integrity(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode()


def student_shell(template, public_lesson):
    # Use the public portal exporter for the task, code, public cases and 14 notices.
    with ZipFile(BytesIO(lab._render_zip(template, public_lesson, course=True))) as z:
        public = verified(z.read(lab.PAGE), PUBLIC).decode()
    before, runtime = public.split('<script type="application/json" id="data">', 1)
    payload, after = runtime.split("</script>", 1)
    original = after.split("<script>", 1)[1].split("</script>", 1)[0]
    styles = before.split("<style>", 1)[1].split("</style>", 1)[0]

    def ui(suffix):
        return (HERE / ("lesson." + suffix)).read_text(encoding="utf-8")

    boot = '<p id="loading" role="status" class="wrap">Chrome에서 Python 실습실을 준비하고 있습니다. JavaScript와 WebAssembly가 필요합니다.</p>'
    before = once(before, '<main class="wrap">', boot + ui("html") + '<main id="editor" class="wrap" hidden>')
    before = once(before, '<h1 id="title">', '<h1 id="title" tabindex="-1">')
    before = once(before, '<div class="panels">', """<div id="check-sequence">
      <strong>1단계 점수</strong><span id="sequence-text"></span>
      <span id="sequence-check">공개 예제 결과와 별도로 확인합니다.</span>
      <button id="trial">이 점수로 코드 실행 →</button>
      <span id="sequence-feedback" role="status"></span>
    </div>
    <div class="panels">""")
    css = styles + "\n" + ui("css")
    script = original
    for old, new in (
        ('window.addEventListener("pagehide",reset);',
         ui("js") + '\n$("loading").remove();\nwindow.addEventListener("pagehide",reset);'),
        ("  switchTo(initialLesson);", "  switchTo(initialLesson);\n  clearLesson();"),
        ('  source.readOnly = value;', '  source.readOnly = value;\n  $("trial").disabled = $("walk").disabled = value;'),
        ('function changeCode(text) {', 'function changeCode(text) {\n  $("sequence-feedback").textContent = "";'),
        ('return item.hint || line+', 'return item.hint || streakHint(item,actual) || line+'),
        ('  if (event.isComposing || event.repeat || modal.open) return;',
         '  if (event.isComposing || event.repeat || modal.open || $("editor").hidden) return;'),
        ('  show("Python 실습실 사용 안내",[',
         '  show("Python 실습실 사용 안내",[\n    paragraph("통과 기준은 70점입니다. 1단계에서 점수를 바꿔 예상한 뒤 한 단계씩 확인하세요. 2단계에서 코드를 작성하고 같은 점수로 실행할 수 있습니다. 두 화면을 오가도 이 탭에서 작성한 코드는 유지됩니다."),'),
        ('"작성 코드와 직접 입력, 실행 기록을 모두 지웁니다.', '"연습 점수, 예상, 작성 코드와 직접 입력, 실행 기록을 모두 지웁니다.'),
        ('"문제 전체와 출력 규칙 보기 ↗"', '"문제와 구현 힌트 보기 ↗"'),
        ('  for (const line of problemText().split("\\n")) {',
         '  for (const line of problemText().split("\\n")) {\n'
         '    if (line.startsWith("|")) {\n'
         '      if (line.startsWith("| 확인할 내용")) {\n'
         '        for (const item of lesson.cases) article.append(element("p",item.name+" · "+item.input.trim()+" → "+item.output.trim()));\n'
         '      }\n      continue;\n    }'),
    ):
        script = once(script, old, new)
    if re.search("</script", script, re.I) or re.search("</style", css, re.I):
        raise ValueError("인라인 코드 확인이 필요합니다.")
    for old, new in ((integrity(original),integrity(script)),(integrity(styles),integrity(css)),(styles,css)):
        before = once(before, old, new)
    after = once(after, original, script)
    return (before + '<script type="application/json" id="data">' + payload + "</script>" + after).encode()


def resources(server, target=45):
    template = read_server(server, target)
    row = _row("streak",70)
    lesson, = json.loads(row["studentJson"])
    return {
        "student/" + STUDENT: student_shell(template, lesson),
        "student/starter.zip": verified(b64decode(row["starter"], validate=True), STARTER),
        "faculty/instructor.zip": verified(b64decode(row["instructor"], validate=True), INSTRUCTOR),
    }


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    files = resources(args.server)
    args.output.mkdir(mode=0o700)
    for name, content in files.items():
        file = args.output / name
        file.parent.mkdir(mode=0o700, exist_ok=True)
        with file.open("xb") as stream:
            stream.write(content)
        print(sha256(content).hexdigest(), name)
