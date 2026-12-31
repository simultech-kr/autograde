"""Assemble the single-lesson instructor demonstration from the approved portal, offline."""
from __future__ import annotations

import argparse
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tarfile import open as tar_open
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import field_briefing
from scripts import build_classroom_receiving as verification
from scripts import build_cohort_receiving as received, build_python_acceptance as archive
from scripts import build_python_feedback_walkthrough as walkthrough, faculty_browser_evidence as evidence
from scripts import python_practice_feedback as hints
from scripts.build_cohort_portable import _manifest
from scripts.build_professor_workshop import publish
from scripts.institution_packages import digest, require

RELEASE = "R10.49.30"
NAME = f"Autograde-Python-Visit-{RELEASE}.zip"
STUDENT = "student/Autograde-Python-Lab.zip"
TEACHER = "professor/Autograde-Instructor-Python.zip"
CLASS = f"Autograde-Python-Classroom-{RELEASE}"
PAGE = "Autograde-Python-Lab.html"
PACK = "79554b51e1d9f0cb1f7e22f9d59034db96ff747c0657161289bad4061c3c32c2"
PORTAL = "feeab9d3a2fbc817c2d2d9c49e41ad54d173d7c0eb2c20134eee6978a7f3c768"
LESSON = "7cf82a8e6ea05c5c04ed173a8c64162b75a17787b68d82bbb7d36afd260e781a"
CAPTURES = ROOT / "docs/operations/python-feedback-1049-30"
STORY = "52920500be366a55d2f3ae86afa8ab2031fde96c4b6976eacac34546927de75b"


def read_pinned(path: Path, pin: str, maximum: int) -> bytes:
    raw = received._read(path.absolute(), maximum)
    require(digest(raw) == pin, f"검토한 파일과 일치하지 않습니다. {path.name}")
    return raw


def studio(server: Path) -> bytes:
    """Read a fixed entry of the pinned distribution. Do not execute the received ZIP."""
    pack = read_pinned(server, PACK, 20 << 20)
    with ZipFile(BytesIO(pack)) as z:
        standard = z.read("server/standard.tar.gz")
    with tar_open(fileobj=BytesIO(standard), mode="r:gz") as t:
        raw = t.extractfile("Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip").read()
    with ZipFile(BytesIO(raw)) as z:
        lab = z.read(PAGE)
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from autograde.python_faculty_studio import _from_lab
        editor = _from_lab(lab, bulk=True)
    finally:
        sys.path.pop(0)
    require(digest(editor) == PORTAL, "서버의 배포용 편집기 버전을 확인하세요.")
    # Retain the signed-off editor JS, grading format, public projection and
    # runtime. The student page shell is a pair of base64 fields in JSON.
    marker = b'"studentShell":'
    require(editor.count(marker) == 1, "학생 연습 화면이 없습니다.")
    start = editor.index(marker) + len(marker)
    end = editor.index(b"]", start) + 1
    head, tail = [base64.b64decode(v, validate=True) for v in json.loads(editor[start:end])]
    shell = hints.enhance_shell(head, tail)
    encoded = json.dumps([base64.b64encode(v).decode() for v in shell], separators=(",", ":")).encode()
    return editor[:start] + encoded + editor[end:]


def prepare_sample(editor: bytes):
    """Generate the same synthetic exercise used for real HTTPS/Docker assessment."""
    from playwright.sync_api import sync_playwright

    sys.path.insert(0, str(ROOT / "tests/isolated"))
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from test_institution_own_lesson import _long_lesson
    finally:
        del sys.path[:2]
    errors = []
    with TemporaryDirectory() as folder, sync_playwright() as pw, \
            pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome, \
            chrome.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
        path = Path(folder).resolve() / "MAKE-LESSON.html"
        path.write_bytes(editor)
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.goto(path.as_uri())
        teacher, public = _long_lesson(page)
        require(not errors and not ctx.cookies(), "오프라인 출제 검증에 실패했습니다.")
    require(digest(teacher) == LESSON, "서버에서 검증한 교수자 과제와 다릅니다.")
    return teacher, public


