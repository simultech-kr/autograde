"""Create an offline, credential-free classroom workstation kit for a reviewed server release."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _require
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read
from scripts.site55.catalog import APPLICATION, VERSION
from scripts.site55.versions import SEAT_RELEASES as RELEASES, identify

# Reviewed versions ship the same three probe modules and public entry point.
SOURCES = {
    "src/autograde/operations_probe.py": "02c2d360210f06f54f15ed3fbaff2dc262ae1ea1d16da19e685f3cc20dc09585",
    "src/autograde/operations_public.py": "6d74174da2cd29bfcf9e22c169482c431f38cca660d748598e6cf3fd4780626f",
    "src/autograde/operations_portal.py": "0e6d4e5bb88ee2f9a9f94a0799a9933bf7645b098e2024a199e2a0be40ed9318",
    "scripts/public_check_entry.py": "935f0c92c79d2e368c18badd5b64ef23848464886341ab0f66bea33569859ab6",
}
MAIN = b"""import sys
from scripts.site55.cli import main
if sys.stdout is not None:
    sys.stdout.reconfigure(errors="replace")
raise SystemExit(main(sys.argv[1:]))
"""


def digest(raw):
    return sha256(raw).hexdigest()


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as output:
        for name, raw in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            output.writestr(info, raw)
    return stream.getvalue()


def program(*, release=55):
    version, _ = identify(release)
    body = {"__main__.py": MAIN, "autograde/__init__.py": b"", "scripts/__init__.py": b""}
    for path, expected in SOURCES.items():
        # The sealed .55–.61 kits use the .47 transport and the .55 login
        # checks. Keep both independent of changes to live portal diagnostics.
        src = ROOT / path
        if src.name in {"operations_probe.py", "operations_public.py"}:
            src = ROOT / "tests/fixtures/upgrade" / f"{src.stem}_104947.py"
        elif src.name == "operations_portal.py":
            src = ROOT / "tests/fixtures/upgrade/operations_portal_104955.py"
        raw = _read(src, 128 << 10).replace(b"\r\n", b"\n")
        _require(digest(raw) == expected, f"원본 코드가 {version} 점검 기준과 다릅니다.")
        body[path.removeprefix("src/")] = raw
    for name in ("__init__", "catalog", "receipt", "probe", "cli"):
        path = f"scripts/site55/{name}.py"
        body[path] = _read(ROOT / path, 128 << 10).replace(b"\r\n", b"\n")
        if name == "catalog":
            # Bind only the constant in the packed copy. Keep the .55 input
            # intact and never accept an arbitrary release in the field CLI.
            marker = b'\nVERSION = "R10.49.55"\n'
            _require(body[path].count(marker) == 1, "점검 도구 버전 선언을 확인하세요.")
            body[path] = body[path].replace(marker, f'\nVERSION = "{version}"\n'.encode("ascii"))
    if release == 61:
        body["__main__.py"] = MAIN.replace(b"scripts.site55.cli", b"scripts.site61.cli")
        for module in ("__init__", "receipt", "cli"):
            path = f"scripts/site61/{module}.py"
            body[path] = _read(ROOT / path, 128 << 10).replace(b"\r\n", b"\n")
    for name, raw in body.items():
        compile(raw, name, "exec", dont_inherit=True)
    return archive(body)


def files(*, release=55):
    from scripts.site55.guide import render

    _, application = identify(release)
    cli = program(release=release)
    kit = {application: cli, "START.html": render(digest(cli), release=release)}
    if release == 61:
        from scripts.site61.guide import render as room_guide
        kit["PAIR.html"] = kit["START.html"]
        kit["START.html"] = room_guide(digest(cli))
    kit["SHA256SUMS"] = "".join(f"{digest(b)}  {name}\n" for name, b in sorted(kit.items())).encode()
    kit[application.removesuffix(".pyz") + ".zip"] = archive(kit)
    return kit


def build(output, check=False, *, release=55):
    output = _cli_path(output)
    version, _ = identify(release)
    kit = files(release=release)

    def verify(folder):
        listing = receive._directory(folder, set(kit))
        for name, expected in kit.items():
            _require(_read(folder / name, 1 << 20) == expected, "원본과 파일 내용이 다릅니다.")
        _require(listing == receive._directory(folder, set(kit)), "검사 중 변경된 폴더입니다.")

    if check:
        verify(output)
    else:
        with receive.destination(output, ROOT / "scripts") as stage:
            for name, data in kit.items():
                receive._write(stage / name, data)
            verify(stage)
    return dict(release=version, verified=True, rebuilt=check, signed=False, production_approved=False,
                files={name: {"bytes": len(raw), "sha256": digest(raw)} for name, raw in kit.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=RELEASES, default=55)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        summary = build(args.output, args.check, release=args.release)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"조립을 중단했습니다. 원본과 출력 경로를 확인하세요. ({type(error).__name__})\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
