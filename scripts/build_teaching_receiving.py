"""Build the independent offline verifier for the R10.49.25 teaching pair.

Teacher and student receive different ZIPs. The separately released Studio
and three server packages still use build_cohort_receiving.py --bulk.
"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_cohort_receiving as kit, build_faculty_start as hub
from scripts import faculty_pack_notices as pack, teaching_notice_review

RELEASE = pack.RELEASE
TOOL = f"Autograde-Teaching-Verify-{RELEASE}.zip"
STUDENT = Path(pack.STUDENT).name
PACKAGES = {
    hub.FACULTY: ("instructor", "", 24599154, hub.LESSON[hub.FACULTY]),
    STUDENT: ("student", str(Path(pack.STUDENT).parent), 6822657, hub.LESSON[pack.STUDENT]),
}


def manifest():
    return kit.delivery_manifest(RELEASE, PACKAGES)


def _cli(archive):
    """Change only the frozen receipt program's catalog, labels and allowed roles."""
    source = archive["cohort_receipt.py"].decode()
    start = source.index("ROLES = {")
    end = source.index("NAMESPACE =", start)
    roles = {name: spec[0] for name, spec in PACKAGES.items()}
    source = source[:start] + "ROLES = " + repr(roles) + "\n" + source[end:]
    allowed = ('choices=("instructor", "institution")', 'choices=("instructor", "student")', 1)
    archive["cohort_receipt.py"] = kit.studio._adapt(
        source, ("R10.49.24", RELEASE, 2), allowed,
        ("교수자용 1개와 전산 담당자용 3개", "교수자용 1개와 학생용 1개", 1),
        ('else "전산 담당자"', 'else "학생"', 1)).encode()
    archive["studio_receipt.py"] = kit.studio._adapt(archive["studio_receipt.py"].decode(), allowed).encode()


def prepare(folder, output, *, check=False):
    payloads = kit.snapshot(folder, PACKAGES)
    raw = manifest()
    files = {
        "VERIFY.html": kit.screen(raw, teaching=True),
        "Autograde-Verify.pyz": kit.terminal(raw, profile=_cli),
        "delivery.json": raw,
        "구성 검토.md": teaching_notice_review.review(folder, payloads[hub.FACULTY], payloads[STUDENT]),
        "README.md": kit._read(kit.SOURCE / "teaching.md", 16 << 10),
    }
    return kit.write_bundle(output, files, TOOL, check=check)


def stage(folder, output, *, audience, signature, public_key, fingerprint):
    return kit.stage_delivery(folder, output, RELEASE, PACKAGES, audience=audience, signature=signature,
                              public_key=public_key, fingerprint=fingerprint)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "stage"):
        part = commands.add_parser(name, allow_abbrev=False)
        part.add_argument("--folder", type=Path, required=True, action="append")
        part.add_argument("--output", type=Path, required=True, action="append")
        if name == "prepare":
            part.add_argument("--check", action="store_true")
        else:
            part.add_argument("--audience", choices=("instructor", "student"), required=True, action="append")
            part.add_argument("--signature", type=Path, required=True, action="append")
            part.add_argument("--public-key", type=Path, required=True, action="append")
            part.add_argument("--fingerprint", required=True, action="append")
    args = vars(parser.parse_args())
    command = args.pop("command")
    check = args.pop("check", False)
    if any(len(entries) != 1 for entries in args.values()):
        parser.error("각 항목과 수령 대상은 한 번만 지정하세요.")
    args = {key: entries[0] for key, entries in args.items()}
    try:
        if command == "prepare":
            result = dict(verifiers=prepare(**args, check=check), release=RELEASE, signed=False, production_approved=False)
        else:
            result = stage(**args)
    except FileExistsError:
        parser.exit(1, "기존 폴더를 덮어쓰지 않습니다. 새 출력 경로를 지정하세요.\n")
    except ValueError as exc:
        parser.exit(1, f"준비 중단 · {exc}\n")
    except (OSError, RuntimeError):
        parser.exit(1, "준비 중단 · 파일 경로와 접근 권한을 확인하세요.\n")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    main()
