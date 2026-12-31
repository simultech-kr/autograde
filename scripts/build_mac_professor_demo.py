"""Package the verified Mac installer and public workshop. Never walk an instructor's directory."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo


INTRO = Path(__file__).with_name("faculty_tryout") / "mac-start.html"
SETUP = "Autograde-Python-Classroom-Setup-10.49.2-arm64.zip"
WORKSHOP = "Autograde-Python-Workshop-10.49.2.zip"
PAGES = ("START.html", "lesson.html", "classroom-20.html")
PINS = {
    "START.html": "9a9f6ea112e73897d1838f2c15542eb698b7431da2de3a4c3ebb1fe4de22013f",
    SETUP: "dc4af797609e215212506bd5cde57762015ab9ebbc460322c2c45a6da7eb4452",
    WORKSHOP: "406efaa76cbc4d94a8366b6ef757ffe4a41147d40b7bceafac4897c1a1c9d5d6",
    "evidence/results.png": "3f29e3b129e7a16d3e2bfab11f261c7e6c3573bedd178608965150b9c6a196ab",
}
STATIC_SETUP = "Autograde-Python-Classroom-Setup-10.49.4-arm64.zip"
NEW_WORKSHOP = "Autograde-Python-Workshop-R10.49.3-n1.zip"
STATIC_PINS = {
    STATIC_SETUP: "2344749d6a11f381a5cb7720a8c0ca610989b3740dd49683143a4bcb82258202",
    NEW_WORKSHOP: "fd67f7d5942af38939e0264c3a9cccd87c1f802a054a7dd92927318b3c3cd241",
    "evidence/results.png": "279ce7ad51ce55a40e1bc15dcf117127ae802003873d3bc462575660820836a1",
}


def _verified(path, name, *, static=False):
    info = path.lstat()
    limit = (192 if name in (SETUP, STATIC_SETUP) else 10) << 20
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError(f"원본 파일 형식을 확인하세요. {name}")
    with path.open("rb") as stream:
        data = stream.read(info.st_size + 1)
    if len(data) != info.st_size or sha256(data).hexdigest() != (STATIC_PINS if static else PINS)[name]:
        raise ValueError(f"시험한 버전과 다른 파일입니다. {name}")
    return data


def _static_intro(template):
    # The archived landing page is pinned before use. Keep its hashed CSS
    # and describe which measurements belong to the institutional server.
    intro = template.decode()
    for old, new in (
        (SETUP, STATIC_SETUP), (WORKSHOP, NEW_WORKSHOP),
        ("내부 평가판 10.49.2", "Mac 내부 평가판 10.49.4"),
        ("AutogradeTrial-1049-2", "AutogradeTrial-1049-4"),
        ("경량 설치 ZIP 저장 · 175 MB", "Mac 설치 ZIP 저장 · 128 MB"),
        ("체험 ZIP 저장 · 7.6 MB", "체험 ZIP 저장 · 7.7 MB"),
        ("Python과 Node.js는 앱에 들어 있습니다.", "설치할 때 2 GiB 이상을 비워 두세요. Python과 브라우저 실행 도구가 들어 있습니다."),
        ('<h2 id="live">', """<div class="actions">
<a href="workshop/case-review.html">출제한 문제의 오류 찾기</a>
<a href="workshop/START.html#runtime-notices">Python 실행 환경과 고지 보기</a>
</div><br><h2 id="live">"""),
        ("20명 동시 제출 시험 결과 보기", "기관 서버 20명 모의 수업 기록 · R10.49.3"),
        ("교수자 전용 자료입니다.", "교수자 전용 자료입니다. 설치 없는 체험은 Mac 10.49.2와 기관 서버 R10.49.3에서 기록했습니다."),
    ):
        if intro.count(old) != 1:
            raise ValueError("Mac 체험 안내의 파일명과 버전을 확인하세요.")
        intro = intro.replace(old, new)
    return intro.encode()


def build(setup, workshop, results, output, *, static_portal=False):
    if output.suffix != ".zip" or os.path.lexists(output) or not output.parent.is_dir():
        raise ValueError("기존 폴더 안에 새 ZIP 파일명을 지정하세요.")
    installer, exercise = (STATIC_SETUP, NEW_WORKSHOP) if static_portal else (SETUP, WORKSHOP)
    pages = (*PAGES, "case-review.html") if static_portal else PAGES
    intro = _verified(INTRO, "START.html")
    items = {"START.html": _static_intro(intro) if static_portal else intro}
    for name, path in ((installer, setup), (exercise, workshop), ("evidence/results.png", results)):
        items[name] = _verified(path, name, static=static_portal)
    with ZipFile(BytesIO(items[exercise])) as source:
        if sorted(source.namelist()) != sorted(pages):
            raise ValueError("실습 ZIP의 파일 구성이 다릅니다.")
        for page in pages:
            data = source.read(page)
            if page == "START.html" and static_portal:
                data = data.replace(b"<header>", '<header><a href="../START.html">← Mac 시연 안내</a>'.encode(), 1)
            items["workshop/" + page] = data
    with TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / "trial.zip"
        with ZipFile(archive, "x") as out:
            for name, data in items.items():
                info = ZipInfo(name)
                info.external_attr = 0o100600 << 16
                out.writestr(info, data, compress_type=ZIP_STORED if name.endswith(".zip") else ZIP_DEFLATED)
        archive.chmod(0o600)
        with ZipFile(archive) as check:
            if check.namelist() != list(items) or any(check.read(k) != v for k, v in items.items()):
                raise ValueError("시연 자료를 대조하지 못했습니다.")
        os.link(archive, output)
    return sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("setup", "workshop", "results", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--static-portal", action="store_true", help="Mac 10.49.4와 고지 14건을 포함한 체험본 묶기")
    print(build(**vars(parser.parse_args())))
