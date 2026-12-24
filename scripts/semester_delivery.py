"""Prepare or recheck one offline semester release. Never sign or copy delivery files."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import instructor_release_handoff as handoff


RELEASE = "R10.18"
NEXT = "R10.19"
LOCAL = "R10.20"
RELEASES = (RELEASE, NEXT, LOCAL)
APP = "Autograde-Class-Mac-arm64.zip"
PACK = "Autograde-Python-Semester-Teacher.zip"
PREVIEW = "Autograde-Python-Faculty.html"
PINS = {
    PREVIEW: "3a5f4ac5a771896ec6cc5de523c21eb0db02a7afed8fc3cfc1c139cfebc4a96d",
    APP: "6e4838fe6d4fe3f1fd127fe5ce88712aaf46cb3acc77002d8529f2df6ba7d4c2",
    "START.html": "8d52f1abc3de86999b0b4b72b6655f0aa35b47742f8dce3d277d1a5e019ecbaa",
    PACK: "81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6",
}
STUDENTS = tuple(f"Autograde-Python-{slug}.zip" for slug in (
    "01-studio", "02-signal", "03-route", "04-votes", "05-labels",
    "06-attendance", "07-ranking", "08-grid", "09-undo", "10-summary"))
regular = handoff.delivery.CLI["_regular"]


def instructor_pins(release):
    if release == RELEASE:
        return PINS
    if release == NEXT:
        # Independent of the supplied archive and any manifest stored next to it.
        return {**PINS,
                APP: "2743e8abad0026ef9fb32e13e1e5b89514ee085c9e072534f424d95ac8f36c3c",
                "START.html": "f050e300f6f87952c47d47ebb0af0ea4a6ac4050106ad1b62bf3953c5d7cbfe9"}
    if release == LOCAL:
        return {**PINS,
                PREVIEW: "c5d00b1f00c54f112f2ef037ffe7eaf64229ca60c96f39f28395f28529a329e4",
                APP: "7a202f87bdfa40a7846aabcb54bcc5c4f42afa8f543c6c992b42735405934f7a",
                "START.html": "0a972f7f6c7f1ec4f332ea977c2f9efd61ee2cf7121775081df2b770559488ab"}
    raise ValueError("검토 대상에 없는 배포 버전입니다.")


def _students(pack: Path):
    # Authenticate the exact file handle before parsing. No source archive is extracted.
    with regular(pack) as (stream, size):
        digest = sha256()
        if not 0 < size <= 80 << 20:
            raise ValueError("교수자용 실습 묶음의 크기를 확인하세요.")
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
        if digest.hexdigest() != PINS[PACK]:
            raise ValueError("교수자용 실습 묶음이 검토본과 다릅니다.")
        with ZipFile(stream) as zip_file:
            names = sorted(n for n in zip_file.namelist() if n.startswith("student/"))
            if names != ["student/" + name for name in STUDENTS]:
                raise ValueError("학생용 파일 구성을 확인하세요.")
            return {name: sha256(zip_file.read("student/" + name)).hexdigest() for name in STUDENTS}


def verifier_files(mac: Path, semester: Path, *, release=RELEASE):
    teacher = instructor_pins(release)
    pins = _students(semester / PACK)
    if {p.name for p in (semester / "student").iterdir()} != set(STUDENTS):
        raise ValueError("학생 폴더에는 검토한 연습 ZIP 10개만 두세요.")
    rows = []
    for name, pin in {**teacher, **pins}.items():
        if name in pins:
            folder, role = semester / "student", "student"
        elif name == PREVIEW:
            folder, role = semester.parent, "instructor"
        else:
            folder, role = semester if name == PACK else mac, "instructor"
        row = handoff._entry(name, role, folder / name, release=release)
        if row["sha256"] != pin:
            raise ValueError(f"검토한 {release} 파일과 다릅니다. {name}")
        rows.append(row)
    raw = handoff._encode_manifest(rows)
    page = handoff._page(raw, release=release, institution=None,
                         student="01~10 중 교수자가 보낸 학생용 연습 ZIP 한 개를 선택하세요.",
                         instructor="교수자용 수업 미리보기 HTML, Mac 앱 ZIP, mac/START.html 또는 학기 ZIP을 선택하세요. "
                                    "교수자용 자료에는 정답이 있어 학생과 공유하면 안 됩니다.")
    return {"delivery.json": raw, "VERIFY.html": page, "Autograde-Verify.pyz": handoff.delivery._terminal(raw, False)}


def stage(source: Path, output: Path, *, check=False, release=RELEASE):
    source = source.absolute()
    output = output.absolute()
    if output.parent.resolve(strict=True) != output.parent:
        raise ValueError("링크를 제외한 출력 경로를 지정하세요.")
    if not check and os.path.lexists(output):
        raise ValueError("기존 파일을 보존했습니다. 새 출력 경로를 지정하세요.")
    files = verifier_files(source / "mac", source / "semester", release=release)
    if check:
        for name, data in files.items():
            with regular(output / name) as (stream, size):
                if size != len(data) or stream.read(size) != data:
                    raise ValueError(f"검증 도구가 달라졌습니다. {name}")
    else:
        output.mkdir(mode=0o700)
        for name, data in files.items():
            with os.fdopen(os.open(output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(data)
    return {name: sha256(data).hexdigest() for name, data in files.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=RELEASES, default=RELEASE)
    parser.add_argument("--source", type=Path, required=True, help="mac과 semester가 있는 배포 폴더")
    parser.add_argument("--output", type=Path, required=True, help="검증 파일을 놓을 새 폴더")
    parser.add_argument("--check", action="store_true", help="기존 검증 도구와 원본을 다시 대조")
    args = parser.parse_args()
    try:
        result = stage(args.source, args.output, check=args.check, release=args.release)
    except (OSError, ValueError, BadZipFile) as exc:
        parser.exit(1, f"검증 준비 실패 · {exc}\n")
    print(f"{args.release} · 교수자용 4개와 학생용 10개 대조 완료 · 평가용")
    print("서명 검증에는 배포자가 별도로 제공한 delivery.json.sig와 별도 경로로 확인한 지문이 필요합니다.")
    for name, digest in result.items():
        print(digest, name)


if __name__ == "__main__":
    main()
