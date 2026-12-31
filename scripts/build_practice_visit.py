"""Assemble the professor's R10.49.31 offline demonstration without rebuilding the runtime."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_python_visit as base, build_classroom_receiving as receiving
from scripts.institution_packages import digest, require

RELEASE = "R10.49.31"
NAME = f"Autograde-Python-Visit-{RELEASE}.zip"
CLASS = f"Autograde-Python-Classroom-{RELEASE}"
STUDENT, TEACHER, PAGE = base.STUDENT, base.TEACHER, base.PAGE
CAPTURES = base.ROOT / "docs/operations/evidence/python-portal-practice"
MEASUREMENTS = "4345ecb7ff698b62b10ccb4bdf19d37a38ad1bb7d9f689202b5eba68d51304a1"
STORY = "82b9d4f2a0d4519ec6a3655600b6ba21af5b5cbb698b193bbb639dbf87d92b55"


def screens():
    verified = json.loads(base.read_pinned(CAPTURES / "check.json", MEASUREMENTS, 32 << 10))
    page = base.read_pinned(CAPTURES / "index.html", STORY, 32 << 10).decode()
    files = {}
    for name, expected in verified["captures"].items():
        key = f"professor/screens/{name}"
        require(page.count(f'"{name}"') == 2, "수업 화면 원본과 확대 링크를 확인하세요.")
        page = page.replace(f'"{name}"', f'"{key}"')
        files[key] = base.read_pinned(CAPTURES / name, expected, 256 << 10)
    files["Feedback.html"] = page.replace(
        '<a href="#top">처음으로 돌아가기</a>',
        '<a href="#top">첫 장면으로</a> · <a href="START.html">시연 시작으로</a>').encode()
    files["REPORT.html"] = Path(__file__).with_name("python_practice_report.html").read_bytes()
    return files


def assemble(previous):
    size, pin = receiving.VISITS[base.RELEASE]
    raw = base.read_pinned(previous, pin, size)
    # Re-use the exact Python sample and the gradeable, separately shareable pair.
    with ZipFile(BytesIO(raw)) as z:
        files = {name: z.read(name) for name in ("TRY.html", "professor/MAKE-LESSON.html", STUDENT, TEACHER)}
        for name in ("README.md", "START.html"):
            text = z.read(name).decode()
            require(text.count(base.RELEASE) == 1, "이전 교수자 안내서의 버전을 확인하세요.")
            files[name] = text.replace(base.RELEASE, RELEASE).encode()
    with ZipFile(BytesIO(files[STUDENT])) as lab:
        student = lab.read(PAGE)
    require(files["TRY.html"] == base.try_page(student) and digest(files[TEACHER]) == base.LESSON
            and digest(files[STUDENT]) == base.LEARNER_ZIP, "실습용 과제의 원본을 확인하세요.")
    files.update(screens())
    nested = STUDENT + "!/" + PAGE
    entries = (("TRY.html", "data"), ("professor/MAKE-LESSON.html", "runtime"), (nested, "data"))
    files["professor/Browser-Notices.zip"] = base.evidence._bundle(
        {**files, nested: student}, entries, RELEASE, NAME, "교수자 시연과 학생 실습")
    files["SHA256SUMS"] = base._manifest(files)
    return files


def build(previous, output, *, check=False, update=None):
    output = output.absolute()
    expected = NAME if update is None else CLASS
    require(output.parent.resolve(strict=True) == output.parent and output.name == expected
            and not output.is_symlink(), f"실제 폴더 아래에 {expected} 경로를 지정하세요.")
    if not check and os.path.lexists(output):
        raise FileExistsError("기존 배포물을 보존하고 새 경로를 지정하세요.")
    files = assemble(previous)
    raw = base.archive._archive(files)
    pin = digest(raw)
    require(receiving.VISITS[RELEASE] == (len(raw), pin), "시연 파일과 배포 검증 목록이 다릅니다.")
    if update is not None:
        base._classroom(output, update, files, raw, check, edition=RELEASE,
                        guide="python_classroom_handoff_31.md",
                        verifier_pin="d50b36a710f83d0c3c50dfdd0a991461762854bcf6e8052fd29c92634e4aeea3")
    elif check:
        require(base.read_pinned(output, pin, len(raw)) == raw, "교수자용 시연 파일을 확인하세요.")
    else:
        with TemporaryDirectory(dir=output.parent) as tmp:
            staged = Path(tmp) / NAME
            staged.write_bytes(raw)
            staged.chmod(0o600)
            os.link(staged, output)
    return dict(edition=RELEASE, sha256=pin, bytes=len(raw), signed=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--previous", type=Path, required=True, help="Original R10.49.30 professor ZIP")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--update", type=Path, help="Include the .31 update ZIP and prepare all three handouts")
    parser.add_argument("--check", action="store_true")
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
