"""Installer seals, input inventories and executable field checks for the serviced school release."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Building the field kit needs a POSIX host", allow_module_level=True)

from scripts import build_service_lab_tools as kit
from scripts.portal_update import attachment_release as release
from test_classroom_accept_seat import encode, room


@pytest.fixture(scope="module")
def media():
    configured = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(configured or kit.reader.ROOT.parent / "output").resolve()
    if not configured and not (path / ("Autograde-Portal-Review-" + kit.RELEASE)).exists():
        pytest.skip("Supply both reviewed releases")
    return path


@pytest.fixture(scope="module")
def generated(media):
    lab, seat = kit.tools(media)
    return lab, seat, kit.input_boms(media)


def _hash(raw):
    return sha256(raw).hexdigest()


def _fields(archive):
    with ZipFile(BytesIO(archive)) as source:
        return {name: source.read(name) for name in source.namelist()}


def test_only_the_lab_and_seat_release_tables_advance(media, generated):
    current_lab, current_seat, _ = generated
    assert kit.RELEASE == "81c570880dc0"
    assert kit.previous.RELEASE == kit.school.VERSION == "3d1ca87cd4ba"
    old_lab, old_seat = kit.previous.tools(kit.reader._inspector(media))
    assert _hash(old_lab) == kit.OLD_LAB and _hash(old_seat) == kit.OLD_SEAT
    assert _hash(current_lab) == "ad1dc8429ff53a4abc21ac06e8ae1533dd44f70c857de411a5178baacc024acb"
    assert _hash(current_seat) == "5e6b8d15e8832b30674b167d5692fd7cfa790d96776177e38181084fb9fa622e"
    for old, current, driver, changes in (
            (old_lab, current_lab, "server", {"selections.py", "current_site.py", "scripts/installed_pack/cli.py"}),
            (old_seat, current_seat, "seat", set())):
        before, after = _fields(old), _fields(current)
        entry = f"scripts/classroom_accept/{driver}.py"
        assert before.keys() == after.keys()
        assert {k for k in before if before[k] != after[k]} == changes | {entry}
        assert after[entry] == before[entry].replace(kit.previous.RELEASE.encode(), kit.RELEASE.encode())
    assert b"selections.py" not in current_seat and b"current_site.py" not in current_seat


@pytest.mark.parametrize("edition", ("standard", "google"))
def test_actual_zip_and_spaced_and_compact_manifest_identity(media, generated, edition):
    site = _fields(generated[0])["current_site.py"]
    inv, files = kit._source(media, edition)
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    pin = _hash(json.dumps(manifest, sort_keys=True).encode())
    compact = _hash(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode())
    assert len(manifest) == 491 and len(files) == kit.SOURCE_COUNTS[edition]
    assert pin == kit.MANIFESTS[edition] and pin.encode() in site
    assert release.RELEASES[compact] == (edition, 2) and compact.encode() in site
    assert inv["source_commit"] == release.COMMITS[2]
    assert kit.previous.MANIFESTS[edition].encode() not in site
    assert kit._sealed(edition, 1).encode() not in site


@pytest.mark.parametrize("key", sorted(kit.BOM_PINS))
def test_all_profiles_link_new_wheel_and_release_to_exact_installed_check(media, generated, key):
    lab, _, boms = generated
    assert len(boms) == len(kit.BOM_PINS) == 6
    old, _ = kit.previous.tools(kit.reader._inspector(media))

    def selection(blob):
        # Parse the literal at the pinned format boundary, without executing it.
        import ast
        literal = ast.parse(_fields(blob)["selections.py"]).body[1].value.args[0]
        return json.loads(ast.literal_eval(literal))[key]

    before, selected = selection(old), selection(lab)
    edition, target = key.split("-", 1)
    assert selected["edition"] == edition and selected["target"] == target
    assert _hash(boms[key]) == kit.BOM_PINS[key] == selected["reference"] != before["reference"]
    assert selected["installer"] == release.INSTALLERS[edition, 2] != before["installer"]
    assert selected == dict(before, installer=selected["installer"], reference=selected["reference"])
    bom = json.loads(boms[key])
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.6"
    root = bom["metadata"]["component"]
    assert root["hashes"][0]["content"] == selected["installer"]
    assert root["version"] == kit.RELEASE and bom["compositions"][0]["aggregate"] == "incomplete"
    items = {row["bom-ref"]: row for row in bom["components"]}
    assert items["wheel"]["hashes"][0]["content"] == "85390f04dbf499de78f29983321b7d255648f7416e5e9ebc1f02ad18e13f39ed"
    references = items["reference-inputs"]["components"]
    assert len(references) == (80 if edition == "standard" else 88)
    assert len(selected["npm"]) == 68 and len(selected["python"]) == len(references) - 68
    spec = kit.school.sources.inventory(media)["profiles"][key]
    assert [c["hashes"][0]["content"] for c in references] == spec["dependencies"]


@pytest.mark.parametrize("fault", ["school", "edition", "damaged", "baseline", "pin", "manifest", "compact", "bom"])
def test_refuse_changed_material_before_returning_tools(media, monkeypatch, fault):
    read = kit._read

    def wrong(path, limit):
        if path.name == "Autograde-Portal-standard.zip":
            if fault == "school":
                path = Path(str(path).replace(kit.RELEASE, kit.previous.RELEASE))
            elif fault == "edition":
                path = path.with_name("Autograde-Portal-google.zip")
            elif fault == "damaged":
                return read(path, limit)[:-1]
        elif path.name == "baseline.json" and fault == "baseline":
            return b"{}"
        return read(path, limit)

    monkeypatch.setattr(kit, "_read", wrong)
    if fault == "manifest":
        monkeypatch.setitem(kit.MANIFESTS, "standard", kit.previous.MANIFESTS["standard"])
    if fault == "compact":
        monkeypatch.setattr(kit, "_sealed", lambda *_: "a" * 64)
    if fault == "bom":
        monkeypatch.setitem(kit.BOM_PINS, "standard-macos-arm64", kit.BOM_PINS["standard-ubuntu-arm64"])
    if fault == "pin":
        monkeypatch.setattr(kit, "OLD_LAB", "9" * 64)
    with pytest.raises(ValueError):
        kit.tools(media)


@pytest.mark.parametrize(("version", "edition", "expected"), [
    ("3d1ca87cd4ba", "standard", "release"),
    ("3d1ca87cd4ba", "google", "release"),
    ("81c570880dc0", "google", "edition"),
    ("81c570880dc0", "standard", "source"),
])
def test_packaged_reader_requires_correct_release_edition_and_source(media, tmp_path, generated,
                                                                  version, edition, expected):
    work = tmp_path.resolve()
    binary = work / "lab" / "Lab.pyz"
    binary.parent.mkdir()
    binary.write_bytes(generated[0])
    root = work / "server"
    (root / "run").mkdir(parents=True)
    root.chmod(0o700)
    (root / "source").mkdir()
    source = media / f"Autograde-Portal-Review-{version}/candidate/portal/Autograde-Portal-{edition}.zip"
    revision = 2 if version == kit.RELEASE else 1
    payload = source.read_bytes()
    assert _hash(payload) == release.INSTALLERS[edition, revision]
    seals = release if revision == 2 else kit.school.release
    files = kit._REFERENCE.verified_server(BytesIO(payload), edition, seals.ARCHIVES[edition])
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    digest = _hash(json.dumps(manifest, sort_keys=True).encode())
    (root / "source/.autograde-source-manifest.json").write_bytes(encode(manifest))
    (root / "installation.json").write_bytes(encode(dict(status="installed", source_manifest=manifest,
                                                         release_id="synthetic-" + digest[:16])))
    target = "macos-arm64" if sys.platform == "darwin" else "ubuntu-amd64"
    (root / "deployment.json").write_bytes(encode(dict(
        schema="autograde.deployment.v1", deployment="institution", platform=target.split("-")[0],
        install_dir=str(root), http_server="uvicorn-asgi", instructor_assignment_languages="python",
        installation_id="synthetic")))
    # Exercise packaged readers directly, never probe a real address.
    result = subprocess.run([sys.executable, "-ISB", "-c",
                             "import sys,pathlib;sys.path.insert(0,sys.argv[1]);"
                             "import current_site;print(current_site._inspect(pathlib.Path(sys.argv[2]),'standard'))",
                             binary, root], check=True, capture_output=True)
    # Even the correct current manifest cannot pass without real source files.
    assert result.stdout == (expected + "\n").encode() and not result.stderr
    assert not list(work.rglob("room.json"))


@pytest.mark.parametrize(("seconds", "valid"), [(-61, False), (-60, True), (899, True), (900, False)])
def test_packaged_seat_request_window(tmp_path, generated, seconds, valid):
    binary = tmp_path / "Seat.pyz"
    binary.write_bytes(generated[1])
    payload = encode(room(release=kit.RELEASE))
    path = tmp_path / "room.json"
    path.write_bytes(payload)
    check = """
import sys
from datetime import datetime, UTC, timedelta
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from scripts.classroom_accept import seat
seat._now=lambda:datetime(2026,12,31,1,tzinfo=UTC)+timedelta(seconds=int(sys.argv[4]))
try:
    print(seat._load(Path(sys.argv[2]),sys.argv[3])["release"])
except TimeoutError:
    print("expired")
"""
    result = subprocess.run([sys.executable, "-ISB", "-c", check, binary, path, _hash(payload), str(seconds)],
                            check=True, capture_output=True, text=True)
    assert result.stdout.strip() == (kit.RELEASE if valid else "expired")
    assert not result.stderr
