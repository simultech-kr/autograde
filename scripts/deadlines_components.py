"""Rebuild the six installation inventories and notices for the student-deadline edition."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_delivery as source, history_components as previous
from scripts.build_gradebook_delivery import _private
from scripts.installed_pack import sources as original_sources
from scripts.portal_update import deadlines_release as release
from scripts.qa_files import _cli_path, _read, _require

VERSION = "3d1ca87cd4ba"
INPUTS = "e48b931ceaa429e625859b402c8c87692a4605c3a17c2c0576bc01c6bb9ab70c"
METADATA = "6e29f906873eb0ff763b7eaa6a10e6862cd107fd90fb1fd0ae394b8abfe60510"
INVENTORY = "cad6cc74c0e26b636e1518a59d40ff2b471a9086613d8d86e4c85afc663c7834"
SUMS = "21c30a85000ed3b314fd633a4da737122834d5056dac142bd5282c086441b5c8"
NOTICE = "c1e9a207122ee2cde11600964933f45ee056280c8d9a9c0e468c81303cecab6d"
ERROR = "학생별 마감판의 설치 ZIP, 구성 명세와 고지 검토본을 확인하세요."

# Keep this profile and all of its installer readers independent of the previous release.
_engine = _private(previous, "3f88ca8f79054ea3c96cb55e23161e7735518d5d7c0ccf9621b695c5e15f35c7")
base, notices, ref = _engine.base, _engine.notices, _engine.ref
_engine.release = ref.release = release
_engine.source = base.source = source
_engine.VERSION = base.VERSION = VERSION
_engine.INVENTORY, _engine.NOTICE, _engine.ERROR = INVENTORY, NOTICE, ERROR
_engine.SUMS = notices.REVIEWED = SUMS
base.FOLDER = "Autograde-Components-" + VERSION
notices.NAME = "Autograde-Notice-Review-" + VERSION + ".html"
_require(source.intake.RELEASE == VERSION == release.COMMITS[2][:12]
         and previous.VERSION == release.COMMITS[1][:12] and source.kit.release is release
         and source.intake.SERVER_PINS == release.ARCHIVES and source.INSTALLERS == release.INSTALLERS, ERROR)
_pinned = _engine._pinned


def _inputs(media):
    """Match source, generated files and metadata to the original, reviewed installer ZIPs."""
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), base.LOCATION)
    portal = media / source.intake.PORTAL
    metadata = _pinned(portal / "release.json", METADATA)
    inputs = _pinned(portal.parent / "source/inputs.json", INPUTS)["inputs"]["installation"]
    _require(metadata["source_commit"] == release.COMMITS[2] and metadata["trial"] is True
             and metadata["production_approved"] is metadata["modified"] is False and len(inputs) == 486
             and {"src/autograde/student_deadlines.py", "src/autograde/instructor_student_deadlines.py",
                  "web/package.json", "web/package-lock.json", "uv.lock"} <= inputs.keys(), ERROR)
    for edition in base.EDITION:
        item = metadata["editions"][edition]
        raw = _read(portal / source.intake.server(edition), 16 << 20)
        _require(sha256(raw).hexdigest() == item["zip_sha256"] == release.INSTALLERS[edition, 2]
                 and item["server_sha256"] == release.ARCHIVES[edition], ERROR)
        files = ref.verified_server(BytesIO(raw), edition, item["server_sha256"])
        manifest = files["source/.autograde-source-manifest.json"]
        entries = json.loads(manifest)
        generated = {key.removeprefix("source/") for key in (ref.WHEEL, ref.LAB, ref.REQUIREMENTS)}
        # The two README files have separate audience-specific packaging text.
        _require(sha256(manifest).hexdigest() == item["manifest_sha256"]
                 and sha256(files[ref.WHEEL]).hexdigest() == item["wheel_sha256"]
                 and entries.keys() == inputs.keys() | generated
                 and all(sha256(files["source/" + name]).hexdigest() == pin for name, pin in entries.items())
                 and all(entries[name] == pin for name, pin in inputs.items()
                         if name not in ("README.md", "web/README.md")), ERROR)


_engine._inputs = _inputs
review, assemble, run = _engine.review, _engine.assemble, _engine.run
sources = _private(original_sources, "0a07cbf40df674e16639cc5240e473dd741e047d8f953072b699046eb0b72749")
sources.source = _engine
inventory = sources.inventory

if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--create", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--resume", action="store_true", help="기존 명세를 확인하고 누락된 고지 화면만 생성")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(base.encode(run(args.media, check=args.check, resume=args.resume)))
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, BadZipFile, TarError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else ERROR)
