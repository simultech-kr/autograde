"""Build the Campus Café course for the existing Python web portal and Mac app."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
try:
    from autograde import assignment_admin as admin, python_lab_browser as browser
    from autograde.assignment_documents import starter_readme
    from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
    from autograde.python_lab_export import practice_lesson
    from autograde.python_workshop import _lesson_document
finally:
    sys.path.pop(0)

SOURCE = ROOT / "examples/python-first-class"
TOPICS = {"01-functions": "함수", "02-validation": "예외 처리", "03-receipt": "정산"}
ROLES = ("starter", "negative", "solution")
TERM = "instructor/Cafe-3-Instructor-Only.zip"
ROOM = "student/Autograde-Cafe.html"
SHELL_SHA256 = "560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c"


def check(ok):
    if not ok:
        raise ValueError("카페 실습의 원본, 공개 범위와 배점을 확인하세요.")


def digest(data):
    return sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def read(folder, name):
    path = folder / name
    check(path == path.resolve() and path.is_file() and 0 < path.stat().st_size < 64 << 10)
    return path.read_text(encoding="utf-8")


def material(key):
    check(key in TOPICS)
    source = SOURCE / key
    inputs = {name: read(source, name) for name in ("README.md", "starter.py", "solution.py", "negative.py")}
    inputs["tests.json"] = json.loads(read(source, "tests.json"))
    doc = _lesson_document(inputs)
    cases = doc["tests"]
    check(len(cases) == 5 and all(t["weight"] == 20 and t["hint"] and t["evaluation"] for t in cases))
    check(doc["negative_score"] == 60 and len(set(t["input"] for t in cases)) == 5)
    check(all(t["public"] is (i < 2) and t.get("practice", False) is (i < 2) for i, t in enumerate(cases)))
    check(doc["title"].startswith("캠퍼스 카페 " + key[:2] + " · "))
    code = {role: inputs[role + ".py"] for role in ROLES}
    starter = {"main.py": code["starter"].encode(), "README.md": starter_readme(doc).encode()}
    admin._check_python_disclosure(doc, code["solution"].encode(), list(admin._public_python_fields(doc, starter)))
    archives = {role: admin._archive_files(starter if role == "starter" else {"main.py": code[role].encode()})
                for role in ROLES}
    public = practice_lesson(doc["title"], doc["description"], code["starter"], admin.practice_examples(doc))
    check(len(public["cases"]) == 2)
    return doc, archives, public, code


def single(doc, uploads):
    """Use the portal's actual transfer serializer and require successful re-import."""
    meta = admin._draft_uploads(uploads, "python")
    packet = dict(document=doc, assignment_id=None, draft_id="draft_cafe_" + digest(encoded(doc))[:24],
                  document_intact=True, origin="web", release=None,
                  uploads={role: (data, encoded(meta[role])) for role, data in uploads.items()})
    contents, _, kind = InstructorAssignmentDownloads(None)._contents(packet, check_transfer=True)
    check(kind == "all" and admin._read_assignment_archive(contents[kind]) == (doc, uploads))
    return contents[kind]


def collection(records):
    # Plain drafts do not occupy any of the ten numbered curriculum slots.
    # Version 1 is the app's unscheduled, private authoring interchange.
    items = []
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for i, (doc, uploads) in enumerate(records):
            data = encoded(doc)
            archive.writestr(ZipInfo(f"{i}/problem.json"), data)
            for role in ROLES:
                archive.writestr(ZipInfo(f"{i}/{role}.zip"), uploads[role])
            items.append(dict(document=digest(data), uploads={r: digest(uploads[r]) for r in ROLES}))
        archive.writestr(ZipInfo("manifest.json"), encoded(dict(format="autograde.python.authoring.v1", items=items)))
    return output.getvalue()


def change(blob, old, new):
    check(blob.count(old) == 1)
    return blob.replace(old, new)


def pin(data):
    return b"sha256-" + b64encode(sha256(data).digest())


