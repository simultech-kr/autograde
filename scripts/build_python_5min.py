"""Build the five-minute, offline Python tour from reviewed synthetic data.

python3.12 -ISB scripts/build_python_5min.py --lab Autograde-Python-Lab.zip --output NEW.zip
Optionally add --instructor-dir pointing to check_studio_case_isolation.py's output
and use a new *-Instructor-Only.zip. Only the two named, reviewed files are added.
No installed courses are scanned. Do not use real student captures here.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
_original_path = sys.path.copy()
sys.path.insert(0, str(HERE))
try:
    import build_python_resume_demo as tour
finally:
    sys.path[:] = _original_path

SCREENS = HERE / "faculty_tryout" / "5min-screens"
# The bicycle screens come from test_python_practice_portal.py. The remaining
# three are check_semester_basis.py's separate, two-student synthetic fixture.
REVIEW = {
    "latest-grade": tour.CAPTURES["latest-grade"],
    "restored-grade": tour.CAPTURES["restored-grade"],
    "latest-editor": tour.CAPTURES["latest-editor"],
    "latest-light-1366-before": "17300c1ea820a8f3e49fb2dcf6a4f429f843c0e6546fe0270d87a883fcacd844",
    "latest-light-1366-after": "64ae7c935b004447f03e46afaa2b4b9869f2dc55dcbb12e5b11c6c61d54e95d7",
    "best-dark-360-after": "e4d0463abe9823702f00d8b481ae99670c34ca2cece7740a213d1d94363b3ad9",
}
PRACTICE_SHA256 = "6cd162d5f0ac502f1441c132fcbd97539052d009961f8fae0eee85e7daea32c0"
MEMBERS = ("START.html", "practice.html", "scores.html")
EDITOR = "MAKE-LESSON.html"
PRIVATE = {
    EDITOR: "7f49fb1ffec3866410fd5af03e962b85ab63fa8e412b024641cbd69ae31f2c37",
    "Autograde-Instructor-Python.zip": "95b387c44a63c9ef004a8f06d095bd8225c007bec6446f173f5becfddff8b03c",
}


class LocalPages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "a":
            if attributes.get("target") != "_blank" or attributes.get("rel") != "noopener":
                raise ValueError("새 탭으로 열리는 시연 링크를 확인하세요.")
            self.links.append(attributes.get("href"))
        elif "href" in attributes or tag in {"form", "object", "iframe", "embed", "base"}:
            raise ValueError("오프라인 시연에 외부 문서를 넣을 수 없습니다.")
        if "src" in attributes and (tag != "img" or not (attributes["src"] or "").startswith("data:image/png;base64,")):
            raise ValueError("검토한 내장 화면만 사용할 수 있습니다.")


def render(name: str, images: dict[str, str], links: tuple[str, ...], *, instructor=False) -> bytes:
    page = tour.field._text(HERE / "faculty_tryout" / name)
    if name == "five-minutes.html":
        panel = tour.field._text(HERE / "faculty_tryout" / "studio-entry.html") if instructor else ""
        page = page.replace("@studio@", panel).replace("@audience@", "교수자 전용" if instructor else "시연용")
        page = page.replace("@tabs@", "정답이 포함된 교수자용 파일입니다. 학생에게 전달하지 마세요."
                            if instructor else "두 화면은 새 탭에서 열립니다.")
    for key, digest in images.items():
        token = "@" + key + "@"
        if page.count(token) != 1:
            raise ValueError("화면 구성 확인 필요 " + key)
        png = tour.reviewed(SCREENS / (key + ".png"), digest)
        page = page.replace(token, "data:image/png;base64," + b64encode(png).decode())
    for tag in ("style", "script"):
        bodies = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        if not bodies and tag == "script" and name == "five-minutes.html":
            continue
        token = "'sha256-@" + tag + "@'"
        if len(bodies) != 1 or page.count(token) != 1:
            raise ValueError("시연 화면의 콘텐츠 정책을 확인하세요.")
        page = page.replace(token, tour.field._pin(bodies[0]))
    if re.search(r"@[a-zA-Z0-9_-]+@", page):
        raise ValueError("시연 화면에 누락된 입력이 있습니다.")
    checker = LocalPages()
    checker.feed(page)
    checker.close()
    if tuple(checker.links) != links:
        raise ValueError("시연 파일을 여는 링크를 확인하세요.")
    return page.encode()


def instructor_files(folder: Path, output: Path) -> dict[str, bytes]:
    if not output.name.endswith("-Instructor-Only.zip") or folder.is_symlink() or not folder.is_dir():
        raise ValueError("교수자 시연 자료와 -Instructor-Only.zip으로 끝나는 파일명을 확인하세요.")
    files = {}
    for name, expected in PRIVATE.items():
        path = folder / name
        limit = (20 if name == EDITOR else 1) << 20
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            raise ValueError(f"교수자 시연 자료를 확인하세요. {name}")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"검토한 교수자 시연 자료와 다릅니다. {name}")
        files[name] = raw
    return files


def build(lab: Path, output: Path, *, instructor_dir: Path | None = None) -> str:
    if output.suffix != ".zip" or os.path.lexists(output) or not output.parent.is_dir():
        raise ValueError("기존 폴더 안에서 새 ZIP 파일 이름을 선택하세요.")
    if SCREENS.is_symlink() or not SCREENS.is_dir():
        raise ValueError("합성 수업 화면 폴더를 확인하세요.")
    private = instructor_files(instructor_dir, output) if instructor_dir is not None else {}
    links = MEMBERS[1:] + ((EDITOR,) if private else ())
    start = render("five-minutes.html", {}, links, instructor=bool(private))
    scores = render("scores.html", REVIEW, ())
    with TemporaryDirectory(dir=output.parent) as folder:
        practice = Path(folder) / "practice.html"
        tour.build(lab, SCREENS, practice, isolated=True)
        raw = practice.read_bytes()
        if sha256(raw).hexdigest() != PRACTICE_SHA256:
            raise ValueError("검토한 Python 실습 화면과 다릅니다.")
        archive = Path(folder) / "demo.zip"
        with ZipFile(archive, "x") as z:
            pages = dict(zip(MEMBERS, (start, raw, scores), strict=True))
            for name, data in (pages | private).items():
                entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100600 << 16
                z.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=8)
        digest = sha256(archive.read_bytes()).hexdigest()
        os.link(archive, output)
        return digest


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--lab", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--instructor-dir", type=Path)
    options = cli.parse_args()
    try:
        print(build(options.lab, options.output, instructor_dir=options.instructor_dir), options.output.name)
    except (OSError, KeyError, ValueError) as exc:
        cli.error(str(exc))
