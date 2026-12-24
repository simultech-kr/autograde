"""Assemble the R10.16 evaluation handoff, without launching included programs or signing anything."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import instructor_release_payload as mac
from delivery_ides import inspect_instructor_mac
from instructor_release_handoff import AUDIENCES, RELEASE, verifier_files
from instructor_release_report import checked_tests, classroom, combine, encode, read_checked, require


ROOT = "Autograde-Class-Mac-Review-" + RELEASE
MIB = 1 << 20
INDEX = HERE / "instructor_release_review.html"


def render(report, *, index=INDEX, release=RELEASE, extra_keys=()):
    require(report["production_approved"] is False and report["license_review_complete"] is False
            and report["publisher_signed"] is False and report["notarized"] is False
            and report["release"] == release, "평가용 검토 자료만 생성할 수 있습니다.")
    # Text-only UI, no fetch, no executable data, no notices inserted as HTML.
    template = index.read_text("utf-8") if isinstance(index, Path) else index
    for tag in ("style", "script"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", template, re.S)
        template = template.replace("@" + tag.upper() + "@", b64encode(sha256(block.encode()).digest()).decode())
    view = {key: report[key] for key in (
        "groups", "priorities", "rows", "payload", "unassigned", "priority_count", "notice_count",
        "component_count", "scores", *extra_keys)}
    data = json.dumps(view, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    require(template.count("@DATA@") == 1, "화면 템플릿 형식이 변경되었습니다.")
    return template.replace("@DATA@", data).encode()


def write_review(output, report, bom, evidence, *, root=ROOT, renderer=render):
    require(re.fullmatch(r"Autograde-Class-Mac-Review-R[0-9]+\.[0-9]+", root)
            and root == "Autograde-Class-Mac-Review-" + report["release"], "검토본의 버전이 다릅니다.")
    require(len(evidence) <= 2000 and sum(map(len, evidence.values())) <= 64 * MIB
            and len(set(p.lower() for p in evidence)) == len(evidence), "검토 자료의 크기와 항목 수를 확인하세요.")
    for name, data in evidence.items():
        require(re.fullmatch(r"(notices|verification)/[a-zA-Z0-9_+./-]+\.(txt|json)", name)
                and not set(name.split("/")) & {"", ".", ".."} and data and b"\x00" not in data,
                "포함할 수 없는 검토 자료입니다.")
    files = {**evidence, "SBOM.cdx.json": encode(bom), "report.json": encode(report), "REVIEW.html": renderer(report)}
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode("ascii")
    with ZipFile(output, "x") as z:
        for name, data in sorted(files.items()):
            member = ZipInfo(root + "/" + name, date_time=(2000, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100600 << 16
            z.writestr(member, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(output) as z:
        require(len(z.namelist()) == len(files) and all(z.read(root + "/" + k) == data for k, data in files.items()),
                "저장된 검토 ZIP의 일부 내용이 다릅니다.")
    return sha256(output.read_bytes()).hexdigest()


def _copy(source, dest, size, digest):
    result = sha256()
    with dest.open("xb") as target:
        while size:
            part = source.read(min(MIB, size))
            require(part, "전달 파일이 잘렸습니다.")
            size -= len(part)
            result.update(part)
            target.write(part)
        require(not source.read(1) and result.hexdigest() == digest, "전달 파일 내용이 바뀌었습니다.")
    dest.chmod(0o600)


def _stage(trial, package, scratch):
    for role in (*sorted(set(AUDIENCES.values())), "verification"):
        (package / role).mkdir(mode=0o700)
    dest = package / "instructor" / mac.ARCHIVE
    source = trial / mac.ARCHIVE
    require(source.is_file() and source.resolve() == source.absolute() and source.stat().st_size == mac.SIZE,
            "검토할 Mac 앱 ZIP 파일을 확인하세요.")
    with source.open("rb") as stream:
        _copy(stream, dest, mac.SIZE, mac.SHA256)
    payload = mac.validate(dest)
    # Extract only independently pinned names to fixed paths. The inner Mac
    # app is read as an archive on the build machine, never handed to students.
    inputs = {name: package / role / name for name, role in AUDIENCES.items()
              if role == "student" or name == "START.html"}
    inputs["IDE.zip"] = scratch / "IDE.zip"
    with ZipFile(dest) as archive:
        for name, target in inputs.items():
            key = mac.RESOURCES + name
            info = payload["members"][key]
            with archive.open(key) as stream:
                _copy(stream, target, info["bytes"], info["sha256"])
    read_checked(trial / "START.html", mac.GUIDE, MIB)
    return payload


def build(trial: Path, previous: Path, catalog: Path, out: Path):
    require(out.is_absolute() and out.parent.resolve(strict=True) == out.parent
            and not os.path.lexists(out), "기존 폴더 아래에 새로운 출력 경로를 지정하세요.")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".review-") as folder:
        scratch = Path(folder)
        target = scratch / "handoff"
        target.mkdir(mode=0o700)
        scores, checks = checked_tests(trial / "verification")
        prior, cdx, evidence = classroom(previous)
        payload = _stage(trial, target, scratch)
        ide, notices = inspect_instructor_mac(scratch / "IDE.zip", catalog)
        require(not (evidence.keys() & notices.keys()) and not (checks.keys() & (evidence.keys() | notices.keys())),
                "검토 기록이 서로 겹칩니다.")
        files = {**evidence, **notices, **checks}
        report, combined = combine(payload, (prior, cdx), ide, files, scores)
        name = ROOT + ".zip"
        review_digest = write_review(target / "institution" / name, report, combined, files)
        artifacts = {file: (role, target / role / file) for file, role in AUDIENCES.items()}
        verification = verifier_files(artifacts)
        expected = {mac.ARCHIVE: mac.SHA256, "START.html": mac.GUIDE, name: review_digest,
                    **{f"Autograde-Python-{key}.zip": digest for key, digest in mac.STUDENT.items()}}
        entries = json.loads(verification["delivery.json"])["artifacts"]
        require(len(entries) == len(expected) and {r["name"]: r["sha256"] for r in entries} == expected,
                "검토한 파일과 수령 대상별 목록이 일치하지 않습니다.")
        for file, data in verification.items():
            document = target / "verification" / file
            with document.open("xb") as f:
                f.write(data)
            document.chmod(0o600)
        require(not os.path.lexists(out), "출력 위치에 기존 파일이 생겼습니다.")
        target.rename(out)
    return dict(release=RELEASE, rows=len(report["rows"]), priority=report["priority_count"],
                notices=report["notice_count"], components=report["component_count"],
                review_sha256=review_digest, manifest_sha256=sha256(verification["delivery.json"]).hexdigest(),
                production_approved=False, signed=False, license_review_complete=False)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    for name in ("trial", "class-review", "ide-catalog", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build(args.trial.absolute(), args.class_review.absolute(),
                       args.ide_catalog.absolute(), args.out.absolute())
    except (OSError, ValueError, BadZipFile, RuntimeError, KeyError, TypeError, IndexError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "배포 원본과 새 출력 경로를 확인하세요.")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
