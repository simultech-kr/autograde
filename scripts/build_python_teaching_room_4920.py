"""Assemble the offline professor's classroom. Only reviewed release assets may enter the ZIP."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from build_python_teaching_4920 import approved, packet, _read
finally:
    sys.path.pop(0)


PACKAGES = {
    "faculty": ("Autograde-Python-Teaching", "b318765c394a363dc5ee1916d74ada69011d45c7e77a55e7f853881a58df9f6e"),
    "evidence": ("Autograde-Python-Validation", "a62d1a632847edf3cb78474723df4aeb4c23419440a92be725b1a47069c6d5fe"),
    "field": ("Autograde-Field", "dd95205136d2f1d85a03f4a14d8dec4821f21c2563595421a134cd8e8955968f"),
}
SCREENS = {
    "third-score.png": "c2b9c73da9b4be2933d871408dec84c5ae3e7e1e58a8f2050d2881f4c144e330",
    "third-followup.png": "d516a1fcfd3182095e2d10b58778862dd9d89786b876d40551534732e37654bf",
    "third-submission.png": "d168579a7f6178b780b1e2f92abbc17a52a5bddd590acdbd7832056063d9531a",
}
CHECKER = "check_python_student_windows_4920.py"


def render(text, tags):
    for tag in tags:
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", text, flags=re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        mark = f"@@{tag}@@"
        if text.count(mark) != 1:
            raise ValueError("화면 파일의 콘텐츠 보안 정책을 확인하세요.")
        text = text.replace(mark, "sha256-" + pin)
    if "@@" in text:
        raise ValueError("미완성 안내 화면입니다.")
    return text.encode()


def guide():
    source = HERE.parent / "docs/operations/python-student-windows-4920.md"
    text = approved(source, "3f1dc208d982d07ba36ab266da6c6f635a76e779a961bbac06d198d356d64c8e").decode()
    text = text.split("## 3.", 1)[0].rstrip()
    return (text.replace("[R10.49.20 교수자 체험판](python-r1049-20.md)", "R10.49.20 교수자 체험판")
            .replace("[좌석 교대 절차](python-student-seat.md)", "학교의 공용 좌석 교대 절차")
            .replace("**student 폴더", "**faculty 안의 student 폴더")
            .replace("저장소 루트로", "이 안내문이 있는 checks 폴더로")
            .replace(".\\scripts\\", ".\\") + "\n").encode()


def build(delivery, screens):
    templates = HERE / "faculty_tryout"
    front = (templates / "teaching-room-4920.html").read_text(encoding="utf-8")
    shared, = re.findall(r"<style>(.*?)</style>", front, flags=re.S)
    review = (templates / "review-4920.html").read_text(encoding="utf-8").replace("@@shared@@", shared)
    files = {"review.html": render(review, ("style",))}
    for prefix, (name, pin) in PACKAGES.items():
        raw = approved(delivery / f"{name}-R10.49.20.zip", pin)
        with ZipFile(BytesIO(raw)) as archive:
            for name in archive.namelist():
                path = PurePosixPath(name)
                key = prefix + "/" + name
                if (path.is_absolute() or ".." in path.parts or str(path) != name or
                        "\\" in name or ":" in name or key in files):
                    raise ValueError("허용하지 않는 자료 경로입니다.")
                files[key] = archive.read(name)
    for name, pin in SCREENS.items():
        files["screens/" + name] = approved(screens / name, pin)
    examples = HERE.parent / "src/autograde/workshops/python_bicycle/instructor"
    files["faculty/first.py"] = approved(examples / "partial.py",
        "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d")
    files["faculty/revised.py"] = approved(examples / "solution.py",
        "e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89")
    files["walkthrough.html"] = approved(delivery / "Autograde-Python-Mac-Live-R10.49.20/수업 시연 안내.html",
        "24827160b6835172421c8ca2691e547604f1ddcda9f303abc5b506654283d846")
    files["checks/" + CHECKER] = approved(HERE / CHECKER,
        "f9ee070fd4323a18e315f2e6d28563371d4ec034fc3544a80d057626a595984e")
    files["checks/Windows.md"] = guide()
    texts = {name: b64encode(files[name]).decode("ascii")
             for name in ("faculty/first.py", "faculty/revised.py", "checks/Windows.md", "checks/" + CHECKER)}
    files["START.html"] = render(front.replace("@@downloads@@", json.dumps(texts)), ("style", "script"))
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {key}\n" for key, data in files.items()).encode()
    return packet(files)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    for name in ("delivery", "screens"):
        parser.add_argument("--" + name, required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    target = (args.output or args.check).absolute()
    if target.suffix != ".zip" or target.parent.resolve() != target.parent:
        parser.error("실제 폴더 아래 새 ZIP 경로를 사용하세요.")
    try:
        payload = build(args.delivery, args.screens)
        if args.check:
            if _read(target, 56 << 20) != payload:
                parser.error("원본과 다른 ZIP입니다.")
        else:
            with target.open("xb") as stream:
                stream.write(payload)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(sha256(payload).hexdigest(), target.name)
