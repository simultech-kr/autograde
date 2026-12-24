"""Prepare the two Python workshop ZIPs for offline receipt, independently of the server installer."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import build_portal_delivery as portal
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_portal_delivery as portal
    finally:
        sys.path.pop(0)


# The classroom bundle supersedes the demo for the live session, not for
# installation. Never substitute either bundle in the other one's manifest.
RELEASE = "R10.39"
PINS = {
    "student": portal.RELEASES[RELEASE]["student"],
    "instructor": portal.CLASSROOM_TEACHER,
}
PAGE = "verification/VERIFY.html"


def _page(manifest):
    verifier = portal.verifier
    source = verifier.SOURCE
    style = "\n".join((source / path).read_text(encoding="utf-8").strip()
                      for path in ("verify.css", "classroom.css"))
    script = "\n".join((source / path).read_text(encoding="utf-8").strip()
                       for path in ("sshsig.js", "classroom.js"))
    script = script.replace("{{MANIFEST}}", verifier._base64(manifest)).replace(
        "{{NAMESPACE}}", verifier.EVALUATION)
    if "</script" in script.lower() or "</style" in style.lower():
        raise ValueError("검증 화면에 예상하지 않은 코드가 포함되어 있습니다.")
    page = (source / "classroom.html").read_text(encoding="utf-8")
    for token, value in (("STYLE", style), ("SCRIPT", script)):
        digest = verifier._base64(sha256(value.encode()).digest())
        page = page.replace("{{" + token + "_HASH}}", "sha256-" + digest).replace("{{" + token + "}}", value)
    page = page.replace("{{RELEASE}}", RELEASE)
    if "{{" in page:
        raise ValueError("검증 화면을 완성할 수 없습니다.")
    return page.encode()


def _files(instructor):
    name, size, _ = PINS["instructor"]
    if instructor.name != name:
        raise ValueError(f"교수자 통합 ZIP의 원래 이름을 확인하세요. {name}")
    # Match the complete reviewed archive before reading any member. Extract
    # only one fixed, independently pinned public student archive.
    teacher = portal._read(instructor.absolute(), size)
    private = portal._pinned_entry("instructor", teacher, RELEASE, PINS["instructor"])
    student_path = "student/" + PINS["student"][0]
    with ZipFile(BytesIO(teacher)) as archive:
        if archive.namelist().count(student_path) != 1 or archive.getinfo(student_path).file_size != PINS["student"][1]:
            raise ValueError("학생용 실습 ZIP의 구성 또는 크기를 확인하세요.")
        student = archive.read(student_path)
    public = portal._pinned_entry("student", student, RELEASE, PINS["student"])
    raw = portal.shared._encode_manifest([public, private])
    files = {
        student_path: student, "instructor/" + name: teacher,
        "verification/delivery.json": raw, PAGE: _page(raw),
        "verification/Autograde-Verify.pyz": portal.verifier._terminal(raw, False),
    }
    files["SHA256SUMS"] = "".join(
        f"{sha256(content).hexdigest()}  {path}\n" for path, content in sorted(files.items())).encode()
    return files


def build(instructor: Path, output: Path):
    files = _files(instructor)
    portal._publish_tree(output, files, entry=PAGE)
    return portal._summary(RELEASE, files, recipients=PINS)


def _verified_files(folder):
    # Rebuild both verification programs from trusted source. The supplied
    # manifest, checksums and verifiers are inputs to compare, never executed.
    files = _files(folder / "instructor" / PINS["instructor"][0])
    portal._check_tree(folder.absolute(), files)
    return files


def check(folder: Path):
    return portal._summary(RELEASE, _verified_files(folder), recipients=PINS)


def check_signed(folder: Path, signature: Path, public_key: Path, fingerprint: str):
    return portal._signed_summary(folder, RELEASE, _verified_files(folder), PINS,
                                  signature, public_key, fingerprint)


def main(argv=None):
    cli = argparse.ArgumentParser(description="Python 교수자 통합 ZIP과 학생용 실습 ZIP을 구분합니다.", allow_abbrev=False)
    sub = cli.add_subparsers(required=True)
    make = sub.add_parser("build", allow_abbrev=False)
    make.set_defaults(action=build)
    inspect = sub.add_parser("check", allow_abbrev=False)
    inspect.set_defaults(action=check)
    inspect.add_argument("folder", type=Path)
    signed = sub.add_parser("check-signed", allow_abbrev=False)
    signed.set_defaults(action=check_signed)
    signed.add_argument("folder", type=Path)
    for command, options in ((make, ("instructor", "output")), (signed, ("signature", "public-key", "fingerprint"))):
        for option in options:
            command.add_argument("--" + option, type=str if option == "fingerprint" else Path,
                                 required=True, action="append")
    args = vars(cli.parse_args(argv))
    run = args.pop("action")
    for field, value in args.items():
        if isinstance(value, list):
            if len(value) != 1:
                cli.error("각 옵션은 한 번씩만 입력하세요.")
            args[field] = value[0]
    try:
        print(json.dumps(run(**args)))
    except (ValueError, OSError, BadZipFile) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
