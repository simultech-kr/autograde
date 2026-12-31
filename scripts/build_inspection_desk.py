"""Build R2 of the institution desk with a single installation, package and live route check."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_desk as desk, build_installed_pack as pack, build_portal_health as health
from scripts import build_portal_desk
from scripts.build_gradebook_delivery import _private
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "scripts/inspection"
FOLDER = desk.FOLDER + "-r2"
PINS = {"site": "9cd0f8d920d048825240754ae76a377561a94f154dd8a1184bcd2f676b180958",
        "desk": "3bc4da7be1553831a0ef920849d322ea86767a3716020b1ac2d75465229202f1",
        "pack": "18c6cb2684bdcb311b3834559c2c38cc5f3cea5c7314b524012b3486de14af74",
        "health": "e64bf027738153d67a7b249f14e49c469f4434727a17b1064cf49899cd21fbd1"}
ERROR = "원본 설치 도우미와 점검 도구의 버전, 출력 폴더 및 파일을 확인하세요."
ENTRY = """import sys
try:
    import current_site, selections
    from scripts.inspection.cli import main
except ImportError:
    print("시스템 Python 3.12 전체 설치와 표준 라이브러리를 확인하세요.", file=sys.stderr)
    raise SystemExit(2)
raise SystemExit(main(current_site, selections.PROFILES))
""".encode()


def digest(raw):
    return sha256(raw).hexdigest()


def application(media):
    parts = {"__main__.py": ENTRY, "scripts/inspection/__init__.py": b""}
    # Work from the reviewed inputs in the source tree. Never import or run the supplied media.
    for kind, origin, raw in (("pack", pack, pack.application(media)), ("health", health, health.application())):
        shipped = _read(media / origin.FOLDER / origin.COMMAND, 256 << 10)
        _require(digest(raw) == PINS[kind] and shipped == raw, ERROR)
        with ZipFile(BytesIO(raw)) as bundle:
            for name in bundle.namelist():
                if name in {"__main__.py", "previous_site.py", "scripts/portal_health/cli.py"}:
                    continue
                body = bundle.read(name)
                _require(parts.setdefault(name, body) == body, ERROR)
    _require(digest(parts["current_site.py"]) == PINS["site"], ERROR)
    for file in ("cli.py", "routes.py"):
        parts["scripts/inspection/" + file] = _read(ASSETS / file, 64 << 10)
    for name, body in parts.items():
        compile(body, name, "exec")
    return health.archive(parts)


def build(media, folder, *, check=False):
    from scripts.inspection.pages import adapt
    reviewed = desk.build(media, media / desk.FOLDER, check=True)
    _require(reviewed["zip_sha256"] == PINS["desk"] and reviewed["orders_created"] == 0, ERROR)
    payload = desk.files(media)
    _require(digest(payload.pop("site/check_history_site.py")) == PINS["site"], ERROR)
    del payload["SHA256SUMS"]
    app = application(media)
    payload["site/Inspect.pyz"] = app
    for page in ("START.html", "site/START.html"):
        payload[page] = adapt(page, payload[page], digest(app))
    payload["SHA256SUMS"] = "".join(f"{digest(body)}  {name}\n" for name, body in sorted(payload.items())).encode()
    # The original writer provides deterministic, exclusive publication and exact-content checks.
    writer = _private(build_portal_desk, "fc13c7a349289d6e95030541ebbda04972b281dc64002c1b11c0a405171ebf5e")
    writer.FOLDER, writer.VERSION = FOLDER, desk.VERSION
    writer.KITS = desk.KITS
    writer.files = lambda _: payload
    result = writer.build(media, folder, check=check)
    return dict(result, revision=2, inspector_sha256=digest(app), zip_bytes=len(writer.archive(payload)),
                orders_created=0, previous_desk_changed=False, inputs=PINS)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", required=True, type=_cli_path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.media, args.output, check=args.check), indent=2, sort_keys=True))
    except (OSError, KeyError, RuntimeError, ValueError):
        cli.error(ERROR)
