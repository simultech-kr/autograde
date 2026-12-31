"""Build a reproducible, self-contained portal diagnostics kit for both supported installation releases."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_site as current, build_readiness_site as previous
from scripts.build_history_inspect import manifests
from scripts.institution_receiving.receive import _publish, _write
from scripts.qa_files import _cli_path, _read, _require

FOLDER = "Autograde-Portal-Health-" + current.VERSION
COMMAND = "Portal-Check.pyz"
ASSETS = ROOT / "scripts/portal_health"
ERROR = "포털 진단 도구 폴더의 위치, 버전과 기존 파일을 확인하세요."
CONFIG = {
    "scripts/deploy/installation_profile.py": "e338e5c9805fe66372e64114616c55d63ef131c9d9543eebba82d539cd05b058",
    "scripts/deploy/deployment_config.py": "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab",
}
START = """import sys
try:
    import current_site, previous_site
    from scripts.portal_health.cli import main
except ImportError:
    print("Python 3.12 표준 라이브러리를 불러오지 못했습니다. Ubuntu에서는 python3.12 전체 패키지 설치 상태를 확인하세요.", file=sys.stderr)
    raise SystemExit(2)
raise SystemExit(main((current_site, previous_site)))
""".encode()


def archive(parts):
    stream = BytesIO()
    with ZipFile(stream, "w") as bundle:
        for name, raw in sorted(parts.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            bundle.writestr(entry, raw)
    return stream.getvalue()


def application():
    parts = {"__main__.py": START, "scripts/__init__.py": b"", "scripts/deploy/__init__.py": b"",
             "scripts/portal_health/__init__.py": b""}
    pins = manifests()
    for site, name in ((previous, "previous_site.py"), (current, "current_site.py")):
        code = site.files()[site.COMMAND]
        _require(sha256(code).hexdigest() == site.PIN and pins[site.VERSION] == site.MANIFESTS, ERROR)
        parts[name] = code
    for name, pin in CONFIG.items():
        parts[name] = _read(ROOT / name, 64 << 10)
        _require(sha256(parts[name]).hexdigest() == pin, ERROR)
    for name in ("engine.py", "cli.py"):
        parts["scripts/portal_health/" + name] = _read(ASSETS / name, 64 << 10)
    for name, body in parts.items():
        compile(body, name, "exec")
    return archive(parts)


def files():
    page = _read(ASSETS / "view.html", 32 << 10).decode().replace("\r\n", "\n")
    for name, label in (("view.css", "STYLE"), ("view.js", "SCRIPT")):
        text = _read(ASSETS / name, 64 << 10).decode().replace("\r\n", "\n")
        pin = b64encode(sha256(text.encode()).digest()).decode("ascii")
        for marker, value in (("@" + label + "@", text), ("@" + label + "_HASH@", pin)):
            _require(page.count(marker) == 1, ERROR)
            page = page.replace(marker, value)
    parts = {"START.html": page.encode(), COMMAND: application()}
    parts["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                  for name, raw in sorted(parts.items())).encode()
    return parts


def _folder(folder, parts):
    _require(folder.resolve(strict=True) == folder and set(os.listdir(folder)) == parts.keys()
             and all(_read(folder / name, len(raw)) == raw for name, raw in parts.items()), ERROR)


def build(folder, *, check=False):
    _require(folder.is_absolute() and folder.name == FOLDER and folder.parent.resolve(strict=True) == folder.parent,
             ERROR)
    dest = folder.with_suffix(".zip")
    parts = files()
    package = archive({FOLDER + "/" + name: raw for name, raw in parts.items()})
    # The archive is published last. An interruption after publishing the
    # directory may be resumed only after checking every existing byte.
    if not check:
        _require(not os.path.lexists(dest), ERROR)
        with TemporaryDirectory(prefix=".portal-health-", dir=folder.parent) as tmp:
            stage = Path(tmp)
            if not os.path.lexists(folder):
                (stage / FOLDER).mkdir(mode=0o700)
                for name, raw in parts.items():
                    _write(stage / FOLDER / name, raw)
                _folder(stage / FOLDER, parts)
                _publish(stage / FOLDER, folder)
            _folder(folder, parts)
            _write(stage / dest.name, package)
            _require(_read(stage / dest.name, len(package)) == package, ERROR)
            _publish(stage / dest.name, dest)
    _folder(folder, parts)
    _require(_read(dest, len(package)) == package, ERROR)
    return dict(verified=True, releases=[current.VERSION, previous.VERSION], production_approved=False,
                zip_sha256=sha256(package).hexdigest(), zip_bytes=len(package),
                entries={name: sha256(body).hexdigest() for name, body in parts.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = build(args.output, check=args.check)
    except (OSError, ValueError):
        parser.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