def classroom(student_zip, lessons):
    """One public-only runtime. Preserve the single-assignment editor and its safeguards."""
    with ZipFile(BytesIO(student_zip)) as bundle:
        html = bundle.read(browser.PAGE)
    start = html.index(browser._PREFIX) + len(browser._PREFIX)
    end = html.index(browser._SUFFIX, start)
    check(json.loads(html[start:end]) == [lessons[0]])
    shell = sha256(html[:start])
    shell.update(html[end:])
    check(shell.hexdigest() == SHELL_SHA256)
    public = [lesson | {"id": key, "topic": TOPICS[key]} for key, lesson in zip(TOPICS, lessons, strict=True)]
    block = json.dumps(public, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").encode()
    html = html[:start] + block + html[end:]
    opening = html.rindex(b"<script>") + len(b"<script>")
    closing = html.index(b"</script>", opening)
    script = original = html[opening:closing]
    for before, after in [
        ('const assigned = data.lessons.length === 1 && data.lessons[0].id === "assigned";', 'const assigned = true;'),
        ('const symbols = ["for","if","[ ]","{ }"];', 'const symbols = ["01","02","03"];'),
        ('$("lessons").hidden = assigned;', '$("lessons").hidden = false;'),
        ('...(assigned ? [] : data.lessons).map', '...data.lessons.map'),
        ('(assigned ? "이 과제의 " : "네 실습의 ")', '"세 실습의 "'),
        ('(assigned ? "" : "같은 주제를 고른 뒤 ")', '"같은 주제를 고른 뒤 "'),
    ]:
        script = change(script, before.encode(), after.encode())
    return change(html[:opening], pin(original), pin(script)) + script + html[closing:]


def instructor_page(lessons):
    template = read(Path(__file__).parent.resolve(), "python_first_class.html")
    for tag in ("style", "script"):
        body, = re.findall("<" + tag + ">(.*?)</" + tag + ">", template, re.S)
        template = change(template, "@@" + tag + "@@", pin(body.encode()).decode())
    return change(template, "@@lessons@@", encoded(lessons).decode().replace("<", "\\u003c")).encode()


def build(template, output, bundle=None):
    output = output.absolute()
    if os.path.lexists(output) or output.parent.resolve() != output.parent or not output.parent.is_dir():
        raise ValueError("기존 자료를 보호하려면 새 결과 폴더를 지정하세요.")
    if bundle is not None:
        bundle = bundle.absolute()
        if (os.path.lexists(bundle) or bundle.parent != output.parent or bundle.suffix != ".zip"
                or bundle.name.casefold() == output.name.casefold()):
            raise ValueError("교수자용 ZIP은 결과 폴더 옆의 새 .zip 파일로 지정하세요.")
    runtime = browser.read_template(template.absolute(), packaged=True)
    records, lessons, handouts, notes = [], [], {}, []
    for key in TOPICS:
        doc, uploads, public, code = material(key)
        records.append((doc, uploads))
        lessons.append(public)
        handouts[f"instructor/Cafe-{key}-Instructor-Only.zip"] = single(doc, uploads)
        handouts[f"student/Autograde-{key}.zip"] = browser._render_zip(runtime, public, course=True)
        notes.append(dict(key=key, topic=TOPICS[key], title=doc["title"], partial=code["negative"],
                          solution=code["solution"], tests=doc["tests"]))
    handouts[TERM] = collection(records)
    handouts[ROOM] = classroom(handouts["student/Autograde-01-functions.zip"], lessons)
    handouts["START.html"] = instructor_page(notes)
    handouts["SHA256SUMS"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(handouts.items())
    ).encode()
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "Campus-Cafe"
        root.mkdir(mode=0o700)
        for name, data in handouts.items():
            path = root / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(data)
            path.chmod(0o600)
        if bundle is not None:
            packed = Path(tmp) / "instructor.zip"
            with ZipFile(packed, "x") as archive:
                for name, data in sorted(handouts.items()):
                    method = ZIP_STORED if name.endswith(".zip") else ZIP_DEFLATED
                    archive.writestr(ZipInfo("Campus-Cafe/" + name), data, compress_type=method)
            with ZipFile(packed) as archive:
                check(all(archive.read("Campus-Cafe/" + name) == data for name, data in handouts.items()))
            packed.chmod(0o600)
            os.link(packed, bundle)
        try:
            check(not os.path.lexists(output))
            root.rename(output)
        except BaseException:
            if bundle is not None and not bundle.is_symlink() and bundle.is_file() and bundle.samefile(packed):
                bundle.unlink()
            raise
    print("교수자용 초안 3개와 학생용 실습실을 만들었습니다. 학생에게는 student 폴더 안의 자료만 배포하세요.")


if __name__ == "__main__":
    os.umask(0o077)
    arg = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    arg.add_argument("--template", type=Path, required=True, help="Verified Autograde-Python-Lab.zip")
    arg.add_argument("--output", type=Path, required=True, help="New folder for private instructor use")
    arg.add_argument("--bundle", type=Path, help="Optional new instructor-only ZIP next to the folder")
    args = arg.parse_args()
    build(args.template, args.output, args.bundle)
