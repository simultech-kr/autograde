"""Assemble a single verified cache for a fresh school installation of 81c570880dc0.

The supplier reuses only the reviewed dependency records and package bytes.
No earlier portal, receipt, installed tree or supplier signing key is needed.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_offline as prior, build_service_lab_tools as lab
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.delivery_signature.verify import _unique
from scripts.portal_components import disclosure
from scripts.portal_update import attachment_release as release, rehearsal_inputs as inputs
from scripts.qa_files import _cli_path, _read, _require

VERSION = lab.RELEASE
ERROR, LOCATION = prior.ERROR, prior.LOCATION
PYTHON, TARGETS, RUNTIME = prior.PYTHON, prior.TARGETS, prior.RUNTIME
SUMS = {
    "standard": "230379be8120e520110dd5f08156c9f9e8ad950ec6ed855ec2b6168fe9ea3a18",
    "google": "9a98825d10abea8df55a14c87ae5f99e5fe2469ad879f1654b7af9e9d3385eff",
}
PROFILES = ROOT / "docs/testing/assets/grade228/offline/profiles.json"
PROFILES_PIN = "d4a66e4de88e75fea79ae62e858eeb2e7de14684b2998345e06d7eddf7567985"


def profiles() -> dict:
    """Only issue the six byte-for-byte reproducible installation caches."""
    raw = _read(PROFILES, 32 << 10)
    _require(sha256(raw).hexdigest() == PROFILES_PIN, ERROR)
    trial = json.loads(raw, object_pairs_hook=_unique)
    rows = trial["profiles"]
    _require(trial["release"] == VERSION and trial["builds"] == trial["verified"] == 12
             and trial["help_checks"] == 6
             and trial["passed"] is trial["temporary_removed"] is True
             and trial["production_approved"] is trial["service_started"] is False
             and trial["live_installations"] == 0 and rows.keys() == lab.BOM_PINS.keys(), ERROR)
    for key, row in rows.items():
        edition, target = row["edition"], row["target"]
        _require(edition in PYTHON and target in TARGETS and key == f"{edition}-{target}"
                 and row["release"] == VERSION and row["installer_sha256"] == release.INSTALLERS[edition, 2]
                 and row["sums_sha256"] == SUMS[edition] and row["bom_sha256"] == lab.BOM_PINS[key]
                 and row["npm"] == 68 and row["python"] == PYTHON[edition]
                 and row["production_approved"] is row["redistribution_approved"] is False, ERROR)
    return rows


def _source(path, limit):
    data = _read(path, limit)
    if path != RUNTIME:
        return data
    _require(sha256(data).hexdigest() == "340cd040f16ea92451da5a96c0dd891306ed2869ecc05db7a0c30353bfb81992",
             ERROR)
    text = replace_once(data.decode(), prior.history.VERSION, VERSION)
    rows = {name: count - 1 for name, count in lab.SOURCE_COUNTS.items()}
    return replace_once(text, '500 + (meta["edition"] == "google")', f'{rows!r}[meta["edition"]]').encode()


_engine = _private(prior, "d16566300f0ec3cec40d1fbfbb85ae495dc4f114506ec6d41096f536dd2ed7c8")
_engine._read = _source


def _selection(media, edition, target):
    """Bind a single target to its current installer, embedded notices and dependency BOM."""
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and VERSION == release.COMMITS[2][:12] and PYTHON == inputs.WHEELS, ERROR)
    index = lab.school.sources.inventory(media)
    key = f"{edition}-{target}"
    old = index["profiles"][key]
    inv, files = lab._source(media, edition)
    sums = files["SHA256SUMS"]
    _require(inv["source_commit"] == release.COMMITS[2] and inv["vendor"] == index["vendor"]
             and inv["lab"] == index["lab"] and len(sums.splitlines()) + 1 == lab.SOURCE_COUNTS[edition]
             and sha256(sums).hexdigest() == SUMS[edition], ERROR)
    inputs._profile(index["packages"], old, edition, target, inv["web"], inv["python"],
                    files[inputs.reference.REQUIREMENTS])
    dependencies = [index["packages"][pin] for pin in old["dependencies"]]
    notices = disclosure.embedded(files, inv, {})
    profile, bom = disclosure.profile(inv, target, dependencies, old["bundle_sha256"], notices)
    _require(sha256(lab.school.base.encode(bom)).hexdigest() == lab.BOM_PINS[key]
             and profile["installer_sha256"] == release.INSTALLERS[edition, 2], ERROR)
    return index["packages"], profile


def _produce(media: Path, edition: str, target: str, output: Path, expected: dict | None) -> dict:
    _require(edition in PYTHON and target in TARGETS, ERROR)
    media, output = _cli_path(media), _cli_path(output)
    _require(output.suffix == ".pyz" and not os.path.lexists(output)
             and output.parent.resolve(strict=True) == output.parent and output.parent.is_dir()
             and not output.is_relative_to(media), LOCATION)
    parent = output.parent.lstat()
    packages, profile = _selection(media, edition, target)
    raw, pin = _engine._bundle(media, edition, target)
    _require(sha256(raw).hexdigest() == pin == profile["bundle_sha256"], ERROR)
    summary = dict(release=VERSION, edition=edition, target=target,
                   installer_sha256=profile["installer_sha256"], sums_sha256=SUMS[edition])
    with ZipFile(BytesIO(raw)) as bundle, TemporaryDirectory(dir=output.parent, prefix=".ag-offline-") as tmp:
        selected = _engine._packages(bundle, {"packages": packages}, profile)
        stage = Path(tmp) / "offline.pyz"
        digest, size = _engine._assemble(stage, bundle, dict(summary, packages=selected))
        result = dict(**summary, sha256=digest, bytes=size, python=profile["python"], npm=profile["npm"],
                      bom_sha256=lab.BOM_PINS[f"{edition}-{target}"],
                      production_approved=False, redistribution_approved=False)
        _require(expected is None or result == expected, ERROR)
        _require(output.parent.resolve(strict=True) == output.parent
                 and os.path.samestat(parent, output.parent.lstat()), LOCATION)
        _engine._publish(stage, output)
    return result


def build(media: Path, edition: str, target: str, output: Path) -> dict:
    _require(edition in PYTHON and target in TARGETS, ERROR)
    return _produce(media, edition, target, output, profiles()[f"{edition}-{target}"])


_engine.build = build

if __name__ == "__main__":
    _engine.main()
