"""Assemble or recheck the offline Python course room. No profiles, signing keys or live data."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_python_term_delivery as term_kit
from export_semester_materials import _publish
import package_python_classroom as portable

RELEASE = "R10.26"
HOME = "START-HERE.html"
TEMPLATE = HERE / "python_course_room.html"
ROLES = ("instructor", "student", "institution")
SAMPLES = {
    "instructor": {
        "Autograde-Instructor-Bus.zip": "67593447a06b9259af08a382251a1b00e81b0f0a287a8acadb3877d193a27a29",
        "Autograde-Instructor-Loop.zip": "11a216f8b4ccac36774ed85fe50b18796f231927135a7889bf6e73fe6c73c8ff",
    },
    "student": {
        "Autograde-Student-Bus.zip": "db500d44bc7459ab3160a2198d41ddc41adc4332b6d7468d1d33621e4771cc2f",
        "Autograde-Student-Loop.zip": "77472333010d0ca7f522dbd31ff817d3dde8a366a85d4203b865bbee91635404",
    },
}


def _catalog(classroom: Path):
    """Derive the allowlist from the pinned classroom HTML and reviewed constants only."""
    if portable.RELEASE != RELEASE or term_kit.RELEASE != "R10.23":
        raise ValueError("강의실과 기관 자료의 검토 버전을 확인하세요.")
    page = portable._trusted(classroom / "instructor" / portable.START, portable.PAGE_PIN, 32 << 20)
    handouts = {name: sha256(body).hexdigest() for name, body in portable._students(page)}
    return {
        "classroom": {
            "instructor": {portable.START: portable.PAGE_PIN, portable.ARCHIVE: portable.ZIP_PIN},
            "student": handouts,
            "institution": {portable.REPORT: portable.mac.DELIVERY_PIN},
        },
        "samples": SAMPLES,
        "term": {
            "instructor": {name: term_kit.PINS["instructor"][name]
                           for name in (term_kit.semester.APP, "START.html")},
            "institution": {name: term_kit.PINS["institution"][name]
                            for name in (term_kit.INSTALL, term_kit.NOTICES)},
        },
    }


def _tools(root: Path):
    catalog = _catalog(root)
    artifacts = []
    for role in ROLES:
        names = [name for group in catalog.values() for name in group.get(role, {})]
        term_kit._exact(root / role, names)
        for source, group in catalog.items():
            for name, pin in group.get(role, {}).items():
                version = term_kit.RELEASE if source == "term" or name == portable.REPORT else RELEASE
                row = term_kit.handoff._entry(name, role, root / role / name, release=version)
                if row["sha256"] != pin:
                    raise ValueError("검토한 파일과 다릅니다. " + name)
                artifacts.append(row)
    manifest = term_kit.handoff._encode_manifest(artifacts)
    page = term_kit.handoff._page(
        manifest, release=RELEASE,
        student="학생용 ZIP 한 개를 선택하세요. 실습 번호 또는 Bus·Loop 이름을 확인하세요.",
        instructor="교수자용 강의실, 등록 ZIP, Mac 앱 또는 실행 안내를 선택하세요. 학생과 공유하지 마세요.",
        institution="기관 설치 점검 ZIP, Mac 구성요소 고지 또는 검토 기록 ZIP을 선택하세요.",
    )
    page = page.replace(f"Mac 교수자 앱 {RELEASE}".encode(), f"Python 수업 {RELEASE}".encode())
    return {"delivery.json": manifest, "VERIFY.html": page,
            "Autograde-Verify.pyz": term_kit.handoff.delivery._terminal(manifest, False)}


def _home(tools):
    with term_kit.semester.regular(TEMPLATE) as (stream, size):
        if not 0 < size <= 1 << 20:
            raise ValueError("수업 시작 안내 파일을 확인하세요.")
        page = stream.read(size).decode("utf-8")
    digest = sha256(tools["delivery.json"]).hexdigest()
    if "@MANIFEST@" not in page or "@RELEASE@" not in page:
        raise ValueError("시작 안내에 버전과 배포 목록 검증값이 필요합니다.")
    return page.replace("@RELEASE@", RELEASE).replace("@MANIFEST@", digest).encode("utf-8")


def check(folder: Path):
    root = folder.absolute()
    term_kit._exact(root, (*ROLES, "verification", HOME))
    tools = _tools(root)
    term_kit._exact(root / "verification", tools)
    for name, expected in tools.items():
        term_kit._compare(root / "verification" / name, expected)
    term_kit._compare(root / HOME, _home(tools))
    manifest = tools["delivery.json"]
    return dict(release=RELEASE, artifacts=len(json.loads(manifest)["artifacts"]),
                manifest_sha256=sha256(manifest).hexdigest(), production_approved=False)


def build(output: Path, *, classroom: Path, term: Path, samples: Path):
    output = output.absolute()
    inputs = dict(classroom=classroom.absolute(), term=term.absolute(), samples=samples.absolute())
    if (os.path.lexists(output) or output.parent.resolve(strict=True) != output.parent
            or any(output.is_relative_to(source) for source in inputs.values())):
        raise ValueError("원본과 분리된 위치에 링크를 거치지 않는 새 폴더를 지정하세요.")
    # Check each input release before selecting files. The sample SHA256SUMS and
    # any other user files beside the four reviewed examples are never trusted or copied.
    portable.check(inputs["classroom"])
    term_kit.check(inputs["term"])
    catalog = _catalog(inputs["classroom"])
    with TemporaryDirectory(dir=output.parent, prefix=".course-room-") as tmp:
        stage = Path(tmp) / "room"
        stage.mkdir(mode=0o700)
        for directory in (*ROLES, "verification"):
            (stage / directory).mkdir(mode=0o700)
        for group, roles in catalog.items():
            for role, entries in roles.items():
                for name, pin in entries.items():
                    # Read the original through a no-follow handle, then check the copied bytes.
                    term_kit._copy(inputs[group] / role / name, stage / role / name, pin)
        tools = _tools(stage)
        for name, data in tools.items():
            term_kit._write(stage / "verification" / name, data)
        term_kit._write(stage / HOME, _home(tools))
        result = check(stage)
        _publish(stage, output)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", type=Path)
    fields = ("output", "classroom", "term", "samples")
    for field in fields:
        parser.add_argument("--" + field, type=Path)
    args = parser.parse_args()
    kwargs = {name: getattr(args, name) for name in fields}
    if (args.check and any(kwargs.values())) or (not args.check and not all(kwargs.values())):
        parser.error("Provide --check alone, or --classroom --term --samples --output together")
    os.umask(0o077)
    try:
        print(json.dumps(check(args.check) if args.check else build(**kwargs), sort_keys=True))
    except (ValueError, OSError, BadZipFile, KeyError) as err:
        parser.exit(1, f"수업 전달 자료 확인 실패 · {err}\n")
