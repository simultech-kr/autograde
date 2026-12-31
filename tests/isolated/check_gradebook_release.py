"""Verify the gradebook candidate, including the source bundle and both wheels, without installing it."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_portal_packages as packages
from scripts import check_portal_snapshot as snapshot
from scripts.delivery_signature.verify import _unique
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read, _require


PROFILE = snapshot.Snapshot(
    revision="abc69d6ee0b92e5c6286e43446443b5d100e0632",
    candidate="08de10c0aa15965f1fcb8092a6f759c74c8388e0c5c91cfe898ac84d922bfffb",
    installation_files=482,
    inputs_sha256="52007d50a9f0581bcf02cf6d375cba5c1ef5afa883cd4c745a23114c29752f22",
)
EDITIONS = ("standard", "google")
CHANGED = {f"src/autograde/{name}.py" for name in ("course_gradebook", "gradebook_excel", "instructor_gradebook")}
ERROR = "성적표 검토판의 설치 파일과 소스 묶음을 확인하세요."


def location(media, profile=PROFILE):
    return media / ("Autograde-Portal-Review-" + profile.revision[:12]) / "candidate"


def _delta(old, new):
    left, right = old["installation"], new["installation"]
    _require(old["build"] == new["build"] and left.keys() == right.keys()
             and {name for name, value in left.items() if value != right[name]} == CHANGED, ERROR)
    return sorted(CHANGED)


def check(media):
    previous = location(media, snapshot.REVIEW)
    snapshot.check(previous, snapshot.REVIEW.revision[:12])
    original = json.loads(_read(previous / "source/inputs.json", 2 << 20), object_pairs_hook=_unique)
    root = location(media)
    pins = snapshot.candidate.verify(root, PROFILE.candidate)
    raw = snapshot._pinned(root, "source", {"server.bundle": 80 << 20, "inputs.json": 2 << 20,
                                           "source.json": 8192}, pins["source"])
    inputs = json.loads(raw["inputs.json"], object_pairs_hook=_unique)["inputs"]
    changes = _delta(original["inputs"], inputs)
    pin = sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(pin == PROFILE.inputs_sha256 and len(inputs["installation"]) == PROFILE.installation_files
             and len(inputs["build"]) == 19 and set(inputs) == {"installation", "build"}, ERROR)
    expected = dict(inputs["build"], **inputs["installation"])
    _require(len(expected) == PROFILE.installation_files + 19, ERROR)
    for name in expected:
        snapshot.history._validate_name(name)
    size = snapshot._inspect(raw["server.bundle"], PROFILE.revision, pin, expected)
    info = json.loads(snapshot._pinned(root, "portal", {"release.json": 8192}, pins["portal"])["release.json"],
                      object_pairs_hook=_unique)
    _require(info["source_commit"] == PROFILE.revision and info["production_approved"] is False
             and info["trial"] is True and info["modified"] is False and set(info["editions"]) == set(EDITIONS), ERROR)
    results = {}
    for name in EDITIONS:
        metadata = info["editions"][name]
        filename = "Autograde-Portal-" + name + ".zip"
        payload = _read(root / "portal" / filename, 34 << 20)
        _require(metadata["file"] == filename and metadata["zip_sha256"] == sha256(payload).hexdigest(), ERROR)
        files = verified_server(BytesIO(payload), name, metadata["server_sha256"])
        data = packages.compare(files, inputs["installation"])
        _require(data["wheel_sha256"] == metadata["wheel_sha256"] and
                 sha256(files["source/.autograde-source-manifest.json"]).hexdigest() == metadata["manifest_sha256"], ERROR)
        results[name] = dict(data, installer_sha256=metadata["zip_sha256"], files=len(files))
    _require(snapshot.candidate.verify(root, PROFILE.candidate) == pins, ERROR)
    return dict(passed=True, production_approved=False, installed_now=False, source_commit=PROFILE.revision,
                inputs_sha256=pin, candidate_sha256=PROFILE.candidate, source_bytes=size, previous=snapshot.REVIEW.revision,
                changed=changes, editions=results)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(parser.parse_args().media), sort_keys=True, indent=2))
