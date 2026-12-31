"""Build the .63 offline tools for checking a selected institution workflow before opening ZIPs."""
from argparse import ArgumentParser
from base64 import b64encode
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_admin_verifier as base, build_lookup_continuity as final
from scripts import build_classroom62 as classroom
from scripts.delivery_signature import verify
from scripts.institution_receiving import receive
from scripts.portal_compact.rebuild import _pins
from scripts.qa_files import _cli_path, _read, _require
from scripts.receipt_source import lookup_recipient as recipient

SRC = base.SRC
TOOL = f"Autograde-Verify-{recipient.VERSION}.zip"
CLI = base.CLI
ARCHIVES = {
    final.release.UPDATE: final.release.DELIVERIES[final.release.UPDATE],
    final.REPLACEMENT + ".zip": final.release.REPLACEMENT_ZIP_PIN,
    final.NAME: final.ARCHIVE_PIN,
}


def manifest():
    """The exact .62 sources must stay bound to their original edition and machine."""
    raw = _read(SRC / "lookup-delivery.json", 32 << 10)
    rows = {r["name"]: r for r in recipient.catalog(raw)}
    expected = _read(classroom.DELIVERY, 16 << 10)
    _require(sha256(expected).hexdigest() == classroom.DELIVERY_PIN, ".62 원본 목록을 확인하세요.")
    originals = _pins(classroom.release)
    for edition in classroom.EDITIONS:
        for target in classroom.TARGETS:
            name = classroom.filename(target, edition)
            compact = f"Autograde-Compact-{edition}-{target}.zip"
            _require(rows[name] == verify._select(expected, name, "institution")
                     and rows[compact]["sha256"] == originals[compact], ".62 설치 ZIP의 지문을 확인하세요.")
    _require(recipient.VERSION == final.release.VERSION
             and all(rows[name]["sha256"] == pin for name, pin in ARCHIVES.items()),
             ".63 검증 목록이 발급한 갱신·교체·최종 백업 ZIP과 다릅니다.")
    return raw


def browser(raw):
    recipient.catalog(raw)
    html = _read(SRC / "lookup-verify.html", 32 << 10).decode()
    css = _read(SRC / "lookup-verify.css", 48 << 10).decode()
    js = _read(SRC / "lookup-verify.js", 64 << 10).decode()
    _require(js.count("__CATALOG_PIN__") == 1 and receive.NAMESPACE in js, "화면과 터미널의 지문을 확인하세요.")
    script = _read(base.SIGNATURE / "sshsig.js", 64 << 10).decode() + "\n" + js.replace("__CATALOG_PIN__", recipient.PIN)
    return base.offline_page(html, css, script, raw, recipient.VERSION)


def terminal(raw):
    recipient.catalog(raw)
    files = {"verifier.py": _read(base.SIGNATURE / "verify.py", 32 << 10),
             "receive.py": _read(base.SCRIPTS / "institution_receiving/receive.py", 32 << 10),
             "recipient.py": _read(SRC / "lookup_recipient.py", 32 << 10),
             "__main__.py": (b"from base64 import b64decode\nfrom recipient import main\n"
                             b"raise SystemExit(main(b64decode('" + b64encode(raw) + b"')))\n")}
    for name, blob in files.items():
        compile(blob, name, "exec", dont_inherit=True)
    return base._archive(files)


def contents():
    raw = manifest()
    files = {"VERIFY.html": browser(raw), CLI: terminal(raw), "delivery.json": raw,
             "README.md": _read(ROOT / "docs/operations/admin-receiving-63.md", 32 << 10)}
    files["SHA256SUMS"] = base.sums({name: sha256(data).hexdigest() for name, data in files.items()})
    files[TOOL] = base._archive(files)
    return files


def _issued(media, rows):
    with ExitStack() as stack:
        for name in ARCHIVES:
            stream, length = stack.enter_context(verify._regular(media / Path(name).stem / name))
            _require(length == rows[name]["size"], f"{name}의 크기가 다릅니다.")
            receive._transfer(stream, rows[name], None)


def build(media, output, *, check=False):
    media, output = _cli_path(media), _cli_path(output)
    _require(not output.is_relative_to(media) or output.parent == media,
             "검증기는 기존 배포 자료의 하위 폴더에 넣지 마세요.")
    files = contents()
    rows = {r["name"]: r for r in recipient.catalog(files["delivery.json"])}
    _issued(media, rows)
    if check:
        base.check_files(output, files)
    else:
        with receive.destination(output, media / Path(final.NAME).stem) as stage:
            for name, data in files.items():
                receive._write(stage / name, data)
            base.check_files(stage, files)
            _issued(media, rows)
            _require(contents() == files, "검증기 준비 중 코드 또는 안내서가 달라졌습니다.")
    return dict(checked=check, release=recipient.VERSION, production_approved=False,
                publisher_verified=False, internal_only=True, archive_options=len(rows),
                sha256={k: sha256(v).hexdigest() for k, v in files.items()})


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(parser.parse_args())), sort_keys=True))
    except (ValueError, OSError, RuntimeError, KeyError, SyntaxError):
        parser.exit(1, "검증기 준비 중단 · 발급한 세 ZIP, 원본 목록과 결과 경로를 확인하세요.\n")
