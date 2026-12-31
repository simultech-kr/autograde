"""Verify both offline portal candidates and their exact, previously reviewed change set."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from subprocess import SubprocessError
import sys
from tarfile import TarError
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

import check_portal_packages as packages
from scripts import check_portal_snapshot as snapshot
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

REVISION = "3405e7cc80d5485c347894d03bca3aae916bf6f3"
PIN = "d2d3d5ba48976f3e5da6998492efbe04291576ce3902dec3edf6d5e427296c3f"
PROFILE = snapshot.Snapshot(REVISION, PIN, 484, "8c9dba771699a9d2999fb8445b706fc120205e559d7b8a9a4acc9225f2360a1c")
PREVIOUS = snapshot.Snapshot(
    "e0d6c0c18db4c14b065286a0d9cf7e67683846bb",
    "8ace802cfd512ea53d153d081f3be16247d383f07d5c834dafd883bf7a792b2e",
    482, "f7cc45a93d940169aa0efc1d6167f8109d8794242ca7619fd5acb566c231c61a")
ASSETS = ROOT / "docs/testing/assets"
SOURCES = {
    "grade184": "deb2946195168e73d43bd1bf5cb213ca09474d16ac2fbb9a69bee68aba75f73a",
    "grade186": "25c22257c5a0382c4e8523450aa7a644b1dda618e9b12a35df1f32b489926830",
}
WHEEL = "1706326ce9681e19bb707ce4efa5ffbd2182e8bf400a78a4342f056f8eed1c80"
HISTORY = {
    "standard": "716052927eed95786bf191daf30d695bfc9454bc34279995bdb0906ccbce1e6f",
    "google": "f1444d799d2123b4b54e9eb04002710c41ee475a58d39240e54604260221147f",
}
BUILD = {"docs/operations/institution-operations.md", "scripts/build_python_institution.py"}
REPORTS = {f"src/autograde/{name}.py" for name in ("instructor_reports", "lab_reports", "platform_http")}
OPERATIONS = {f"src/autograde/{name}.py" for name in (
    "instructor_design", "operations", "operations_live_browser", "operations_portal", "operations_readiness",
    "operations_readiness_browser", "operations_readiness_view", "operations_support", "operations_web", "platform_events")}
ADDED = {"src/autograde/operations_history.py", "src/autograde/operations_reasons.py"}
ERROR = "수업 준비 점검판과 운영 이력 검토판의 원본, 설치 ZIP과 검증 기록을 확인하세요."
DELTA = "검토한 보고서·운영 이력 변경 15개와 추가 2개가 일치하지 않습니다."
CURRENT = "현재 설치·빌드 입력이 보관한 운영 이력 검토판과 다릅니다."


def _read_proof(path, pin):
    body = _read(path, 512 << 10)
    _require(sha256(body).hexdigest() == pin, ERROR)
    return body


def _reviewed():
    """The source lists are immutable evidence, not pointers to the current checkout."""
    selected = {}
    for grade, paths in (("grade184", REPORTS), ("grade186", BUILD | OPERATIONS | ADDED)):
        text = _read_proof(ASSETS / grade / "source.sha256", SOURCES[grade]).decode()
        rows = {name: pin for pin, name in (line.split("  ", 1) for line in text.splitlines())}
        _require(paths <= rows.keys(), DELTA)
        selected.update((name, rows[name]) for name in paths)
    return selected


def _delta(previous, updated):
    reviewed = _reviewed()
    for group, changes, additions in (("build", BUILD, set()), ("installation", REPORTS | OPERATIONS, ADDED)):
        old, new = previous[group], updated[group]
        _require(new.keys() == old.keys() | additions and additions.isdisjoint(old)
                 and {name for name, value in old.items() if new[name] != value} == changes
                 and all(new[name] == reviewed[name] for name in changes | additions), DELTA)
    return sorted(BUILD | REPORTS | OPERATIONS), sorted(ADDED)


def _source(root, profile, pin):
    files = snapshot._pinned(root, "source", {"source.json": 8192, "inputs.json": 2 << 20,
                                              "server.bundle": 80 << 20}, pin)
    data = json.loads(files["inputs.json"], object_pairs_hook=_unique)
    inputs = data["inputs"]
    _require(set(inputs) == {"build", "installation"} and len(inputs["build"]) == 19
             and len(inputs["installation"]) == profile.installation_files
             and inputs["build"].keys().isdisjoint(inputs["installation"]), ERROR)
    expected = {**inputs["build"], **inputs["installation"]}
    for name in expected:
        snapshot.history._validate_name(name)
    fingerprint = sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    counts = dict(installation_files=profile.installation_files, build_files=19, inputs_sha256=fingerprint)
    info = dict(counts, source_commit=profile.revision, synthetic_snapshot=True, production_approved=False,
                bundle_sha256=sha256(files["server.bundle"]).hexdigest())
    _require(fingerprint == profile.inputs_sha256 and snapshot.candidate._json(info) == files["source.json"]
             and snapshot.candidate._json(dict(counts, inputs=inputs)) == files["inputs.json"], ERROR)
    snapshot._inspect(files["server.bundle"], profile.revision, fingerprint, expected)
    return data


def _installer(raw, edition, row, revision, inputs):
    _require(row["file"] == f"Autograde-Portal-{edition}.zip" and sha256(raw).hexdigest() == row["zip_sha256"], ERROR)
    files = packages.verified_server(BytesIO(raw), edition, row["server_sha256"])
    info = json.loads(files["RELEASE.json"], object_pairs_hook=_unique)
    name = "source/.autograde-source-manifest.json"
    manifest = json.loads(files[name], object_pairs_hook=_unique)
    entries = {k[7:]: sha256(v).hexdigest() for k, v in files.items() if k.startswith("source/") and k != name}
    # The installer attaches edition-specific guides and synthetic profiles
    # after writing the server manifest. Both remain pinned by the archive.
    extra = {path for path in inputs["build"] if path.startswith(("docs/operations/", "config/deployment/"))}
    if edition == "standard":
        extra.remove("docs/operations/google-classroom.md")
    _require(entries.keys() - manifest.keys() == extra and not (manifest.keys() & extra), ERROR)
    result = packages.compare(files, inputs["installation"])
    _require(info["source_commit"] == revision and info["modified"] is False
             and info["manifest_sha256"] == row["manifest_sha256"] == sha256(files[name]).hexdigest()
             and manifest.items() <= entries.items() and len(manifest) == info["source_files"]
             and info["wheel_sha256"] == row["wheel_sha256"] == result["wheel_sha256"], ERROR)
    return dict(result, zip_sha256=row["zip_sha256"], manifest_sha256=row["manifest_sha256"])


def _candidate(media, profile):
    root = media / ("Autograde-Portal-Review-" + profile.revision[:12]) / "candidate"
    pins = snapshot.candidate.verify(root, profile.candidate)
    data = _source(root, profile, pins["source"])
    sizes = {f"Autograde-Portal-{name}.zip": 34 << 20 for name in packages.EDITIONS}
    files = snapshot._pinned(root, "portal", {**sizes, "release.json": 8192}, pins["portal"])
    meta = json.loads(files["release.json"], object_pairs_hook=_unique)
    _require(meta["source_commit"] == profile.revision and meta["trial"] is True and meta["modified"] is False
             and meta["production_approved"] is False and meta["editions"].keys() == set(packages.EDITIONS), ERROR)
    editions = {name: _installer(files[f"Autograde-Portal-{name}.zip"], name, meta["editions"][name],
                                 profile.revision, data["inputs"]) for name in packages.EDITIONS}
    _require(len({row["wheel_sha256"] for row in editions.values()}) == 1, ERROR)
    proof = dict(passed=True, production_approved=False, inputs_sha256=profile.inputs_sha256,
                 source_commit=profile.revision, candidate_sha256=profile.candidate,
                 installers={k: row["zip_sha256"] for k, row in editions.items()})
    _require(_read(root.parent / "verified.json", 8192) == snapshot.candidate._json(proof)
             and _read(root.parent / "summary.json", 8192) == snapshot.candidate._json(dict(proof, scratch_removed=True))
             and snapshot.candidate.verify(root, profile.candidate) == pins, ERROR)
    return root, data, editions


def _tested(edition, wheel):
    past = json.loads(_read_proof(ASSETS / "grade186" / (edition + ".json"), HISTORY[edition]),
                      object_pairs_hook=_unique)
    _require(wheel == WHEEL == past["wheel_sha256"] and past["check"] == edition
             and past["passed"] is past["history_verified"] is past["render_verified"] is past["trial"] is True
             and past["production_approved"] is False, ERROR)


def checked(media: Path, *, current=False) -> tuple[Path, dict]:
    """Read the two retained pairs. Opt in separately to comparing the selected development inputs."""
    _require(type(current) is bool, ERROR)
    _, old, _ = _candidate(media, PREVIOUS)
    root, data, editions = _candidate(media, PROFILE)
    changed, added = _delta(old["inputs"], data["inputs"])
    for edition, row in editions.items():
        _tested(edition, row["wheel_sha256"])
    if current:
        _require(snapshot.source.inspect(ROOT)[0] == data, CURRENT)
    return root, dict(passed=True, production_approved=False, installed_now=False, current_checked=current,
                      source_commit=REVISION, inputs_sha256=PROFILE.inputs_sha256, candidate_sha256=PIN,
                      previous=PREVIOUS.revision, editions=editions, changed=changed, added=added)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--current", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(snapshot.candidate._json(checked(args.media, current=args.current)[1]))
    except (OSError, ValueError, KeyError, RuntimeError, SubprocessError, BadZipFile, TarError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else ERROR)