def welcome(public: bytes) -> bytes:
    page = Path(__file__).with_name("python_visit.html").read_text(encoding="utf-8")
    page = page.replace("@@size@@", str(len(public))).replace("@@digest@@", digest(public))
    for tag in ("style", "script"):
        body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        pin = "sha256-" + base64.b64encode(bytes.fromhex(digest(body))).decode("ascii")
        page = page.replace(f"@@{tag}@@", pin)
    require("@@" not in page, "시작 화면에 채워지지 않은 항목이 있습니다.")
    return page.encode()


def try_page(student: bytes) -> bytes:
    """Open on the same publicly shown first attempt. Nothing private goes into the exercise."""
    require(digest(student) == LEARNER_HTML, "학생용 화면의 버전을 확인하세요.")
    original = json.dumps("line = input()\n# 한 줄을 출력하세요.\n", ensure_ascii=False).encode()
    initial = json.dumps("s = input()\nprint(s[:409] + '!' + s[410:])\n").encode()
    require(student.count(original) == 1, "공개 시작 코드가 다릅니다.")
    return student.replace(original, initial)


def assemble(editor: bytes, teacher: bytes, public: bytes) -> dict[str, bytes]:
    require(digest(editor) == EDITOR, "교수자 편집기 지문을 확인하세요.")
    require(digest(teacher) == LESSON and digest(public) == LEARNER_ZIP,
            "긴 문자열 예제의 두 ZIP을 검토한 브라우저에서 다시 생성하세요.")
    with ZipFile(BytesIO(public)) as lab:
        require(lab.namelist() == [PAGE] and lab.getinfo(PAGE).file_size <= 20 << 20,
                "학생 ZIP에는 연습 화면 한 개만 있어야 합니다.")
        student = lab.read(PAGE)
    story = walkthrough.render(CAPTURES)
    require(digest(story) == STORY, "승인한 채점 비교 자료를 사용하세요.")
    files = {"START.html": welcome(public), "Feedback.html": story, "TRY.html": try_page(student),
             "REPORT.html": field_briefing.faculty_report(target=30),
             "README.md": Path(__file__).with_name("python_visit.md").read_bytes(),
             "professor/MAKE-LESSON.html": editor, TEACHER: teacher, STUDENT: public}
    nested = STUDENT + "!/" + PAGE
    files["professor/Browser-Notices.zip"] = evidence._bundle(
        {**files, nested: student}, (("TRY.html", "data"), ("professor/MAKE-LESSON.html", "runtime"),
                                    (nested, "data")), RELEASE, NAME, "교수자 시연과 학생 실습")
    files["SHA256SUMS"] = _manifest(files)
    return files


