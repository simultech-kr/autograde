"""Create the offline instructor workshop from the exact R10.49.28.1 demo.

Instructor-only changes. The student file, exercise, server and grading inputs
remain byte-identical. Never read the ingredients from a user-authored ZIP.
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom_receiving as receiving, build_python_professor_demo as demo
from scripts import build_python_rehearsal as lab
from scripts import faculty_pack_notices as notices, prepare_offline_classroom as local
from scripts.build_cohort_portable import _manifest, _replace
from scripts.institution_packages import digest, require

SOURCE = "fd0458b8dd8034259ece624fd256b1e527eaf008d8393a92f09b709deb26bc5d"
RELEASE = notices.WORKSHOP_RELEASE
NAME = f"Autograde-Python-Professor-{RELEASE}.zip"
ASSETS = Path(__file__).with_name("faculty_tryout")
MISMATCH = "120점 자전거 예제의 학생용 원본과 다릅니다. 직접 만든 과제는 해당 편집기의 ‘배포 전 파일 확인’에서 대조하세요."


def asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def block(page, tag):
    body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
    return body


def replace_block(page, tag, body):
    old = block(page, tag)
    require("</" + tag not in body.lower(), "화면 코드의 종료 표시를 확인하세요.")
    page = _replace(page, lab._pin(old), lab._pin(body))
    return _replace(page, f"<{tag}>{old}</{tag}>", f"<{tag}>{body}</{tag}>")


def section(text, first, after, value):
    """Replace one known span of the fixed template, never a user-supplied field."""
    require(text.count(first) == text.count(after) == 1 and text.index(first) < text.index(after),
            "화면 구성을 확인하세요.")
    return text[:text.index(first)] + value + text[text.index(after):]


def lesson_room(practice):
    # Reuse the real rehearsal runner, case scoring, history and diff. The
    # embedded view is fixed to the validated snapshot. It cannot import or
    # switch to another assignment or navigate away to a sample.
    page = practice.decode()
    js = block(page, "script")
    js = section(js, "const readLesson=(()=>{", "// Direct Python exercises.", "")
    js = section(js, "const bike = data.lessons.find", "const points = value", "const bike = null;\n")
    js = section(js, "function offerLesson(", "function samples()", "")
    js = section(js, "function tools()", "function credits()", "")
    js = _replace(js, 'get("tools").onclick = tools;', 'get("tools").hidden = true;')
    js = _replace(js, 'get("open").onclick = chooseLesson;', 'get("open").hidden = true;')
    js = _replace(js, '  const home = node("a","시연 안내 ↗","home-link");',
                  '  const home = node("span","현재 작성 중인 과제","tag");')
    js = section(js, '  home.href = "START.html";', '  const rubric = node(', "")
    js = _replace(js, "불러온 과제, 작성한 코드와 모의 제출 이력을 지우고 첫 예시로 돌아갑니다.",
                  "실습 코드와 모의 제출 이력을 지우고 이 과제의 예시 오답으로 돌아갑니다.")
    require(js.count("loadLesson(bike);") == 2, "과제 초기화 경로를 확인하세요.")
    js = js.replace("loadLesson(bike);", "loadLesson(data.assigned);")
    js = _replace(js, "newCode(lesson.initial || lesson.starter);", "newCode(lesson.negative);")
    js = _replace(js, 'tip("공개 예제와 전체 채점",', 'tip("예시 오답을 모의 제출해 보세요",')
    page = replace_block(page, "script", js)
    style = block(page, "style") + '''
:root{--blue:#006e63;--wash:#e3f4ef;--canvas:#f3f7f6;--line:#c4d7d3}
@media(prefers-color-scheme:dark){:root{--blue:#86e0ca;--wash:#153531;--canvas:#0d1b1d;--line:#36534f}}
'''
    page = replace_block(page, "style", style)
    page = _replace(page, 'id="open" class="plain"', 'id="open" hidden class="plain"')
    page = _replace(page, 'id="tools" class="plain"', 'id="tools" hidden class="plain"')
    marker = '<script type="application/json" id="runtime">'
    head, tail = page.split(marker)
    _, tail = tail.split("</script>", 1)
    # The current page supplies one copy of the verified interpreter and
    # inserts the exercise as text in a data island after a successful run.
    segments = (head + marker, "</script>" + tail)
    return json.dumps(segments, ensure_ascii=False).replace("<", r"\u003c"), lab._pin(js), lab._pin(block(page, "style"))


def editor_page(editor, practice):
    require(digest(editor) == notices.POINTS_EDITOR and digest(practice) == demo.GUIDED_PRACTICE,
            "교수자 편집기와 모의 수업 원본을 확인하세요.")
    room, runner, css = lesson_room(practice)
    page = editor.decode()
    page = _replace(page, 'class="brand">autograde', 'class="brand">Autograde')
    page = _replace(page, '예제를 선택하고 정답과 오답을 실행해 보세요. 학생용 연습 파일과 포털 등록용 과제를 따로 저장할 수 있습니다.',
                    '문제와 배점을 정하고 세 코드를 실행하세요. 이 화면에서 모의 제출을 해 본 뒤 학생용과 교수자용 파일을 각각 받을 수 있습니다.')
    page = _replace(page, '<label>학생에게 보이는 문제 설명',
                    '<p id="title-issue" class="small" role="status" hidden></p>\n'
                    '<button type="button" id="align-title" hidden>문제 설명의 첫 제목을 과제명에 맞추기</button>\n'
                    '<label>학생에게 보이는 문제 설명')
    page = _replace(page, '<button id="studio-check">', '<p class="small" id="publish-step"></p>'
                    '<button id="studio-check" class="primary">')
    page = _replace(page, '<button id="preview"', '<button id="try-lesson" hidden>내 과제로 모의 제출</button>\n'
                    '<button id="preview"')
    page = _replace(page, '<button id="studio-preview"',
                    '<button id="studio-try" hidden>내 과제로 모의 제출</button>\n    <button id="studio-preview"')
    page = _replace(page, '<dialog id="studio"', asset("workshop_dialog.html") + '<dialog id="studio"')
    page = _replace(page, 'id="approve" type="checkbox"', 'id="approve" type="checkbox" disabled')
    js = block(page, "script")
    js = _replace(js, '  const notice=reviewScoreText(d);', '  workshopTitle(d);\n  const notice=reviewScoreText(d);')
    js = _replace(js, '  el("approve").disabled=!!correction;\n  el("download").disabled=!!correction||!el("approve").checked;\n', '')
    js = _replace(js, 'if(correction||!el("approve").checked)return;', 'if(!workshopReady()||!el("approve").checked)return;')
    js = _replace(js, "function syncPractice(){", "function syncPractice(){\n  syncWorkshop();")
    extra = asset("workshop_bulk.js") + "\n" + _replace(asset("workshop.js"), "@@ROOM@@", room)
    js = _replace(js, "\nreplace(lessons[0]);", "\n" + extra + "\nreplace(lessons[0]);")
    page = replace_block(page, "script", js)
    page = replace_block(page, "style", block(page, "style") + asset("workshop.css"))
    # srcdoc inherits this policy. Author input never participates in these
    # hashes, and none of the policies permit loading a network resource.
    head, rest = page.split("</head>", 1)
    head = _replace(head, "script-src ", f"script-src '{runner}' ")
    head = _replace(head, "style-src ", f"style-src '{css}' ")
    return (head + "</head>" + rest).encode()


def inputs(source):
    payload = local.local(source, 55 << 20)
    require(digest(payload) == SOURCE, "교수자용 R10.49.28.1 원본을 확인하세요.")
    with ZipFile(BytesIO(payload)) as z:
        return {name: z.read(name) for name in z.namelist()}


def home(raw):
    page = _replace(raw.decode(), notices.GUIDED_RELEASE, RELEASE)
    entry = """<section class="own" aria-labelledby="write">
  <div><h2 id="write">내 과제로 수업 준비하기</h2>
    <p>예제 12개 중 하나를 골라 문제와 배점을 바꾸세요. 편집기에서 예시 오답과 정답을 제출해 보고, 학생에게 전달할 파일을 확인할 수 있습니다.</p>
  </div>
  <a id="own-lesson" class="btn" href="lab/MAKE-LESSON.html" target="_blank" rel="noopener">내 과제 만들기 ↗</a>
