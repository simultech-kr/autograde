"""Assemble one of the six installation caches for the individual-deadline release."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_offline as prior, deadlines_components as history
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _cli_path, _read, _require

VERSION = history.VERSION
ERROR, LOCATION = prior.ERROR, prior.LOCATION
PYTHON, TARGETS = prior.PYTHON, prior.TARGETS
RUNTIME = prior.RUNTIME
SUMS = {
    "standard": "a11ce5b32ed403daad9928f9e11919d4d169100249983f4f8d16c922d2762929",
    "google": "f02be387d1bbf44b23312d704b9156e2e2c8f0ea2b11cb2d99c6d04ad3eb3d17",
}


def _source(path, limit):
    data = _read(path, limit)
    if path != RUNTIME:
        return data
    _require(sha256(data).hexdigest() == "340cd040f16ea92451da5a96c0dd891306ed2869ecc05db7a0c30353bfb81992",
             ERROR)
    text = replace_once(data.decode(), prior.history.VERSION, VERSION)
    # The file count includes SHA256SUMS, whose rows describe the other files only.
    rows = {name: count - 1 for name, count in history.source.intake.COUNTS.items()}
    return replace_once(text, '500 + (meta["edition"] == "google")', f'{rows!r}[meta["edition"]]').encode()


_engine = _private(prior, "d16566300f0ec3cec40d1fbfbb85ae495dc4f114506ec6d41096f536dd2ed7c8")
_engine.history, _engine._read = history, _source
_require(history.release.COMMITS[1][:12] == prior.history.VERSION
         and history.release.COMMITS[2][:12] == VERSION == history.source.intake.RELEASE, ERROR)


def build(media: Path, edition: str, target: str, output: Path) -> dict:
    _require(edition in PYTHON and target in TARGETS, ERROR)
    media, output = _cli_path(media), _cli_path(output)
    _require(output.suffix == ".pyz" and not os.path.lexists(output)
             and output.parent.resolve(strict=True) == output.parent and output.parent.is_dir()
             and not output.is_relative_to(media), LOCATION)
    parent = output.parent.lstat()
    history._inputs(media)
    index = history.inventory(media)
    profile = index["profiles"][edition + "-" + target]
    _require(profile["edition"] == edition and profile["target"] == target
             and profile["source_commit"] == history.release.COMMITS[2]
             and index["release"] == VERSION, ERROR)
    sums = _engine._installer(media, edition, profile)
    _require(sums == SUMS[edition], ERROR)
    raw, pin = _engine._bundle(media, edition, target)
    _require(sha256(raw).hexdigest() == pin == profile["bundle_sha256"], ERROR)
    summary = dict(release=VERSION, edition=edition, target=target,
                   installer_sha256=profile["installer_sha256"], sums_sha256=sums)
    with ZipFile(BytesIO(raw)) as bundle, TemporaryDirectory(dir=output.parent, prefix=".ag-offline-") as tmp:
        selected = _engine._packages(bundle, index, profile)
        stage = Path(tmp) / "offline.pyz"
        digest, size = _engine._assemble(stage, bundle, dict(summary, packages=selected))
        _require(output.parent.resolve(strict=True) == output.parent
                 and os.path.samestat(parent, output.parent.lstat()), LOCATION)
        _engine._publish(stage, output)
    return dict(**summary, sha256=digest, bytes=size, python=profile["python"], npm=profile["npm"],
                production_approved=False, redistribution_approved=False)


_engine.build = build

if __name__ == "__main__":
    _engine.main()
