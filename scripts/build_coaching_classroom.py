"""Assemble or verify the R10.49.32 offline professor ZIP using the reviewed .31 lesson pair."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom_receiving as receiving, build_python_coaching as coaching
from scripts import build_python_acceptance, build_python_visit as visit
from scripts.build_cohort_portable import _manifest, _read
from scripts.institution_packages import digest, require

RELEASE = "R10.49.32"
NAME = f"Autograde-Python-Professor-{RELEASE}.zip"
CLASSROOM = f"Autograde-Python-Classroom-{RELEASE}"
COMPARISON = {
    "Autograde-Compare.pyz": "6702906f24f18bb098224a71cc49da1e9c8e6fe1dc2320cd66ba01dc91ff654c",
    "review-targets.json": "6f7ac1b594c5e2c7b030ebf62e571abd5b55a7d3b5a2f70bb477294667f023ce",
}
VERIFIER = "e7f4b2fc8c2afad9e57a93764d9aed188ec54c2fe725534c65b0e3082c7d692f"
VISIT = "professor/Autograde-Python-Visit-R10.49.31.zip"
VISIT_PIN = receiving.VISITS["R10.49.31"]
STUDENT = visit.STUDENT
STUDENT_PIN = receiving.FEEDBACK_STUDENT
PROFESSOR_FILES = {
    visit.TEACHER: visit.LESSON,
    "professor/MAKE-LESSON.html": visit.EDITOR,
    "professor/Browser-Notices.zip": "809e67e4bbbcc623951375012ce97d814a2f62be0f371e669333f8318351dfb6",
}
START = Path(__file__).with_name("python_coaching_start.html")
START_SHA = "9e60b90652d4b985e257729f44f31e100339d3535b839a686d944a00d07ebd93"
COACHING_SHA = "416b1a125c0c26efd40e1b90fe8c314018257d4f9f338859c4b019b9714470f9"


def _recovery() -> bytes:
    """The .32 browser recognises a presentation ZIP by its first entry, Feedback.html."""
    style = """html{color-scheme:light dark;font:17px/1.7 system-ui,sans-serif}
body{max-width:38rem;margin:6vh auto;padding:0 1.2rem;word-break:keep-all;overflow-wrap:anywhere}
h1{font-size:1.7rem;letter-spacing:-.04em;line-height:1.4}
code{display:block;padding:1rem;border:1px solid;border-radius:.5rem;font-size:.92rem}
a{display:inline-block;padding:.65rem 0;text-underline-offset:.2rem}"""
    pin = b64encode(sha256(style.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<title>시연 ZIP에서 과제 등록 파일 찾기 · Autograde</title><style>{style}</style></head>
<body><main><strong>Autograde · 교수자 전용</strong>
<h1>과제 가져오기에서 시연 ZIP 전체를 선택하셨나요?</h1>
<p>먼저 화면 공유와 프로젝터를 끄세요. 교수자용 파일에는 정답과 비공개 채점 자료가 있습니다.</p>
<p>시연 ZIP을 한 번 풀고, 교수자 포털에서 <b>과제 가져오기</b>를 여세요.
문자열 실습 과제는 아래 파일을 압축 그대로 선택합니다.</p>
<code>{visit.TEACHER}</code>
<p>미리보기에서 과제명을 확인한 뒤 마감을 설정하고 비공개 초안으로 저장하세요.
학생에게는 <b>student</b> 폴더의 연습 ZIP만 전달하세요.</p>
<a href="START.html">시연 시작 화면 열기</a></main></body></html>
""".encode()


