"""Assemble the professor-only local index after checking the lesson and the Mac trial."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import os
from pathlib import Path
import re

from build_semester import ROOT, TEACHER_ZIP, reviewed, teacher_index


def render(folder: Path, screens: Path):
    mac = "mac/Autograde-Class-Mac-arm64.zip"
    expected = {
        mac: "6e4838fe6d4fe3f1fd127fe5ce88712aaf46cb3acc77002d8529f2df6ba7d4c2",
        "mac/START.html": "8d52f1abc3de86999b0b4b72b6655f0aa35b47742f8dce3d277d1a5e019ecbaa",
        "Autograde-Python-Faculty.html": "3a5f4ac5a771896ec6cc5de523c21eb0db02a7afed8fc3cfc1c139cfebc4a96d",
        "semester/" + TEACHER_ZIP: "81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6",
        "semester/instructor/START.html": sha256(teacher_index()).hexdigest(),
        "semester/student/Autograde-Python-02-signal.zip":
            "ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e",
    }
    html = (ROOT / "briefing.html").read_text(encoding="utf-8")
    if set(re.findall('href="([^"]+)"', html)) != set(expected):
        raise ValueError("시연 자료 링크를 확인하세요.")
    for key, digest in expected.items():
        file = folder / key
        if file.resolve(strict=True) != folder.resolve() / key or not file.is_file():
            raise ValueError(key)
        check = sha256()
        with file.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                check.update(chunk)
        if check.hexdigest() != digest:
            raise ValueError(f"확인된 R10.18 파일과 다릅니다. {key}")
    for tag in ("style", "script"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.S)
        html = html.replace("@" + tag.upper() + "@", b64encode(sha256(block.encode()).digest()).decode())
    lesson = reviewed("02-signal")
    for role, slot in (("negative", "FIRST"), ("solution", "LAST")):
        data = (screens / (role + ".png")).read_bytes()
        if len(data) > 256_000 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(role)
        html = html.replace("@" + role.upper() + "@", b64encode(data).decode())
        html = html.replace("@" + slot + "@", escape(lesson[role + ".py"]))
    if re.search("@[A-Z]+@", html):
        raise ValueError("누락된 시연 항목을 확인하세요.")
    return html.encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    page = render(args.folder, args.screens)
    with (args.folder / "START.html").open("xb") as out:
        out.write(page)
    print("교수자 전용 · 답안 포함", sha256(page).hexdigest())
