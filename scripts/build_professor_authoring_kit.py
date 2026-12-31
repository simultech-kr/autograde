"""Assemble a teacher-only, offline Python authoring handoff from verified inputs."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo


TEMPLATE = Path(__file__).with_name("faculty_tryout") / "python-authoring.html"
ARCHIVE = "Autograde-Python-Authoring-10.49.4-Instructor-Only.zip"
EDITOR = "MAKE-LESSON.html"
SAMPLE = "Autograde-Instructor-Python.zip"
BICYCLE = "Autograde-Instructor-Bicycle.zip"
WORKSHOP = "Autograde-Python-Workshop-R10.49.3-n1.zip"
PAGES = ("START.html", "lesson.html", "classroom-20.html", "case-review.html")
PINS = {
    EDITOR: (18_462_985, "8d2a232ba82f9ae7cb22b853133e5698d4fb96e14262e38e7d80c1b8f13281dc"),
    SAMPLE: (11_620, "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a"),
    WORKSHOP: (7_741_209, "fd67f7d5942af38939e0264c3a9cccd87c1f802a054a7dd92927318b3c3cd241"),
}


def _read(path, key):
    size, pin = PINS[key]
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != size:
        raise ValueError(f"원본 파일의 크기와 형식을 확인하세요. {key}")
    with path.open("rb") as f:
        raw = f.read(size + 1)
    if len(raw) != size or sha256(raw).hexdigest() != pin:
        raise ValueError(f"검토된 원본과 다릅니다. {key}")
    return raw


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "id" in fields:
            if fields["id"] in self.ids:
                raise ValueError("안내 화면의 요소 ID가 중복되었습니다.")
            self.ids.add(fields["id"])
        if tag == "a":
            self.links.add(fields["href"])


def home(files):
    page = TEMPLATE.read_text(encoding="utf-8")
    for tag in ("style", "script"):
        start, end = f"<{tag}>", f"</{tag}>"
        marker = "@@" + tag.upper() + "@@"
        if page.count(start) != 1 or page.count(end) != 1 or page.count(marker) != 1:
            raise ValueError(f"안내 화면의 {tag} 구성을 확인하세요.")
        text = page.split(start)[1].split(end)[0]
        page = page.replace(marker, b64encode(sha256(text.encode()).digest()).decode())
    parser = _Links()
    parser.feed(page)
    parser.close()
    if (any(link[1:] not in parser.ids for link in parser.links if link.startswith("#"))
            or {link for link in parser.links if not link.startswith("#")} != set(files)):
        raise ValueError("안내 화면에서 이동할 수 없는 링크가 있습니다.")
    return page.encode()


def collect(instructor, workshop):
    if instructor.is_symlink() or not instructor.is_dir():
        raise ValueError("교수자 원본이 들어 있는 폴더를 지정하세요.")
    # Read only the reviewed files. Never walk a private teaching directory.
    files = {"instructor-only/" + EDITOR: _read(instructor / EDITOR, EDITOR),
             "instructor-only/" + BICYCLE: _read(instructor / SAMPLE, SAMPLE)}
    with ZipFile(BytesIO(_read(workshop, WORKSHOP))) as source:
        if sorted(source.namelist()) != sorted(PAGES):
            raise ValueError("설치 없는 체험본의 구성이 다릅니다.")
        for page in PAGES:
            files["workshop/" + page] = source.read(page)
    return {"START.html": home(files), **files}


def build(instructor, workshop, output):
    output = output.absolute()
    if (output.name != ARCHIVE or os.path.lexists(output)
            or output.parent.resolve(strict=True) != output.parent):
        raise ValueError(f"새 교수자 전용 파일을 지정하세요. {ARCHIVE}")
    files = collect(instructor, workshop)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / ARCHIVE
        with ZipFile(staged, "x") as archive:
            for name, data in files.items():
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                archive.writestr(info, data, compress_type=ZIP_STORED if name.endswith(".zip") else ZIP_DEFLATED)
        staged.chmod(0o600)
        with ZipFile(staged) as check:
            if check.namelist() != list(files) or any(check.read(k) != v for k, v in files.items()):
                raise ValueError("저장한 교수자 자료가 원본과 다릅니다.")
        pin = sha256(staged.read_bytes()).hexdigest()
        os.link(staged, output)
    return pin


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("instructor", "workshop", "output"):
        cli.add_argument("--" + key, required=True, type=Path)
    args = cli.parse_args()
    try:
        print(build(**vars(args)), args.output.name)
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
