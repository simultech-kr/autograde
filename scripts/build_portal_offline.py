"""Assemble one installation-only cache from the reviewed portal and dependency media."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tarfile import TarError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import history_components as history
from scripts.delivery_signature.verify import _regular
from scripts.installed_pack.sources import inventory
from scripts.institution_receiving.receive import _file, _publish
from scripts.portal_components.dependency_sources import TARGETS, _bundle
from scripts.portal_inventory.medium import QA
from scripts.qa_files import _cli_path, _read, _require

RUNTIME = ROOT / "scripts/portal_offline.py"
PYTHON = {"standard": 12, "google": 20}
ERROR = "설치판과 장비별 의존성 원본, 검증한 구성 명세의 버전과 지문을 확인하세요."
LOCATION = "실제 폴더 안에 아직 없는 .pyz 파일 경로를 지정하세요."


def _installer(media, edition, profile):
    portal = history.source.intake
    raw = _read(media / portal.PORTAL / portal.server(edition), 16 << 20)
    _require(sha256(raw).hexdigest() == profile["installer_sha256"] == history.release.INSTALLERS[edition, 2],
             ERROR)
    files = history.ref.verified_server(BytesIO(raw), edition, history.release.ARCHIVES[edition])
    _require(sha256(files[history.ref.LOCK]).hexdigest() == profile["lock_sha256"]
             and sha256(files[history.ref.REQUIREMENTS]).hexdigest() == profile["requirements_sha256"], ERROR)
    return sha256(files["SHA256SUMS"]).hexdigest()


def _packages(bundle, index, profile):
    # Select by the pinned installer inventory. Older dependency media also
    # contain QA tools and metadata which must not enter the installation.
    selected, names = {}, set()
    counts = {"npm": 0, "pypi": 0}
    _require(len(bundle.namelist()) == len(set(bundle.namelist())), ERROR)
    for digest in sorted(profile["dependencies"]):
        row = index["packages"][digest]
        name, kind = row["member"], row["ecosystem"]
        _require(re.fullmatch("[0-9a-f]{64}", digest) and digest == row["sha256"]
                 and digest not in selected and digest not in QA.values()
                 and name not in names and "\\" not in name and not {"", ".", ".."}.intersection(name.split("/"))
                 and ((kind == "npm" and name.startswith("npm/") and name.endswith(".tgz"))
                      or (kind == "pypi" and re.fullmatch(r"wheels/[A-Za-z0-9_+.-]+\.whl", name))), ERROR)
        entry = bundle.getinfo(name)
        _require(entry.orig_filename == name and 0 < entry.file_size <= 80 << 20, ERROR)
        selected[digest] = dict(member=name, size=entry.file_size)
        names.add(name)
        counts[kind] += 1
    _require(counts["npm"] == profile["npm"] == 68 and counts["pypi"] == profile["python"] == PYTHON[profile["edition"]],
             ERROR)
    return selected


def _add(zipped, name, data):
    # Fixed timestamp, permissions and ZIP_STORED for reproducibility on both hosts.
    info = ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100600 << 16
    zipped.writestr(info, data)


def _assemble(dest, bundle, meta):
    raw = (json.dumps(meta, sort_keys=True, separators=(",", ":")) + "\n").encode()
    main = _read(RUNTIME, 128 << 10)
    _require(main.count(b"@INDEX_SHA256@") == 1, "오프라인 실행 도구의 목록 지문 위치를 확인하세요.")
    main = main.replace(b"@INDEX_SHA256@", sha256(raw).hexdigest().encode())
    compile(main, "__main__.py", "exec")
    with _file(dest) as stream:
        with ZipFile(stream, "w") as packed:
            _add(packed, "__main__.py", main)
            _add(packed, "meta.json", raw)
            for digest, item in meta["packages"].items():
                data = bundle.read(item["member"])
                _require(len(data) == item["size"] and sha256(data).hexdigest() == digest, ERROR)
                _add(packed, "data/" + digest, data)
        stream.flush()
        os.fsync(stream.fileno())
    with _regular(dest) as (stream, size):
        with ZipFile(stream) as packed:
            _require(packed.testzip() is None and packed.read("__main__.py") == main
                     and packed.read("meta.json") == raw, ERROR)
        stream.seek(0)
        return file_digest(stream, "sha256").hexdigest(), size


def build(media: Path, edition: str, target: str, output: Path) -> dict:
    _require(edition in PYTHON and target in TARGETS, ERROR)
    media, output = _cli_path(media), _cli_path(output)
    _require(output.suffix == ".pyz" and not os.path.lexists(output)
             and output.parent.resolve(strict=True) == output.parent and output.parent.is_dir(), LOCATION)
    parent = output.parent.lstat()
    history._inputs(media)
    index = inventory(media)
    profile = index["profiles"][edition + "-" + target]
    _require(profile["edition"] == edition and profile["target"] == target
             and profile["source_commit"] == history.release.COMMITS[2]
             and index["release"] == history.VERSION == "3405e7cc80d5", ERROR)
    sums = _installer(media, edition, profile)
    raw, pin = _bundle(media, edition, target)
    _require(sha256(raw).hexdigest() == pin == profile["bundle_sha256"], ERROR)
    summary = dict(release=history.VERSION, edition=edition, target=target,
                   installer_sha256=profile["installer_sha256"], sums_sha256=sums)
    with ZipFile(BytesIO(raw)) as bundle, TemporaryDirectory(dir=output.parent, prefix=".ag-offline-") as tmp:
        selected = _packages(bundle, index, profile)
        stage = Path(tmp) / "offline.pyz"
        digest, size = _assemble(stage, bundle, dict(summary, packages=selected))
        _require(output.parent.resolve(strict=True) == output.parent
                 and os.path.samestat(parent, output.parent.lstat()), LOCATION)
        _publish(stage, output)
    return dict(**summary, sha256=digest, bytes=size, python=profile["python"], npm=profile["npm"],
                production_approved=False, redistribution_approved=False)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--edition", choices=PYTHON, required=True)
    parser.add_argument("--target", choices=TARGETS, required=True)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.edition, args.target, args.output)
    except (ValueError, OSError, KeyError, SyntaxError, TarError, BadZipFile, RuntimeError):
        parser.error(ERROR + " " + LOCATION)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
