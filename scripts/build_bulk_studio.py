"""Build or check the instructor-only Python batch editor with its offline browser notices."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from autograde import python_faculty_studio as studio, python_lab_browser as lab
from scripts.build_cohort_portable import _manifest
from scripts.build_faculty_start import _read
from scripts.build_python_acceptance import _archive
from scripts.faculty_browser_evidence import studio_evidence

HTML = "MAKE-LESSON.html"
ZIP = "Autograde-Python-Studio.zip"
GUIDE = Path(__file__).with_name("studio_start_ko.txt")


def assemble(source: Path) -> dict[str, bytes]:
    source = Path(os.path.abspath(source))
    if source.resolve() != source or not source.is_file() or source.stat().st_nlink != 1:
        raise ValueError("원본 Python Lab ZIP을 선택하세요.")
    try:
        template = lab.read_template(source, packaged=True)
        lab._course_notices()
    except lab.LabUnavailable as exc:
        raise ValueError("검증한 Python Lab ZIP과 실행 환경 고지가 필요합니다.") from exc
    html = studio._from_lab(template, bulk=True)
    if sha256(html).hexdigest() != studio.BULK_STUDIO_SHA256:
        raise ValueError("검증한 교수자 편집기와 다릅니다.")
    pages = {HTML: html, "00-START-HERE.txt": _read(GUIDE).replace(b"\r\n", b"\n"),
             "Browser-Notices.zip": studio_evidence(html)}
    pages["SHA256SUMS"] = _manifest(pages)
    return {HTML: html, ZIP: _archive(pages)}


def build(source: Path, target: Path, *, check=False):
    target = Path(os.path.abspath(target))
    if target.resolve() != target:
        raise ValueError("실제 출력 폴더를 지정하세요.")
    payload = assemble(source)
    if check:
        if {path.name for path in target.iterdir()} != set(payload):
            raise ValueError("편집기 전용 폴더의 파일 구성이 다릅니다.")
    else:
        target.mkdir(mode=0o700)
        for name, data in payload.items():
            with (target / name).open("xb") as stream:
                stream.write(data)
    for name, data in payload.items():
        if _read(target / name) != data:
            raise ValueError(f"검증한 파일과 다릅니다. {name}")
    return _manifest(payload).decode()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(build(args.lab, args.output, check=args.check), end="")
    except FileExistsError:
        parser.error("새 폴더를 지정하거나 기존 폴더에 --check를 사용하세요.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
