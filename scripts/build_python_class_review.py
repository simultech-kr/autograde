"""Verify the reviewed Python classroom inputs, then separate the offline evaluation by recipient."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from delivery_wheels import MIB, _members, _read
from python_class_browser_review import verify_lesson
from python_class_cdx import cyclonedx
from python_class_handoff import RELEASE, RELEASES, audiences, verifier_files
from python_class_review import check_teacher, PAGE, review, TOPICS
from python_class_review_ui import render

TEACHER = "Autograde-Python-Class.zip"
LAB = "Autograde-Python-Lab.zip"
TITLE = "Autograde-Python-Class-Review-"
# Recorded after the real Mac launch, download and grading exercises. A local
# checksum text file beside the ZIPs is not an independent source of trust.
R107_PINS = {
    TEACHER: "300f82294630ae692958e89935fc1627abefc02516a7e296d145feaf66428cd1",
    LAB: "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6",
    "01-studio": "437b02ab212d197f202e51aae428bab14061e0fd4ab35be83095339437cea9c0",
    "02-signal": "ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e",
    "03-route": "80976cef81749936ca6a33de1ebd07a80fba4a49b5ff8c79f693823ca5512446",
    "04-votes": "b649ae14424d6c99c582e550503dd381f44afc879b3dbc77e1c7e244f3f52b65",
}
# Only the teacher ZIP changed. The offline lab and four practice ZIPs are identical.
R109_PINS = {
    **R107_PINS,
    TEACHER: "d717f9775dc08106ee97f0b98679d145422751f1db3256f45557b639e90644d7",
}
PINS = {
    **R109_PINS,
    TEACHER: "0327931ecc0fc81c2e00888dbfcb5c139667905496a0bbdc505df4c71b809990",
}
REVIEWED_INPUTS = {"R10.7": R107_PINS, "R10.9": R109_PINS, RELEASE: PINS}


def _pinned(path: Path, key: str, *, release=RELEASE) -> bytes:
    if release not in REVIEWED_INPUTS or key not in REVIEWED_INPUTS[release]:
        raise ValueError("검토된 수업 버전과 배포 파일을 확인하세요.")
    maximum = (80 if key == TEACHER else 10) * MIB
    if not path.is_file() or path.absolute() != path.resolve() or path.stat().st_size > maximum:
        raise ValueError("검토한 일반 파일이 필요합니다. " + key)
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum or sha256(data).hexdigest() != REVIEWED_INPUTS[release][key]:
        raise ValueError("검토한 시연 파일과 해시가 다릅니다. " + key)
    return data


def _student(data, original, topic=None):
    with ZipFile(io.BytesIO(data)) as archive:
        members = _members(archive)
        if (list(members) != [PAGE] or len(archive.infolist()) != 1 or archive.comment
                or members[PAGE].comment or members[PAGE].extra):
            raise ValueError("학생용 ZIP에는 실습 HTML 한 개만 허용합니다.")
        page = _read(archive, members[PAGE], 24 * MIB)
    if topic:
        verify_lesson(page, original, topic)
    elif original != page:
        raise ValueError("교수자와 학생의 실습실 버전이 다릅니다.")


def _encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def _review_archive(report, evidence):
    if (not evidence or len(evidence) > 1024 or sum(map(len, evidence.values())) > 32 * MIB
            or len(set(k.lower() for k in evidence)) != len(evidence)):
        raise ValueError("검토 원문의 개수와 크기를 확인하세요.")
    for path in evidence:
        if (not re.fullmatch(r"notices/[a-zA-Z0-9_./+-]+\.(txt|json)", path)
                or any(p in ("", ".", "..") for p in path.split("/"))):
            raise ValueError("검토 ZIP에 포함할 수 없는 경로입니다.")
    if report.get("release") not in RELEASES:
        raise ValueError("검토 ZIP의 수업 버전을 확인하세요.")
    materials = dict(evidence)
    materials["report.json"] = _encode(report)
    materials["SBOM.cdx.json"] = _encode(cyclonedx(report, evidence))
    materials["REVIEW.html"] = render(report, evidence)
    materials["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(materials.items())
    ).encode("ascii")
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in sorted(materials.items()):
            item = ZipInfo(TITLE + report["release"] + "/" + name, date_time=(2000, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


def _publish(out: Path, artifacts, tools, *, release=RELEASE):
    # Build outside all student folders and never merge into an old release.
    if os.path.lexists(out) or out.parent.resolve(strict=True) != out.parent.absolute():
        raise ValueError("기존 디렉터리 아래에 새로운 출력 폴더 이름을 지정하세요.")
    expected = audiences(release)
    with tempfile.TemporaryDirectory(dir=out.parent) as staging:
        root = Path(staging) / "release"
        root.mkdir(mode=0o700)
        files = {f"{recipient}/{name}": raw for name, (recipient, raw) in artifacts.items()}
        files.update({"verification/" + name: raw for name, raw in tools.items()})
        for name, data in files.items():
            if (not re.fullmatch(r"(?:student|instructor|institution|verification)/[a-zA-Z0-9][a-zA-Z0-9_.+-]*", name)
                    or (not name.startswith("verification/") and expected.get(name.split("/")[1]) != name.split("/")[0])):
                raise ValueError("수령 대상과 배포 파일이 일치하지 않습니다.")
            target = root / name
            target.parent.mkdir(mode=0o700, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
            target.chmod(0o600)
        if os.path.lexists(out):
            raise FileExistsError("출력 폴더가 이미 있습니다.")
        root.rename(out)


def assemble(classroom: Path, runtime: Path, pip_source: Path, sources: Path, out: Path, *,
             release=RELEASE, fetch=False):
    if os.path.lexists(out):
        raise FileExistsError("기존 결과를 보존했습니다. 새 출력 경로를 지정하세요.")
    teacher = _pinned(classroom / TEACHER, TEACHER, release=release)
    with ZipFile(io.BytesIO(teacher)) as archive:
        inventory, evidence, stock = check_teacher(archive, runtime, pip_source=pip_source,
                                                   source_cache=sources, fetch=fetch, release=release)
    artifacts = {TEACHER: ("instructor", teacher)}
    for key in (LAB, *sorted(TOPICS)):
        directory = classroom / "public" if key == LAB else classroom / "lessons" / key
        raw = _pinned(directory / LAB, key, release=release)
        _student(raw, stock, None if key == LAB else key)
        name = LAB if key == LAB else "Autograde-Python-" + key + ".zip"
        artifacts[name] = ("student", raw)
    checked = [dict(name=name, scope="교수자 전용" if role == "instructor" else "학생 실습",
                    bytes=len(data), sha256=sha256(data).hexdigest()) for name, (role, data) in artifacts.items()]
    report = review(inventory, evidence, checked, release=release)
    review_name = TITLE + release + ".zip"
    artifacts[review_name] = ("institution", _review_archive(report, evidence))
    tools = verifier_files(artifacts, release=release)
    _publish(out, artifacts, tools, release=release)
    return dict(release=release, production_approved=False, license_review_complete=False, signed=False,
                files=len(artifacts), rows=len(report["rows"]), notices=sum(n.endswith(".txt") for n in evidence),
                missing=sum(row["status"] == "원문 확인" for row in report["rows"]),
                review_sha256=sha256(artifacts[review_name][1]).hexdigest(),
                manifest_sha256=sha256(tools["delivery.json"]).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=RELEASES, default=RELEASE, help="검토된 교수자 시연판 버전")
    parser.add_argument("--classroom", type=Path, required=True, help="검증한 교수자·학생 ZIP과 과제별 ZIP을 모은 폴더")
    parser.add_argument("--runtime", type=Path, required=True, help="학생 실습실 빌드 캐시")
    parser.add_argument("--pip-source", type=Path, required=True, help="기존 pip 원문 대조 ZIP")
    parser.add_argument("--sources", type=Path, required=True, help="암호화 패키지와 내장 구성요소의 소스 캐시")
    parser.add_argument("--fetch", action="store_true", help="없는 소스 배포본만 해시를 대조하여 저장")
    parser.add_argument("--out", type=Path, required=True, help="새 배포 폴더")
    args = parser.parse_args()
    try:
        result = assemble(args.classroom, args.runtime, args.pip_source, args.sources, args.out,
                          release=args.release, fetch=args.fetch)
    except (ValueError, OSError, BadZipFile, tarfile.TarError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
