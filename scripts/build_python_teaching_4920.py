"""Build the offline faculty demo from approved, synthetic R10.49.20 inputs."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from installation_review.kit import _read
finally:
    sys.path.pop(0)

# Only these explicit files go into the demo. Never glob a professor's working files,
# a classroom data directory or a browser screenshot folder into a deliverable.
STUDIO = {
    "MAKE-LESSON.html": "cffc56ee4e36e614a577e4df1bead332e54d3424bed8f123ded084fb903fe070",
    "Instructor.zip": "211f544b7e2a2de00d3a7c271a6d00dda5e5e9e5d7a7eae0e6eca9fb41866d31",
    "Student.zip": "e7c25def5db2c68503856be740dad61a4a68dc124dbd5c6db15d37d06ad01c93",
}
SCREENS = {
    "offline-save.png": "7fc5f41a4adebfa44fcd3ad8f002b525768c73a9767f1bb87eea5daded2e6fcb",
    "guided-comparison.png": "e38cddc6999ef9ec48b27d3aa464acd103756983f183878d2a74a3dc8adb77e8",
    "guided-correction.png": "679bee459870b950f01c8a887205321bfd59abcec200130b96236b2bd87ac5d6",
    "guided-grade.png": "25ae3c6ab16e3c963d04c95e196890726773fb18ec83b33484f96bf655fef1b2",
}
CAFE = "316d3be06027d5b110940ce57926955c8f72331a3ad5d97f62d73b9b60dabb95"


def approved(path, expected):
    raw = _read(path.absolute(), 24 << 20)
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"검토한 시연 파일과 일치하지 않습니다. {path.name}")
    return raw


def start():
    text = (HERE / "faculty_tryout/python-class.html").read_text(encoding="utf-8")
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", text, flags=re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        if text.count("@@" + tag + "@@") != 1:
            raise ValueError("시연 페이지 구성을 확인하세요.")
        text = text.replace("@@" + tag + "@@", "sha256-" + pin)
    return text.encode()


def packet(items):
    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        for name, data in items.items():
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            method = ZIP_DEFLATED if name.endswith(".html") else ZIP_STORED
            archive.writestr(info, data, compress_type=method)
    return raw.getvalue()


def build(studio, screens, cafe):
    material = {name: approved(studio / name, pin) for name, pin in STUDIO.items()}
    files = {"START.html": start(), "MAKE-LESSON.html": material["MAKE-LESSON.html"],
             "Instructor.zip": material["Instructor.zip"],
             "student/Autograde-Bicycle.zip": material["Student.zip"],
             "student/Autograde-Cafe.zip": packet({"Autograde-Cafe.html": approved(cafe, CAFE)})}
    files.update({"screens/" + name: approved(screens / name, digest) for name, digest in SCREENS.items()})
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {key}\n" for key, data in files.items()).encode()
    return packet(files)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    for name in ("studio", "screens", "cafe"):
        parser.add_argument("--" + name, required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    target = (args.output or args.check).absolute()
    if target.suffix != ".zip" or target.parent.resolve() != target.parent:
        parser.error("실제 폴더 아래 새 ZIP 경로를 사용하세요.")
    try:
        payload = build(args.studio, args.screens, args.cafe)
        if args.check:
            if _read(target, 48 << 20) != payload:
                parser.error("시연 자료가 일치하지 않습니다.")
        else:
            with target.open("xb") as stream:
                stream.write(payload)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(sha256(payload).hexdigest(), target.name)

