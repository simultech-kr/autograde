"""Retarget the reviewed offline build check to the school and attachment releases only."""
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

from scripts import build_portal_rehearsal as base
from scripts.build_readiness_update import _archive
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving.receive import _write
from scripts.portal_update import attachment_release as release, rehearsal_inputs as inputs
from scripts.qa_files import _cli_path, _read, _require

NAME = f"Autograde-Build-Check-{release.COMMITS[2][:12]}.pyz"
PRIOR = "9c4a7325f5a5985a5e6acde96479cc5301d7656822aeb5e7e166baf25a62f617"
PIN = "0598a012081f6c330e91f82cb64710e2378e194af6a4784d05361db84c4d0a93"
ERROR = "웹 첨부파일 전송판의 설치 원본, 학교판 의존성 목록과 빌드 연습 도구를 대조하세요."


def profiles(media):
    # The original catalogue verifies all school offline payload IDs and inventories.
    # A new ZIP is eligible only if each CPU's full dependency mapping still matches.
    checked = base.profiles(media)
    school = release.COMMITS[1][:12]
    installers = {k: v for k, v in checked["installers"].items() if v["release"] == school}
    _require(set(installers) == {release.INSTALLERS[ed, 1] for ed in base.WHEELS}, ERROR)
    raw = _read(media / f"Autograde-Components-{school}/inventory.json", 256 << 10)
    _require(sha256(raw).hexdigest() == inputs.INVENTORY, ERROR)
    inventory = json.loads(raw, object_pairs_hook=_unique)
    commit = release.COMMITS[2]
    folder = media / ("Autograde-Portal-Review-" + commit[:12]) / "candidate/portal"
    for edition in base.WHEELS:
        blob = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
        pin = sha256(blob).hexdigest()
        _require(pin == release.INSTALLERS[edition, 2] and pin not in installers, ERROR)
        server = release.ARCHIVES[edition]
        files = inputs.verified_server(BytesIO(blob), edition, server)
        info = json.loads(files["RELEASE.json"], object_pairs_hook=_unique)
        requirements = files[inputs.reference.REQUIREMENTS]
        python, web = inputs.reference._python(requirements), inputs.reference._web(files)
        _require(info["source_commit"] == commit and info["modified"] is False
                 and info["requirements_sha256"] == python["sha256"], ERROR)
        for cpu in base.TARGETS:
            key = edition + "-" + cpu
            profile = inputs._profile(inventory["packages"], inventory["profiles"][key], edition, cpu,
                                      web, python, requirements)
            _require(checked["packages"][key] == profile, ERROR)
        installers[pin] = dict(edition=edition, release=commit[:12], server_sha256=server)
    return dict(checked, installers=installers)


def package(media):
    old = base.package(media)
    _require(sha256(old).hexdigest() == PRIOR, ERROR)
    with ZipFile(BytesIO(old)) as archive:
        files = {key: archive.read(key) for key in archive.namelist()}
    files["verified_catalog.py"] = ("INPUTS = " + repr(profiles(media)) + "\n").encode()
    blob = _archive(files, python=True)
    _require(sha256(blob).hexdigest() == PIN, ERROR)
    return blob


def build(media, output, *, check=False):
    _require(output.name == NAME and output.is_absolute() and output.parent.resolve(strict=True) == output.parent,
             ERROR)
    blob = package(media)
    if not check:
        _require(not os.path.lexists(output), ERROR)
        _write(output, blob)
    _require(_read(output, 1 << 20) == blob, ERROR)
    return dict(tool=NAME, sha256=PIN, bytes=len(blob), installers=4, offline_profiles=6, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(opts.media, opts.output, check=opts.check), sort_keys=True))
    except (OSError, TypeError, KeyError, IndexError, ValueError, RuntimeError):
        parser.error(ERROR)
