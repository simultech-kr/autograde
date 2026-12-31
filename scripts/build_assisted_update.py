"""Build a separate offline support edition of the reviewed two-edition portal updater."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_connection_update as reviewed
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _write
from scripts.portal_update import assisted_guide
from scripts.qa_files import _cli_path, _read, _require

NAME = reviewed.NAME
FOLDER = "Autograde-Portal-Maintenance-" + reviewed.connection_release.COMMITS[2][:12]
PIN = "b8c7c8bd83d185aafa778936f33f05877a4ebc94eb19d4ed370c84b26f455638"
ERROR = "운영용 전환 도구, 설치 안내와 파일 목록을 다시 대조하세요."


def _entry(original):
    # Keep the exact validation, command construction, backup, postcondition
    # and success code. Only insert phase boundaries and replace CLI reporting.
    a = original[:original.index("    try:\n        reply = run(parser.parse_args())")]
    for old, new in [
        ("def run(args):", "def run(args, attempt):"),
        ("    if args.backup is not None", '    attempt.phase = "backup"\n    if args.backup is not None'),
        ("    check_route(before,", '    attempt.phase = "media"\n    check_route(before,'),
        ("        reply = result_line(subprocess.run(cmd, cwd=work, capture_output=True))",
         '''        attempt.phase = "verification"
        process = subprocess.run(cmd, cwd=work, capture_output=True)
        reply = attempt.response(process, result_line)'''),
        ("    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)",
         '''    from assisted_cli import dispatch, Parser
    from assisted_diagnostics import failure
    parser = Parser(description=__doc__, allow_abbrev=False)'''),
    ]:
        a = replace_once(a, old, new)
    return a + """    return dispatch(parser, run, failure)


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
"""


def _build():
    # reviewed.package() verifies the exact original PYZ digest before any translation.
    with ZipFile(BytesIO(reviewed.package())) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    files["__main__.py"] = _entry(files["__main__.py"].decode()).encode()
    for name in ("assisted_cli.py", "assisted_diagnostics.py"):
        files[name] = _read(ROOT / "scripts/portal_update" / name, 48 << 10)
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, body in sorted(files.items()):
            compile(body, name, "exec", dont_inherit=True)
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, body)
    return stream.getvalue()


def package():
    data = _build()
    _require(sha256(data).hexdigest() == PIN, ERROR)
    return data


def files():
    content = {NAME: package()}
    for platform, name in (("ubuntu", "START.html"), ("mac", "Mac.html")):
        content[name] = assisted_guide.render(platform, PIN).encode()
    content["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                     for name, data in sorted(content.items())).encode()
    return content


def build(output, *, check=False):
    _require(output.is_absolute() and output.name == FOLDER and output.parent.resolve(strict=True) == output.parent
             and ".." not in output.parts, f"실제 경로 아래 {FOLDER} 폴더를 지정하세요.")
    data = files()
    if not check:
        output.mkdir(mode=0o700)
        for name, blob in data.items():
            _write(output / name, blob)
    _require(output.resolve(strict=True) == output and set(os.listdir(output)) == data.keys()
             and all(_read(output / name, len(blob)) == blob for name, blob in data.items()), ERROR)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    try:
        build(args.output, check=args.check)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(PIN, NAME, sep="  ")
