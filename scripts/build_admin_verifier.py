"""Build the offline .62 verifier separately from the six internal admin files."""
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

from scripts.build_compact_portal import sums
from scripts.build_python_acceptance import _archive
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require
from scripts.receipt_source import recipient

SCRIPTS = ROOT / "scripts"
SRC = SCRIPTS / "receipt_source"
SIGNATURE = SCRIPTS / "delivery_signature"
TOOL = f"Autograde-Verify-{recipient.VERSION}.zip"
CLI = "Autograde-Receive.pyz"


def manifest():
    raw = _read(SRC / "delivery.json", 16 << 10)
    recipient.catalog(raw)
    return raw


def browser(raw):
    recipient.catalog(raw)
    page = _read(SRC / "verify.html", 48 << 10).decode()
    css = _read(SRC / "verify.css", 48 << 10).decode()
    code = "\n".join(_read(path, 64 << 10).decode() for path in (SIGNATURE / "sshsig.js", SRC / "verify.js"))
    _require(recipient.PIN in code and receive.NAMESPACE in code, "화면과 터미널의 기준 목록·서명 용도가 다릅니다.")
    return offline_page(page, css, code, raw, recipient.VERSION)


def offline_page(page, css, code, raw, version):
    """Bind a local catalog and the exact blocked-by-default stylesheet and script."""
    _require("</script" not in code.lower() and "</style" not in css.lower(), "검증 화면의 태그를 확인하세요.")
    for key, value in (("CSS", css), ("SCRIPT", code), ("MANIFEST", b64encode(raw).decode())):
        tag = f"__{key}__"
        _require(page.count(tag) == 1, "검증 화면에 필요한 자료가 빠졌습니다.")
        page = page.replace(tag, value)
    policy = ["default-src 'none'", "base-uri 'none'", "form-action 'none'", "object-src 'none'"]
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        policy.append(f"{tag}-src 'sha256-{pin}'")
    _require(page.count("__CSP__") == 1 and version in page, "검증 화면과 판 번호를 확인하세요.")
    return page.replace("__CSP__", "; ".join(policy)).encode()


def terminal(raw):
    recipient.catalog(raw)
    files = {"verifier.py": _read(SIGNATURE / "verify.py", 32 << 10),
             "receive.py": _read(SCRIPTS / "institution_receiving/receive.py", 32 << 10),
             "recipient.py": _read(SRC / "recipient.py", 32 << 10),
             "__main__.py": (b"from base64 import b64decode\nfrom recipient import main\n"
                             b"raise SystemExit(main(b64decode('" + b64encode(raw) + b"')))\n")}
    for name, blob in files.items():
        compile(blob, name, "exec", dont_inherit=True)
    return _archive(files)


def contents():
    raw = manifest()
    files = {"VERIFY.html": browser(raw), CLI: terminal(raw), "delivery.json": raw,
             "README.md": _read(ROOT / "docs/operations/admin-receiving-62.md", 32 << 10)}
    files["SHA256SUMS"] = sums({key: sha256(data).hexdigest() for key, data in files.items()})
    files[TOOL] = _archive(files)
    return files


def check_files(folder, files):
    original = receive._directory(folder, set(files))
    for name, data in files.items():
        _require(_read(folder / name, len(data)) == data, "검증 도구의 파일이 다릅니다.")
    _require(receive._directory(folder, set(files)) == original, "검증 중 도구 폴더가 변경되었습니다.")


def build(folder, output, *, check=False):
    raw = manifest()
    rows = recipient.catalog(raw)
    recipient.inspect(rows, folder)
    files = contents()
    if check:
        check_files(output, files)
    else:
        with receive.destination(output, folder) as stage:
            for name, data in files.items():
                receive._write(stage / name, data)
            check_files(stage, files)
            recipient.inspect(rows, folder)
            _require(contents() == files, "생성 중 검증 도구 원본이 바뀌었습니다.")
    return dict(release=recipient.VERSION, production_approved=False, publisher_verified=False,
                checked=check, admin_files=len(rows), internal_only=True,
                sha256={k: sha256(v).hexdigest() for k, v in files.items()})


def main():
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--folder", required=True, type=_cli_path, help="전산 담당자용 여섯 파일")
    parser.add_argument("--output", required=True, type=_cli_path, help="별도로 전달할 검증기 폴더")
    parser.add_argument("--check", action="store_true", help="이미 만든 검증기 대조만 수행")
    args = parser.parse_args()
    try:
        result = build(args.folder, args.output, check=args.check)
    except (ValueError, OSError, RuntimeError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "경로·접근 권한과 여유 공간을 확인하세요."
        parser.exit(1, f"검증 도구 준비 중단 · {reason}\n")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
