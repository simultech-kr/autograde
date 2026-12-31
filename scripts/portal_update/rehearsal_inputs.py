"""Compile a small offline-input catalogue from the reviewed inventory and four installer ZIPs.

Builder only. Check every source as bytes without unpacking or importing the portals.
"""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from scripts.delivery_signature.verify import _unique
from scripts.portal_components import readiness_inventory as reference
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import deadlines_release, interruptions_release as release
from scripts.qa_files import _read, _require

INVENTORY = "cad6cc74c0e26b636e1518a59d40ff2b471a9086613d8d86e4c85afc663c7834"
TARGETS = ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")
WHEELS = {"standard": 12, "google": 20}
ERROR = "학교판과 갱신판의 설치 ZIP, 의존성 지문과 기종별 구성 목록을 대조하세요."


def _npm_path(item, locked):
    # npm content-v2 addresses blobs by the decoded SRI bytes, not by the
    # SHA-256 used to verify each retained dependency independently.
    name = item["path"].removeprefix("node_modules/")
    filename = item["name"].rsplit("/", 1)[-1] + "-" + item["version"] + ".tgz"
    _require(item["member"] == "npm/" + name + "/" + filename
             and not {"", ".", ".."}.intersection(name.split("/"))
             and all(item[k] == locked[k] for k in ("name", "version", "integrity")), ERROR)
    integrity = item["integrity"]
    _require(re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", integrity), ERROR)
    raw = b64decode(integrity[7:], validate=True)
    _require(len(raw) == 64 and b64encode(raw).decode() == integrity[7:], ERROR)
    key = raw.hex()
    return f"npm/_cacache/content-v2/sha512/{key[:2]}/{key[2:4]}/{key[4:]}"


def _profile(items, entry, edition, target, web, python, requirements):
    pins = entry["dependencies"]
    _require(entry["edition"] == edition and entry["target"] == target
             and entry["source_commit"] == release.COMMITS[1]
             and entry["installer_sha256"] == release.INSTALLERS[edition, 1]
             and entry["lock_sha256"] == web["sha256"] and entry["requirements_sha256"] == python["sha256"]
             and entry["python"] == WHEELS[edition] and entry["npm"] == 68
             and len(pins) == len(set(pins)) == 68 + WHEELS[edition], ERROR)
    npm = {row["path"]: row for row in web["packages"]}
    required = {(row["name"], row["version"]) for row in python["requirements"] if row["applicable"]}
    output, wheels, seen = {}, set(), set()
    for pin in pins:
        item = items[pin]
        _require(re.fullmatch("[0-9a-f]{64}", pin) and item["sha256"] == pin, ERROR)
        if item["ecosystem"] == "npm":
            name = _npm_path(item, npm[item["path"]])
            seen.add(item["path"])
        else:
            name = item["member"]
            _require(item["ecosystem"] == "pypi" and name == "wheels/" + item["path"]
                     and re.fullmatch(r"wheels/[a-zA-Z0-9_][a-zA-Z0-9_+.-]*\.whl", name)
                     and ("--hash=sha256:" + pin).encode() in requirements, ERROR)
            wheels.add((item["name"], item["version"]))
        _require(name not in output, ERROR)
        output[name] = pin
    missing = npm.keys() - seen
    _require(wheels == required and len(wheels) == WHEELS[edition] and len(seen) == 68
             and missing == set(entry["optional_not_in_bundle"])
             and all(npm[key]["optional"] for key in missing), ERROR)
    return output


def catalog(media: Path) -> dict:
    """Return only the two editions' reviewed installer identities and six runtime cache maps."""
    previous = release.COMMITS[1][:12]
    raw = _read(media / f"Autograde-Components-{previous}/inventory.json", 256 << 10)
    _require(sha256(raw).hexdigest() == INVENTORY, ERROR)
    inventory = json.loads(raw, object_pairs_hook=_unique)
    profiles = inventory["profiles"]
    _require(inventory["schema"] == "autograde.portal-dependency-review.v1"
             and inventory["release"] == previous and inventory["production_approved"] is False
             and profiles.keys() == {f"{ed}-{target}" for ed in WHEELS for target in TARGETS}, ERROR)
    installers, packages = {}, {}
    for step, original in ((1, deadlines_release), (2, release)):
        commit = release.COMMITS[step]
        folder = media / ("Autograde-Portal-Review-" + commit[:12]) / "candidate/portal"
        for edition in WHEELS:
            archive = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
            pin = sha256(archive).hexdigest()
            _require(pin == release.INSTALLERS[edition, step] and pin not in installers, ERROR)
            server = original.ARCHIVES[edition]
            files = verified_server(BytesIO(archive), edition, server)
            info = json.loads(files["RELEASE.json"], object_pairs_hook=_unique)
            _require(info["source_commit"] == commit and info["modified"] is False, ERROR)
            installers[pin] = dict(edition=edition, release=commit[:12], server_sha256=server)
            requirements = files[reference.REQUIREMENTS]
            python, web = reference._python(requirements), reference._web(files)
            _require(info["requirements_sha256"] == python["sha256"], ERROR)
            for target in TARGETS:
                key = f"{edition}-{target}"
                values = _profile(inventory["packages"], profiles[key], edition, target, web, python, requirements)
                _require(packages.setdefault(key, values) == values, ERROR)
    return dict(installers=installers, packages=packages)
