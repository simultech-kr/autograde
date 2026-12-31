"""Prepare an independent verifier or stage an externally signed institution evaluation."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as kit
from scripts.delivery_signature import verify
from scripts.institution_receiving import receive as check

HERE = Path(__file__).resolve().with_name("institution_receiving")
TOOL = f"Autograde-Institution-Verify-{check.RELEASE}.zip"


def manifest():
    raw = kit._read(HERE / "delivery.json", 16 << 10)
    check.items(raw)
    return raw


def screen(raw):
    page = kit._read(HERE / "verify.html", 32 << 10).decode()
    for token, value in [
        ("SSHSIG", kit._read(kit.SOURCE / "sshsig.js", 16 << 10).decode()),
        ("MANIFEST", b64encode(raw).decode()), ("NAMESPACE", check.NAMESPACE),
    ]:
        page = page.replace(f"@@{token}@@", value)
    return offline_page(page, "VERIFY")


def offline_page(page, active):
    links = []
    for key, title in (("VERIFY", "배포 파일 확인"), ("VISIT", "실습실 점검")):
        current = ' aria-current="page"' if key == active else ''
        links.append(f'<a href="{key}.html"{current}>{title}</a>')
    nav = '<nav aria-label="기관 평가">' + "".join(links) + '</nav>'
    page = page.replace("@@CSS@@", kit._read(HERE / "base.css", 16 << 10).decode()).replace("@@NAV@@", nav)
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        page = page.replace(f"@@{tag.upper()}@@", b64encode(sha256(block.encode()).digest()).decode())
    if "@@" in page or check.RELEASE not in page:
        raise ValueError("검증 화면의 버전과 연결을 확인하세요.")
    return page.encode()


def visit():
    from scripts.institution_receiving.visit import render
    return offline_page(render(), "VISIT")


def terminal(raw):
    files = {"verifier.py": kit._read(kit.SOURCE / "verify.py", 32 << 10),
             "receive.py": kit._read(HERE / "receive.py", 32 << 10),
             "__main__.py": (b"from base64 import b64decode\nfrom receive import main\n"
                             b"raise SystemExit(main(b64decode('" + b64encode(raw) + b"')))\n")}
    for name, data in files.items():
        compile(data, name, "exec", dont_inherit=True)
    return kit.packages._archive(files)


def prepare(folder, output, *, check_only=False):
    raw = manifest()
    folder, output = folder.absolute(), output.absolute()
    if (output.resolve().is_relative_to(folder.resolve(strict=True))
            or any(p.exists() and p.samefile(folder) for p in output.parents)):
        raise ValueError("검증 도구는 기관 평가 자료 밖에 따로 보관하세요.")
    check.inspect_files(raw, folder)
    files = {"delivery.json": raw, "VERIFY.html": screen(raw), "VISIT.html": visit(), "Autograde-Receive.pyz": terminal(raw),
             "README.md": kit._read(HERE / "README.md", 16 << 10)}
    pins = kit.write_bundle(output, files, TOOL, check=check_only)
    return dict(release=check.RELEASE, signed=False, production_approved=False, verifiers=pins)


def stage(folder, output, signature, public_key, fingerprint):
    raw = manifest()
    header = check.authorize(raw, verify._read(signature), verify._read(public_key), fingerprint)
    folder = folder.absolute()
    with check.destination(output, folder) as stage:
        original = check._directory(folder, {row["name"] for row in check.items(raw)})
        target = stage / "artifacts"
        target.mkdir(mode=0o700)
        check.inspect_files(raw, folder, target)
        for name, data in header.items():
            check._write(stage / name, data)
        # Reopen the complete result using the same checks run by the recipient.
        receipt = check.receive(raw, stage, fingerprint)
        if check._directory(folder, {row["name"] for row in check.items(raw)}) != original:
            raise ValueError("준비 중 원본 자료가 변경되었습니다.")
    return dict(release=check.RELEASE, signature_verified=True, production_approved=False,
                manifest_sha256=receipt["manifest_sha256"], files=len(receipt["artifacts"]))


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "stage"):
        part = commands.add_parser(command, allow_abbrev=False)
        args = ["folder", "output"]
        if command == "prepare":
            part.add_argument("--check", action="store_true")
        else:
            args.extend(["signature", "public-key", "fingerprint"])
        for name in args:
            part.add_argument("--" + name, type=str if name == "fingerprint" else Path, action="append", required=True)
    opts = vars(parser.parse_args(argv))
    command = opts.pop("command")
    only = opts.pop("check", False)
    if any(len(values) != 1 for values in opts.values()):
        parser.error("각 인자를 한 번만 지정하세요.")
    args = {k: v[0] for k, v in opts.items()}
    try:
        result = prepare(**args, check_only=only) if command == "prepare" else stage(**args)
    except ValueError as exc:
        parser.exit(1, f"기관 평가 자료 확인 중단 · {exc}\n")
    except (OSError, RuntimeError):
        parser.exit(1, "기관 평가 자료 확인 중단 · 원본과 출력 경로, 권한과 저장 공간을 확인하세요.\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
