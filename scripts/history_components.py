"""Create or verify the six offline component profiles and notice handout for 3405e7cc80d5."""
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

from scripts import build_history_delivery as source
from scripts import export_portal_components as previous, export_portal_notices as handout
from scripts.build_gradebook_delivery import _private
from scripts.portal_update import operations_history_release as release
from scripts.qa_files import _cli_path, _read, _require

VERSION = "3405e7cc80d5"
INPUTS = "6bcb22045a5da2e3e146004898ab7008cfcc9debf0c29e4f9e4e382a5b6129f7"
METADATA = "048f69fa8747aa678cdf0769983bad17c88740e0410ad5b31ee711cdfb8225e1"
INVENTORY = "f62665f2710be0e86a52e56629a3cac0b36f2bc590fb329385616fc6fcc6d736"
SUMS = "a9a08f17a8566dd379a5326dc9c917fe3f8c5e0a36aebbb3cc6f9f21d2b7791d"
NOTICE = "3111ca95801f831a793d4d2e2bdd64cdc20a7e3c312f6fbd273d03764efc28a4"
ERROR = "운영 이력판의 설치 원본, 의존성 목록과 고지 검토 자료를 확인하세요."

# Keep every release-dependent import private, including the package collector's
# installer guard. Earlier tools can run in the same process with their own pins.
ref = _private(previous.ref, "adf4a906c76e47618bdf5678c23c249a7ba6d255c4d20eeeb467c6d73e440ed4")
ref.release = release
base = _private(previous, "c45e80e8b0480dcbac7e1f011fbdb8ca896dfbaa717316cd0aa7d71b45fc5e06")
base.dependency_sources = _private(previous.dependency_sources,
                                  "8f9426a51ac955232e2377c9d6062ae2a062b0a6133992b57750e5bccf20f98c")
base.disclosure = _private(previous.disclosure, "1d65c05bd5794402cf9ce271e832c58c92d54dc45b4a2f461c8f8cbb80d1ebd5")
base.disclosure.dependency_sources = base.dependency_sources
base.ref = base.dependency_sources.current = base.disclosure.ref = ref
base.source, base.VERSION, base.FOLDER = source, VERSION, "Autograde-Components-" + VERSION
notices = _private(handout, "52bbb9af1bae38e6e52f77bd9cba49efdd0b54afa05ae7474947555a9fcb18f5")
notices.base, notices.REVIEWED = base, SUMS
notices.NAME = "Autograde-Notice-Review-" + VERSION + ".html"
_review, _assemble = base.review, notices.assemble
_require(previous.VERSION == release.COMMITS[1][:12] and source.intake.RELEASE == VERSION == release.COMMITS[2][:12]
         and source.intake.SERVER_PINS == release.ARCHIVES and source.INSTALLERS == release.INSTALLERS, ERROR)


def _pinned(path, pin):
    raw = _read(path, 2 << 20)
    _require(sha256(raw).hexdigest() == pin, ERROR)
    return json.loads(raw)


def _inputs(media):
    """Bind the installer contents to the separately recorded candidate source, including both web locks."""
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), base.LOCATION)
    portal = media / source.intake.PORTAL
    metadata = _pinned(portal / "release.json", METADATA)
    inputs = _pinned(portal.parent / "source/inputs.json", INPUTS)["inputs"]["installation"]
    _require(metadata["source_commit"] == release.COMMITS[2] and metadata["trial"] is True
             and metadata["production_approved"] is metadata["modified"] is False
             and len(inputs) == 484 and {"web/package.json", "web/package-lock.json", "uv.lock"} <= inputs.keys(), ERROR)
    for edition in base.EDITION:
        item = metadata["editions"][edition]
        raw = _read(portal / source.intake.server(edition), 16 << 20)
        _require(sha256(raw).hexdigest() == item["zip_sha256"] == release.INSTALLERS[edition, 2]
                 and item["server_sha256"] == release.ARCHIVES[edition], ERROR)
        files = ref.verified_server(BytesIO(raw), edition, item["server_sha256"])
        manifest = files["source/.autograde-source-manifest.json"]
        _require(sha256(manifest).hexdigest() == item["manifest_sha256"]
                 and sha256(files[ref.WHEEL]).hexdigest() == item["wheel_sha256"], ERROR)
        entries = json.loads(manifest)
        generated = {key.removeprefix("source/") for key in (ref.WHEEL, ref.LAB, ref.REQUIREMENTS)}
        # Two audience-specific README files are rewritten when the installer is packaged.
        _require(entries.keys() == inputs.keys() | generated
                 and all(sha256(files["source/" + name]).hexdigest() == pin for name, pin in entries.items())
                 and all(entries[name] == pin for name, pin in inputs.items()
                         if name not in ("README.md", "web/README.md")), ERROR)


def review(media):
    _inputs(media)
    payload, inventory = _review(media)
    _require(sha256(payload["SHA256SUMS"]).hexdigest() == SUMS
             and sha256(payload["inventory.json"]).hexdigest() == INVENTORY
             and payload["inventory.json"] == base.encode(inventory)
             and all(inventory[key] is False for key in base.FLAGS), ERROR)
    return payload, inventory


def assemble(media):
    screen, record = _assemble(media)
    _require(sha256(screen).hexdigest() == record["sha256"] == NOTICE and record["reviewed_inputs_sha256"] == SUMS
             and all(record[key] is False for key in base.FLAGS), ERROR)
    return screen, record


base.review, notices.assemble = review, assemble


def run(media, *, check, resume=False):
    folder, page = media / base.FOLDER, media / notices.NAME
    existing = os.path.lexists(folder), os.path.lexists(page)
    if resume:
        # The component directory is published atomically and always comes first.
        # Never accept a partial directory, an orphan handout or a different version.
        _require(not check and existing[0], "이어 만들려면 이 버전의 구성 명세 폴더가 필요합니다.")
    elif not check:
        _require(not any(existing), base.LOCATION)
    components = base.export(media, folder, check=check or resume)
    report = notices.export(media, page, check=check or (resume and existing[1]))
    _require(components["sums_sha256"] == report["reviewed_inputs_sha256"] == SUMS
             and components["release"] == report["release"] == VERSION, ERROR)
    return dict(components=components, notices=report)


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