def _classroom(folder, server, files, raw, check, *, edition=RELEASE,
               guide="python_classroom_handoff.md",
               comparison=None,
               verifier_pin="60f07817182769a9996ac00c73c9e0e3ff4a4190d55f8518c5d696a6883563fc"):
    """Keep the external verifier outside the artifact its manifest authenticates."""
    spec = verification.catalog(edition)
    visit = spec.instructor
    update = next(n for n, entry in spec.packages.items() if entry[0] == "institution")
    require((len(raw), digest(raw)) == spec.packages[visit][2:],
            "검증되지 않은 시연 ZIP입니다. 배포 목록을 확인하세요.")
    contents = {visit: raw, STUDENT: files[STUDENT],
                update: read_pinned(server, spec.packages[update][3], spec.packages[update][2]),
                "README.md": Path(__file__).with_name(guide).read_bytes()}
    if comparison is not None:
        require(set(comparison) == {"Autograde-Compare.pyz", "review-targets.json"},
                "설치 대조 도구와 검토 목록을 확인하세요.")
        contents.update(comparison)
    if not check:
        folder.mkdir(mode=0o700)
    publish(folder / visit[:-4], files, check)
    for name, data in contents.items():
        target = folder / name
        if check:
            require(received._read(target, len(data)) == data, f"배포 자료가 다릅니다. {name}")
        else:
            target.parent.mkdir(mode=0o700, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
    pins = verification.prepare(folder, folder / "verify", check=check, edition=edition)
    require(pins[spec.tool] == verifier_pin,
            "외부 검증 도구의 지문이 다릅니다.")
    hashed = {**contents, **{visit[:-4] + "/" + name: data for name, data in files.items()}}
    sums = _manifest(hashed) + "".join(f"{h}  verify/{n}\n" for n, h in sorted(pins.items())).encode()
    if check:
        require(received._read(folder / "SHA256SUMS", len(sums)) == sums
                and {f.name for f in folder.iterdir()} == ({visit, visit[:-4], update,
                                                           "student", "verify", "README.md", "SHA256SUMS"}
                                                          | set(comparison or ()))
                and {f.name for f in (folder / "student").iterdir()} == {Path(STUDENT).name},
                "배포 목록이나 학생 폴더를 확인하세요.")
    else:
        with (folder / "SHA256SUMS").open("xb") as out:
            out.write(sums)


def build(server: Path, output: Path, *, check=False, classroom=False):
    output = output.absolute()
    dest = output.with_name(NAME)
    expected = CLASS if classroom else NAME[:-4]
    require(output.name == expected and output.parent.resolve(strict=True) == output.parent
            and not output.is_symlink(), "실제 경로의 " + expected + " 폴더를 지정하세요.")
    if not check and (os.path.lexists(output) or (not classroom and os.path.lexists(dest))):
        raise FileExistsError
    editor = studio(server)
    require(digest(editor) == EDITOR, "교수자 실습 편집기 버전이 다릅니다.")
    files = assemble(editor, *prepare_sample(editor))
    raw = archive._archive(files)
    if classroom:
        if check:
            _classroom(output, server, files, raw, True)
        else:
            with TemporaryDirectory(dir=output.parent) as tmp:
                stage = Path(tmp) / CLASS
                _classroom(stage, server, files, raw, False)
                _classroom(stage, server, files, raw, True)
                if os.path.lexists(output):
                    raise FileExistsError
                stage.rename(output)
    elif check:
        publish(output, files, check=True)
        require(received._read(dest, len(raw)) == raw, "교수자용 ZIP을 확인하세요.")
    else:
        with TemporaryDirectory(dir=output.parent) as tmp:
            parcel = Path(tmp) / "visit.zip"
            parcel.write_bytes(raw)
            os.link(parcel, dest)
            try:
                publish(output, files, check=False)
            except BaseException:
                if dest.samefile(parcel):
                    dest.unlink()
                raise
    return dict(release=RELEASE, files=len(files), size=len(raw), sha256=digest(raw),
                student_sha256=LEARNER_ZIP, signed=False, production_approved=False)


EDITOR = "ebd36ce49a88a4e4bb1b9fe4d0ec9dee3dc074180c1dc485c7aa66aa373144ac"
LEARNER_ZIP = "3507f796a75099c0afe2b162adb2717b18b3baf6c32bd09c39e11d1fe7bab2cc"
LEARNER_HTML = "43369e4d82885501b99a6bbf068586641469b0803ccfab8083dff8a807890bbd"


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--update", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--classroom", action="store_true", help="교수자·학생·전산용 자료와 독립 검증 도구를 함께 준비합니다.")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.update, args.output, check=args.check, classroom=args.classroom), ensure_ascii=False))
    except FileExistsError:
        parser.error("기존 배포 파일은 덮어쓰지 않습니다. 새 폴더에서 만들거나 --check로 확인하세요.")
    except ValueError as error:
        parser.error(str(error))
