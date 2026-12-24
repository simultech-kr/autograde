"""Create a four-page, offline Python teaching preview from reviewed evidence."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from . import build_faculty_tour as tour, build_ubuntu_rehearsal as release, ubuntu_rehearsal_report as report
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_faculty_tour as tour, build_ubuntu_rehearsal as release, ubuntu_rehearsal_report as report
    finally:
        sys.path.pop(0)

ROOT = Path(__file__).resolve().parent
VERSION = "R10.48"
CLASSROOM = "Autograde-Python-Classroom-20-Mac-R10.48.html"


def pages(screens, record):
    # Never attach the incoming JSON, the screenshot directory or an instructor ZIP.
    pins = release.RELEASES[VERSION]
    profile = dict(release=VERSION, kit_sha256=pins[release.KIT], runner_sha256=pins[release.RUNNER],
                   image_platform="linux/arm64", arch="arm64", workers=8, guidance={},
                   image_sha256="457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
    passed, summary = report.render(record, profile, (ROOT / "ubuntu_rehearsal_report.html").read_text("utf-8"), 0)
    if not passed:
        raise ValueError("R10.48 Mac 모의 수업 20명과 두 회차의 채점 결과를 확인하세요.")
    return {
        "START.html": (ROOT / "faculty_tryout/showcase.html").read_bytes(),
        "lesson.html": tour.render(screens, mac_class=True),
        CLASSROOM: summary.encode(),
        "writing.html": (ROOT.parent / "design/prototypes/technical-writing.html").read_bytes(),
    }


def build(screens, record, output):
    if output.suffix != ".zip" or output.parent.resolve(strict=True) != output.absolute().parent:
        raise ValueError("기존 폴더에서 새 ZIP 파일명을 선택하세요.")
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, raw in pages(screens, record).items():
            archive.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    data = buffer.getvalue()
    with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("screens", "record", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    print(build(args.screens, args.record, args.output), args.output.name)
