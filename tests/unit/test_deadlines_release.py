"""Recompute the one-way deadline update pins from the four sealed portal ZIPs."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts import build_portal_candidate
from scripts.deploy import upgrade_compatibility as core
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import deadlines_release as release, operations_history_release as prior


CANDIDATES = {
    1: "d2d3d5ba48976f3e5da6998492efbe04291576ce3902dec3edf6d5e427296c3f",
    2: "5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e",
}


def test_deadline_transition_has_exactly_one_predecessor_and_no_reverse():
    assert release.TRANSITION == "deadlines-3405e7cc80d5-3d1ca87cd4ba"
    assert release.REVERSE is None
    assert release.COMMITS.keys() == CANDIDATES.keys()
    assert release.COMMITS[1] == prior.COMMITS[2]
    assert release.COMMITS[2][:12] == "3d1ca87cd4ba"
    assert release.ARCHIVES.keys() == {"standard", "google"}
    pairs = {(edition, step) for edition in release.ARCHIVES for step in CANDIDATES}
    assert len(release.RELEASES) == len(pairs) and set(release.RELEASES.values()) == pairs
    for pin, (edition, step) in prior.RELEASES.items():
        assert release.RELEASES.get(pin) == ((edition, 1) if step == 2 else None)
    for name in ("INSTALLERS", "PAYLOADS", "EXAMPLES"):
        pins = getattr(release, name)
        assert pins.keys() == pairs
        for edition in release.ARCHIVES:
            assert pins[edition, 1] == getattr(prior, name)[edition, 2]


@pytest.mark.parametrize("step", [1, 2])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_deadline_pins_cover_installer_manifest_server_and_extras(edition, step):
    base = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    media = Path(base or Path(__file__).resolve().parents[3] / "output").resolve()
    revision = release.COMMITS[step]
    folder = media / f"Autograde-Portal-Review-{revision[:12]}" / "candidate"
    if not base and not folder.exists():
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the parent of the two retained portal kits.")
    build_portal_candidate.verify(folder, CANDIDATES[step])
    pair = edition, step
    portal = folder / "portal"
    info = json.loads((portal / "release.json").read_bytes())
    assert info["source_commit"] == revision
    meta = info["editions"][edition]
    raw = (portal / f"Autograde-Portal-{edition}.zip").read_bytes()
    assert sha256(raw).hexdigest() == meta["zip_sha256"] == release.INSTALLERS[pair]
    archive = (prior if step == 1 else release).ARCHIVES[edition]
    assert archive == meta["server_sha256"]
    files = verified_server(BytesIO(raw), edition, archive)
    manifest = files["source/.autograde-source-manifest.json"]
    assert sha256(manifest).hexdigest() == meta["manifest_sha256"]
    selected = json.loads(manifest)
    assert release.RELEASES[core._fingerprint(selected)] == pair
    source = {name[7:]: sha256(data).hexdigest() for name, data in files.items()
              if name.startswith("source/") and name != "source/.autograde-source-manifest.json"}
    assert selected.items() <= source.items()
    extras = {name: value for name, value in source.items() if name not in selected}
    assert core._fingerprint(extras) == release.EXAMPLES[pair]
    with TemporaryDirectory() as work:
        root = prepare(files, Path(work).resolve() / "kit").parent / "source"
        payload = core._inspect(root)
        assert core._fingerprint(payload) == release.PAYLOADS[pair]
        for module in ("student_deadlines", "instructor_student_deadlines"):
            assert (f"autograde/{module}.py" in payload) is (step == 2)
