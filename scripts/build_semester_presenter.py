"""Prepare a separate instructor launch page beside a checked R10.19 or R10.20 delivery."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import check_semester_handoff as handoff
from instructor_release_report import read_checked, require
from semester_delivery import LOCAL, NEXT, PREVIEW, PINS, STUDENTS, instructor_pins
from semester_release_checks import _data, FIRST, STEPS

PAGE = "시연-시작.html"
RELEASES = (NEXT, LOCAL)
REVIEW_PREFIX = "Autograde-Class-Mac-Review-"
PORTABLE_PREFIX = "Autograde-Python-Faculty-Only-"
REVIEW = REVIEW_PREFIX + NEXT
PORTABLE = PORTABLE_PREFIX + NEXT


def catalog(folder, *, release=NEXT):
    require(release in RELEASES, "시연 화면의 버전을 확인하세요.")
    handoff.check(folder, release=release)
    pins = handoff.pins_for(release)
    manifest = json.loads(read_checked(folder / "verification/delivery.json", pins["delivery.json"], 1 << 20))
    artifacts = {row["name"]: row for row in manifest["artifacts"]}
    name = REVIEW_PREFIX + release
    archive = read_checked(folder / "institution" / (name + ".zip"), artifacts[name + ".zip"]["sha256"], 8 << 20)
    with ZipFile(BytesIO(archive)) as review:
        report = json.loads(review.read(name + "/report.json"))
    require(report["release"] == release and report["production_approved"] is False, "평가용 검토 자료를 확인하세요.")
    preview_pin = PINS[PREVIEW] if release == NEXT else instructor_pins(release)[PREVIEW]
    teacher = _data(read_checked(folder / "instructor" / PREVIEW, preview_pin, 20 << 20))
    rows = []
    for key, name, score, trial, item in zip(STEPS, STUDENTS, FIRST, report["scores"], teacher["lessons"], strict=True):
        artifact = artifacts[name]
        require(artifact["audience"] == "student" and name == trial["filename"] and key == item["key"]
                and trial["title"] == item["title"] and trial["first"] == score and trial["revised"] == 100
                and 0 < artifact["size"] <= 8 << 20, "학생 실습과 모의 점수를 대조하세요.")
        # Deliberately project only these fields. Do not embed solutions, private cases or instructor paths.
        rows.append(dict(key=key, name=name, title=item["title"], topic=item["topic"], first=score,
                         size=artifact["size"], sha256=artifact["sha256"]))
    return rows


def render(rows, *, release=NEXT):
    require(release in RELEASES, "시연 화면의 버전을 확인하세요.")
    template = (HERE / "semester_presenter.html").read_text("utf-8")
    if release == LOCAL:
        # Keep the published R10.19 template and CSP hashes reproducible.
        instructions = """  byId("instruction").textContent = lesson.key === "02-signal"
    ? "아래 버튼으로 교수자 실습을 엽니다. 처음 열리는 반복문 실습으로 시작하세요."
    : "교수자 실습을 열고 상단 ‘실습 선택’에서 ‘" + lesson.title + "’을 선택하세요.";"""
        direct = """  byId("faculty").href = "delivery/instructor/Autograde-Python-Faculty.html#" + encodeURIComponent(lesson.key);
  byId("instruction").textContent = "‘교수자 실습 열기’를 누르면 새 탭에서 ‘" + lesson.title + "’ 실습을 바로 시작합니다.";"""
        for previous, replacement in (("교수자 전용 · " + NEXT, "교수자 전용 · " + LOCAL),
                                      (instructions, direct)):
            require(template.count(previous) == 1, "시연 시작 화면의 버전과 실습 안내를 확인하세요.")
            template = template.replace(previous, replacement)
    data = json.dumps(rows, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    template = template.replace("@LESSONS@", data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026"))
    for tag in ("script", "style"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", template, re.S)
        template = template.replace("@" + tag.upper() + "@", b64encode(sha256(block.encode()).digest()).decode())
    return template.encode()


def _portable(folder: Path, target: Path, rows, body, *, release=NEXT):
    """Pack only the offline demonstration. No app, signatures, private class archives or test logs."""
    pins = instructor_pins(release)
    files = {"instructor/" + name: pins[name] for name in (PREVIEW, "START.html")}
    files.update({"student/" + row["name"]: row["sha256"] for row in rows})
    require([row["name"] for row in rows] == list(STUDENTS), "학생용 실습 순서를 확인하세요.")

    def write(archive, name, data):
        info = ZipInfo(PORTABLE_PREFIX + release + "/" + name, date_time=(2000, 1, 1, 0, 0, 0))
        info.create_system = 3
        info.external_attr = 0o100600 << 16
        archive.writestr(info, data, compress_type=ZIP_DEFLATED if name.endswith(".html") else None)

    with TemporaryDirectory(dir=folder.parent, prefix=".presenter-") as work:
        packed = Path(work) / target.name
        with ZipFile(packed, "x") as archive:
            write(archive, PAGE, body)
            for name, digest in files.items():
                write(archive, "delivery/" + name, read_checked(folder / name, digest, 20 << 20))
        packed.chmod(0o600)
        digest = sha256()
        with packed.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
        os.link(packed, target)
        return digest.hexdigest()


def build(folder: Path, *, portable=False, release=NEXT):
    require(release in RELEASES, "시연 화면의 버전을 확인하세요.")
    folder = folder.absolute()
    require(folder.name == "delivery", "전달본의 delivery 폴더를 지정하세요.")
    target = folder.parent / (PORTABLE_PREFIX + release + ".zip" if portable else PAGE)
    if os.path.lexists(target):
        raise FileExistsError(target)
    rows = catalog(folder, release=release)
    body = render(rows, release=release)
    if portable:
        return target, _portable(folder, target, rows, body, release=release)
    with target.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(body)
    return target, sha256(body).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("--release", choices=RELEASES, default=NEXT)
    parser.add_argument("--portable", action="store_true", help="교수자 전용 시연 ZIP을 만듭니다. 정답 포함")
    args = parser.parse_args()
    try:
        path, digest = build(args.delivery, portable=args.portable, release=args.release)
    except FileExistsError:
        parser.exit(1, "같은 이름의 파일이 이미 있습니다. 기존 파일은 그대로 두었습니다.\n")
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        parser.exit(1, f"시연 화면 생성 보류 · {exc}\n")
    print(digest, path)