def assemble(source: Path) -> dict[str, bytes]:
    # The source may also contain administrator files. Never walk it, copy its
    # manifest or use its own checksums to authorise a classroom handout.
    start = _read(START, 64 << 10, START_SHA)
    lesson = coaching.render()
    require(digest(lesson) == COACHING_SHA, "검토한 교수자 사례와 수업 화면을 확인하세요.")
    student = _read(source / STUDENT, *STUDENT_PIN)
    package = _read(source / VISIT, *VISIT_PIN)
    with ZipFile(BytesIO(student)) as public, ZipFile(BytesIO(package)) as private:
        require(public.namelist() == [visit.PAGE] and public.getinfo(visit.PAGE).file_size <= 20 << 20,
                "학생용 ZIP에는 연습용 HTML만 있어야 합니다.")
        require(private.read(STUDENT) == student, "교수자 시연에 포함된 학생용 ZIP과 다릅니다.")
        example = private.read("TRY.html")
        require(visit.try_page(public.read(visit.PAGE)) == example,
                "학생 실습과 교수자 시연의 문자열 과제가 다릅니다.")
        # Only the registration ZIP, editor and their notices belong alongside the lesson.
        # The older full presentation archive is an input, never an upload candidate.
        files = {"Feedback.html": _recovery(), "START.html": start, "professor/Coaching.html": lesson,
                 "professor/visit/TRY.html": example, STUDENT: student}
        for name, expected in PROFESSOR_FILES.items():
            require(private.namelist().count(name) == 1, f"교수자용 시연 파일을 확인하세요. {name}")
            files[name] = private.read(name)
            require(digest(files[name]) == expected, f"검토한 교수자용 원본과 다릅니다. {name}")
    files["SHA256SUMS"] = _manifest(files)
    return files


def classroom(source, output, comparison, *, check):
    """Recreate all three audience ZIPs and the external verification tools."""
    from scripts import build_classroom_update as update

    tools = {name: _read(comparison / name, 2 << 20, pin) for name, pin in COMPARISON.items()}
    files = assemble(source)
    package = build_python_acceptance._archive(files)
    with TemporaryDirectory(dir=output.parent) as tmp:
        server = Path(tmp) / receiving.COACHING_SERVER
        update.build(source / "server", server, target=32)
        folder = output if check else Path(tmp) / CLASSROOM
        options = dict(edition=RELEASE, guide="python_classroom_handoff_32.md",
                       comparison=tools, verifier_pin=VERIFIER)
        if not check:
            visit._classroom(folder, server, files, package, False, **options)
        visit._classroom(folder, server, files, package, True, **options)
        pin = digest((folder / "SHA256SUMS").read_bytes())
        if not check:
            if os.path.lexists(output):
                raise FileExistsError("기존 배포 폴더를 보존하고 새 경로를 지정하세요.")
            folder.rename(output)
    return dict(release=RELEASE, audience="classroom", manifest_sha256=pin,
                signed=False, production_approved=False)


def build(source: Path, output: Path, *, check=False, comparison=None):
    source = Path(os.path.abspath(source))
    output = Path(os.path.abspath(output))
    expected = NAME if comparison is None else CLASSROOM
    require(output.name == expected and output.parent.resolve(strict=True) == output.parent
            and not output.is_symlink() and not output.is_relative_to(source)
            and output.parent.name.casefold() != "student",
            f"원본 및 학생 폴더 밖에 {expected} 경로를 지정하세요.")
    if not check and os.path.lexists(output):
        raise FileExistsError("기존 파일을 보존하고 새 경로를 지정하세요.")
    if comparison is not None:
        return classroom(source, output, comparison, check=check)
    raw = build_python_acceptance._archive(assemble(source))
    pin = digest(raw)
    if check:
        require(_read(output, len(raw), pin) == raw, "교수자용 ZIP 원본을 확인하세요.")
    else:
        # Publish only a complete build, even when two operators choose the same destination.
        with TemporaryDirectory(dir=output.parent) as tmp:
            staged = Path(tmp) / NAME
            staged.write_bytes(raw)
            staged.chmod(0o600)
            os.link(staged, output)
    return dict(release=RELEASE, audience="instructor", sha256=pin, bytes=len(raw),
                student_sha256=STUDENT_PIN[1], signed=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True, help="R10.49.32 coaching folder")
    parser.add_argument("--output", type=Path, required=True, help=f"New path ending in {NAME}")
    parser.add_argument("--comparison", type=Path,
                        help=f"Folder with the reviewed .32 comparator. Builds {CLASSROOM} instead of a ZIP.")
    parser.add_argument("--check", action="store_true", help="Compare an existing ZIP without writing it")
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
