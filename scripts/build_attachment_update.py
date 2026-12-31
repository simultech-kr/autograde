"""Build the same-edition schema 29 transition from the school baseline to attachment monitoring."""
from argparse import ArgumentParser
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_interruptions_update as previous
from scripts.build_readiness_update import _archive, _engine_pins, digest
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import attachment_release as release
from scripts.qa_files import _cli_path, _read, _require

LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "cd0a73ccd9b29d4d8f0798d4c812f1445f87a6adf719eb1918a807341ea926d6"
ERROR = "학교판과 첨부 전송 검토판의 설치 파일과 갱신 도구를 확인하세요."


def _build():
    # Start from the sealed schema-29 engine, without changing any historical issuer.
    old = previous.release
    school = old.COMMITS[1][:12]
    _require(release.COMMITS[1] == old.COMMITS[1] and release.TRANSITION == f"classwork-{school}-{LABEL}"
             and release.REVERSE == f"classwork-{LABEL}-{school}", ERROR)
    for key in ("RELEASES", "PAYLOADS", "EXAMPLES", "INSTALLERS"):
        def baseline(profile):
            return {k: v for k, v in getattr(profile, key).items() if (v if key == "RELEASES" else k)[1] == 1}
        _require(baseline(release) == baseline(old) and len(getattr(release, key)) == 4, ERROR)
    with ZipFile(BytesIO(previous.package())) as kit:
        files = {name: kit.read(name) for name in kit.namelist()}
    engines = _engine_pins(files)
    files["progress_release.py"] = _read(ROOT / "scripts/portal_update/attachment_release.py", 32768)
    policy = files["engine/upgrade_web.py"].decode()
    for key in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"):
        policy = replace_once(policy, f"{key} = {getattr(old, key)!r}", f"{key} = {getattr(release, key)!r}")
    files["engine/upgrade_web.py"] = policy.encode()
    for name in ("__main__.py", "operator_checks.py", "assisted_diagnostics.py", "engine/upgrade_web.py"):
        files[name] = files[name].replace(previous.LABEL.encode(), LABEL.encode())
    files["operator_checks.py"] = replace_once(files["operator_checks.py"].decode(),
                                               "점검기 2판", "점검기 3판").encode()
    files["__main__.py"] = replace_once(files["__main__.py"].decode(), f"TOOLS = {engines!r}",
                                         f"TOOLS = {_engine_pins(files)!r}").encode()
    _require(not any(previous.LABEL.encode() in body for body in files.values()), ERROR)
    return _archive(files, python=True)


def package():
    body = _build()
    _require(digest(body) == PIN, ERROR)
    return body


def files():
    from scripts.portal_update.attachment_guide import page
    data = {NAME: package(), **{name: page(mac=name == "Mac.html", pin=PIN, release=release)
                                for name in ("Mac.html", "START.html")}}
    data["SHA256SUMS"] = "".join(f"{digest(raw)}  {name}\n" for name, raw in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.name == FOLDER and ".." not in output.parts
             and output.parent.resolve(strict=True) == output.parent, ERROR)
    contents = files()
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".transfer-") as temp:
            stage = Path(temp) / FOLDER
            stage.mkdir(mode=0o700)
            for name, data in contents.items():
                _write(stage / name, data)
            previous.base.history._verify(stage, contents)
            _publish(stage, output)
    previous.base.history._verify(output, contents)


def pack(output, *, check=False):
    build(output, check=True)
    dest = output.with_suffix(".zip")
    raw = _archive({FOLDER + "/" + name: data for name, data in files().items()})
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".transfer-") as temp:
            stage = Path(temp) / dest.name
            _write(stage, raw)
            _require(_read(stage, len(raw)) == raw, ERROR)
            _publish(stage, dest)
    _require(_read(dest, len(raw)) == raw, ERROR)
    return digest(raw), dest.name


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--pack", action="store_true")
    args = cli.parse_args()
    try:
        if args.pack:
            print(*pack(args.output, check=args.check), sep="  ")
        else:
            build(args.output, check=args.check)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(PIN, NAME, sep="  ")
