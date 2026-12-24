"""Create a role-separated internal Python trial using only authenticated inputs.

Never include user profiles, school data, launch caches, or signing keys. Keep
the signing handoff separate. The institutional review ZIP contains the kit.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import instructor_release_handoff as handoff
import semester_delivery as semester


RELEASE = "R10.23"
INTRO = "Autograde-Python-Professor-R10.22.zip"
NOTICES = "Autograde-Class-Notices-R10.23.zip"
INSTALL = "Autograde-Installation-Review-R10.23.zip"
PINS = {
    "instructor": {
        INTRO: "434bcfe444db45e3343a0875dd2cda830bc69181598a4329498632ea06d55f57",
        semester.PREVIEW: "c5d00b1f00c54f112f2ef037ffe7eaf64229ca60c96f39f28395f28529a329e4",
        semester.APP: "0fb08d978218e0131dad85e1980b340b5fcfe02b069374d506f902d15ec86cef",
        "START.html": "a9f7a60caa4e891edeaa8854ff0d80f7475f12cbab502b33b0f3e362a1e49f62",
        semester.PACK: semester.PINS[semester.PACK],
    },
    "institution": {
        INSTALL: "f87a4eb084b0bd2ba2e9fc9496299b240ec0678311d3227c8d1dbd38d01d1c7e",
        NOTICES: "43ace579e92c88b5eb60e3927c1243d8705ab6c23fbbee29d4d489ac3296f73b",
    },
}
TOPICS = ("조건문", "반복문", "리스트", "딕셔너리", "문자열", "집합", "정렬", "이차원 리스트", "스택", "종합 실습")
HOME = "START-HERE.html"


def _write(target, raw):
    with target.open("xb") as handle:
        handle.write(raw)
    target.chmod(0o600)


def _exact(folder, names):
    if folder.resolve(strict=True) != folder or not folder.is_dir() or set(names) != {p.name for p in folder.iterdir()}:
        raise ValueError(f"추가 파일, 누락 또는 링크를 확인하세요. {folder.name}")


def _copy(path, dest, pin):
    with semester.regular(path) as (stream, size):
        if not 0 < size <= 1 << 30:
            raise ValueError("배포 파일 크기를 확인하세요.")
        with dest.open("xb") as output:
            dest.chmod(0o600)
            shutil.copyfileobj(stream, output, 1 << 20)
    if handoff._entry(dest.name, dest.parent.name, dest, release=RELEASE)["sha256"] != pin:
        raise ValueError(f"배포 원본과 다릅니다. {path.name}")


def _read_member(package, name, pin):
    data = package.read(name)
    if sha256(data).hexdigest() != pin:
        raise ValueError("검토한 내부 파일과 다릅니다. " + name)
    return data


def _prepare(root, sources):
    for role in (*PINS, "student", "verification"):
        (root / role).mkdir(mode=0o700)
    for role, items in PINS.items():
        for name, pin in items.items():
            if name != semester.PREVIEW:
                _copy(sources[name], root / role / name, pin)
    # Open only authenticated files already in our private staging directory.
    teacher = root / "instructor"
    with ZipFile(teacher / INTRO) as intro:
        _write(teacher / semester.PREVIEW,
               _read_member(intro, semester.PREVIEW, PINS["instructor"][semester.PREVIEW]))
    students = semester._students(teacher / semester.PACK)
    with ZipFile(teacher / semester.PACK) as catalog:
        for name, pin in students.items():
            _write(root / "student" / name, _read_member(catalog, "student/" + name, pin))


def _tools(root):
    roles = {**PINS, "student": semester._students(root / "instructor" / semester.PACK)}
    rows = []
    for role, items in roles.items():
        _exact(root / role, items)
        for name, pin in items.items():
            version = "R10.22" if name in (INTRO, semester.PREVIEW) else RELEASE
            row = handoff._entry(name, role, root / role / name, release=version)
            if row["sha256"] != pin:
                raise ValueError("배포 파일의 검증값을 확인하세요. " + name)
            rows.append(row)
    manifest = handoff._encode_manifest(rows)
    page = handoff._page(manifest, release=RELEASE,
                         student="학생용 실습 ZIP 한 개를 선택하세요. 파일 이름의 회차를 확인하세요.",
                         instructor="교수자용 시연 ZIP, 실습 HTML, Mac 앱과 안내 또는 학기 ZIP을 선택하세요. 학생과 공유하지 마세요.",
                         institution="전산 담당자용 설치 점검 ZIP 또는 Mac 구성요소 고지 ZIP을 선택하세요.")
    return {"delivery.json": manifest, "VERIFY.html": page,
            "Autograde-Verify.pyz": handoff.delivery._terminal(manifest, False)}


def _home(tools):
    links = "".join(f'<li><a download href="student/{name}"><b>{i:02}</b>{escape(topic)}<span>ZIP ↓</span></a></li>'
                    for i, (name, topic) in enumerate(zip(semester.STUDENTS, TOPICS, strict=True), 1))
    page = (HERE / "python_term_delivery.html").read_text(encoding="utf-8")
    for field, value in dict(LESSONS=links, INTRO=INTRO, NOTICES=NOTICES, INSTALL=INSTALL,
                             MANIFEST=sha256(tools["delivery.json"]).hexdigest(), RELEASE=RELEASE).items():
        marker = "@" + field + "@"
        if marker not in page:
            raise ValueError("안내 화면 항목이 없습니다. " + field)
        page = page.replace(marker, value)
    return page.encode()


def _compare(path, expected):
    with semester.regular(path) as (stream, size):
        if size != len(expected) or stream.read(size) != expected:
            raise ValueError("배포 목록 또는 확인 도구가 변경됐습니다. " + path.name)


def check(folder):
    root = folder.absolute()
    _exact(root, [HOME, "instructor", "student", "institution", "verification"])
    tools = _tools(root)
    _exact(root / "verification", tools)
    for name, content in tools.items():
        _compare(root / "verification" / name, content)
    _compare(root / HOME, _home(tools))
    return dict(release=RELEASE, artifacts=len(json.loads(tools["delivery.json"])["artifacts"]),
                manifest_sha256=sha256(tools["delivery.json"]).hexdigest(), production_approved=False)


def build(output, *, intro, mac, catalog, install, notices):
    output = output.absolute()
    if os.path.lexists(output) or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("링크를 사용하지 않고 기존 폴더 아래에 새 폴더를 지정하세요.")
    sources = {INTRO: intro, semester.APP: mac / semester.APP, "START.html": mac / "START.html",
               semester.PACK: catalog, INSTALL: install, NOTICES: notices}
    for name, path in sources.items():
        if path.name != name:
            raise ValueError("원래 파일명으로 준비하세요. " + name)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        stage = Path(work) / "trial"
        stage.mkdir(mode=0o700)
        _prepare(stage, sources)
        tools = _tools(stage)
        for name, content in tools.items():
            _write(stage / "verification" / name, content)
        _write(stage / HOME, _home(tools))
        result = check(stage)
        if os.path.lexists(output):
            raise ValueError("대상 폴더가 이미 있습니다.")
        stage.rename(output)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", type=Path, help="Recheck one existing handoff without writing")
    fields = ("output", "intro", "mac", "catalog", "install", "notices")
    for option in fields:
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    inputs = {key: getattr(args, key) for key in fields}
    if (args.check and any(inputs.values())) or (not args.check and not all(inputs.values())):
        parser.error("Provide --check only, or --output --intro --mac --catalog --install --notices")
    try:
        print(json.dumps(check(args.check) if args.check else build(**inputs), sort_keys=True))
    except (OSError, ValueError, KeyError, BadZipFile) as error:
        parser.exit(1, f"전달 자료 확인 실패 · {error}\n")