</section>
"""
    css = """
.own{display:flex;align-items:center;gap:16px 24px;padding:20px 24px;background:var(--white);border:1px solid var(--line);border-radius:12px;margin-top:18px}
.own h2{font-size:1.22rem;margin:0}
.own p{font-size:.96rem;color:var(--sub);margin:.35rem 0 0}
.own .btn{flex:none;background:var(--mint);color:var(--green);border:1px solid var(--green)}
@media(max-width:680px){.own{display:grid;padding:16px}.own .btn{justify-self:stretch}}
"""
    marker = '<div class="intro"><h2>수업 포털에서 직접 시연하기</h2>'
    page = _replace(page, marker, entry + marker)
    page = _replace(page, '<a href="lab/MAKE-LESSON.html" target="_blank" rel="noopener">과제 편집기 ↗</a>', '')
    page = _replace(page, '수업 포털에서 직접 시연하기', '포털에서 자전거 과제 시연하기')
    return replace_block(page, "style", block(page, "style") + css).encode()


def menu(raw):
    page = _replace(raw.decode(), notices.GUIDED_RELEASE, RELEASE)
    page = section(page, "<p>편집기에서 기본 과제 12개", "</p></div>\n<a class=\"secondary\" href=\"MAKE-LESSON.html\"",
                   "<p>편집기에서 문제를 수정하고 <strong>모의 채점 열기 → 세 코드 실행</strong>을 누르세요. "
                   "통과하면 <strong>내 과제로 모의 제출</strong>에서 예시 오답과 정답을 비교할 수 있습니다.")
    js = block(page, "script")
    js = _replace(js, "학생용 원본과 다릅니다. 보내지 말고 위에서 학생용 ZIP을 다시 받으세요.", MISMATCH)
    js = _replace(js, "학생용 연습 ZIP과 일치합니다. 공개 예제 3개가 포함된 이 ZIP 한 개만 공유하세요.",
                  "120점 자전거 예제의 학생용 연습 ZIP과 일치합니다. 이 예제를 배포할 때만 해당 ZIP을 공유하세요.")
    return replace_block(page, "script", js).encode()


def assemble(source):
    files = inputs(source)
    lab_files = {k[4:]: v for k, v in files.items() if k.startswith("lab/")}
    lab_files[notices.EDITOR] = editor_page(lab_files[notices.EDITOR], lab_files[notices.PRACTICE])
    lab_files["START.html"] = menu(lab_files["START.html"])
    note = _replace(lab_files["00-START-HERE.txt"].decode(), notices.GUIDED_RELEASE, RELEASE)
    lab_files["00-START-HERE.txt"] = _replace(
        note, "학생과 공유할 파일은", "기본 자전거 과제에서 학생과 공유할 파일은").encode()
    lab_files["Browser-Notices.zip"] = notices.review(lab_files, review_points=True, guided=True, workshop=True)
    del lab_files["SHA256SUMS"]
    lab_files["SHA256SUMS"] = _manifest(lab_files)
    files.update({"lab/" + name: data for name, data in lab_files.items()})
    files["START.html"] = home(files["START.html"])
    links = re.findall(r'(?:href|src)="([^"]+)"', files["START.html"].decode())
    require(links and all(link in files for link in links), "시작 화면에 확인되지 않은 파일이 있습니다.")
    del files["SHA256SUMS"]
    files["SHA256SUMS"] = _manifest(files)
    return files


def bundle(files, raw, operations):
    """Build a new role-separated folder. Never inherit student data from a prior folder."""
    selection = receiving.catalog(RELEASE)
    require(operations.name == receiving.OPERATIONS, "운영 ZIP 이름을 확인하세요.")
    delivery = {NAME: raw, receiving.OPERATIONS: local.local(operations, 24 << 20),
                receiving.STUDENT: files["lab/" + notices.STUDENT]}
    result = {}
    for filename, (_, folder, size, pin) in selection.packages.items():
        content = delivery[filename]
        require(len(content) == size and digest(content) == pin, "역할별 배포 파일이 다릅니다.")
        result[str(Path(folder) / filename)] = content
    result.update({"professor/" + name: data for name, data in files.items()})
    result["README.md"] = (ASSETS / "workshop-start.md").read_bytes()
    result["SHA256SUMS"] = _manifest(result)
    return result


def publish(folder, files, check):
    # Only fixed names from the verified ZIP and this generator. Do not walk
    # outside the two designated subdirectories when checking a prior release.
    for key in files:
        path = Path(key)
        require(path.as_posix() == key and not path.is_absolute() and ".." not in path.parts
                and (len(path.parts) == 1 or path.parts[0] in ("professor", "student")),
                "수업 파일의 배치 경로가 다릅니다.")
    children = {str(parent) for key in files for parent in Path(key).parents if parent != Path(".")}
    if check:
        folder = local._location(folder)
        found = set()
        for sub in [".", *sorted(children)]:
            root = folder / sub
            require(root.is_dir() and not root.is_symlink(), "수업 폴더를 확인하세요.")
            found.update(str(f.relative_to(folder)) for f in root.iterdir())
        require(found == children | files.keys(), "수업 폴더에 누락되거나 추가된 파일이 있습니다.")
        for key, content in files.items():
            require(local.local(folder / key, len(content)) == content, "파일이 원본과 다릅니다. " + key)
        return
    folder = local._new(folder)
    folder.mkdir(mode=0o700)
    for child in sorted(children):
        (folder / child).mkdir(mode=0o700)
    for key, content in sorted(files.items(), key=lambda item: item[0] == "SHA256SUMS"):
        with os.fdopen(os.open(folder / key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(content)


def build(source, output, *, check=False, operations=None):
    files = assemble(source)
    raw = demo.pack._archive(files)
    require((len(raw), digest(raw)) == receiving.AUTHOR_PIN, "검토한 교수자용 ZIP을 확인하세요.")
    require(operations is not None or output.name == NAME, "교수자용 파일 이름을 확인하세요. " + NAME)
    if operations is not None:
        publish(output, bundle(files, raw, operations), check)
    elif check:
        require(local.local(output, len(raw)) == raw, "교수자용 ZIP을 다시 대조하세요.")
    else:
        with local._new(output).open("xb") as out:
            out.write(raw)
    return dict(release=RELEASE, name=NAME, size=len(raw), sha256=digest(raw),
                editor=digest(files["lab/" + notices.EDITOR]), signed=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--operations", type=Path, help="서버 ZIP을 지정하면 출력 경로에 교수자·학생·운영자 파일을 구분해 폴더로 만듭니다.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.output, check=args.check, operations=args.operations)))
    except (OSError, ValueError, local.Stop) as exc:
        parser.exit(1, f"교수자 워크숍 생성 중단 · {exc}\n")
