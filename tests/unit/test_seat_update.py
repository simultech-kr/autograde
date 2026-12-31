"""Exercise the seat updater's actual policy with both issued installation pairs.

Only temporary copies of the reviewed media are unpacked. No installation,
student database, network service or dependency download is needed.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution server maintenance uses POSIX locks", allow_module_level=True)

from scripts import build_portal_candidate as candidate, build_progress_update as builder
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import seat_release as release
from test_fast_update_recovery import _load
from test_progress_update import Distribution


CANDIDATES = {
    1: ("f4ae05bfd427", "41d6efb9b4b940ba96ee3b624b89915dbcd47873c6dc668583fb960745469b0c"),
    2: ("2dd0e0b5835f", "d39013b8ce3e8c3516ec9763e58627b0dd543c3d89723f9350e3c6f4cd1abbb4"),
}
MANIFEST = ".autograde-source-manifest.json"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
PROXY = "config/nginx-autograde-portal.conf.example"
CHANGED = {
    PROXY, WHEEL, "src/autograde/platform_http.py", "src/autograde/platform_portal.py",
    "src/autograde/student_browser.py", "src/autograde/student_membership_api.py",
    "src/autograde/student_registration_web.py", "web/src/features/student/StudentPortal.tsx",
    "web/src/features/student/useStudentListHistory.ts", "web/tests/student-continuity.test.ts",
    "web/tests/student-course-login.test.ts",
}


def _digest(raw):
    return sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def issued():
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", builder.ROOT.parent / "output")).resolve()
    kits = {v: media / f"Autograde-Portal-Review-{label}" / "candidate"
            for v, (label, _) in CANDIDATES.items()}
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not any(p.exists() for p in kits.values()):
        pytest.skip("Supply the two reviewed candidate directories to exercise the actual media")
    with TemporaryDirectory() as scratch:
        roots = {}
        for version, kit in kits.items():
            candidate.verify(kit, CANDIDATES[version][1])
            meta = json.loads((kit / "portal/release.json").read_bytes())
            assert meta["source_commit"] == release.COMMITS[version]
            assert meta["trial"] is True and meta["modified"] is meta["production_approved"] is False
            for edition in candidate.EDITIONS:
                key = edition, version
                info = meta["editions"][edition]
                raw = (kit / "portal" / info["file"]).read_bytes()
                assert _digest(raw) == info["zip_sha256"] == release.INSTALLERS[key]
                if version == 2:
                    assert info["server_sha256"] == release.ARCHIVES[edition]
                files = verified_server(BytesIO(raw), edition, info["server_sha256"])
                out = Path(scratch).resolve() / f"{edition}-{version}"
                root = prepare(files, out).parent / "source"
                assert _digest((root / MANIFEST).read_bytes()) == info["manifest_sha256"]
                assert _digest((root / WHEEL).read_bytes()) == info["wheel_sha256"]
                roots[key] = root
        yield roots


@pytest.fixture
def policy(tmp_path, monkeypatch):
    # Load the actual generated modules, without the synthetic policy or
    # switcher substitutions used by the interruption harness.
    kit = tmp_path.resolve() / "kit"
    Distribution(release).install_tool(kit)
    _, _, checked = _load(kit, monkeypatch)
    return checked


def test_packaged_policy_and_release_are_reproducible():
    engine = builder.SnapshotEngine(release, None, 1, 2)
    assert engine.labels == tuple(label for label, _ in CANDIDATES.values())
    raw = builder.package(release)
    assert builder.package(release) == raw
    with ZipFile(BytesIO(raw)) as bundle:
        assert bundle.read("progress_release.py") == Path(release.__file__).read_bytes()
        for name, code in engine.engine().items():
            assert bundle.read("engine/" + name) == code.encode()
        assert b"2dd0e0b5835f" in bundle.read("__main__.py")


@pytest.mark.parametrize("edition", candidate.EDITIONS)
def test_only_reviewed_delta_including_wheel_and_proxy(policy, issued, edition):
    manifests = []
    for version in (1, 2):
        key = edition, version
        root = issued[key]
        manifest = json.loads((root / MANIFEST).read_bytes())
        assert len(manifest) == 477
        pin = policy.core._fingerprint(manifest)
        assert release.RELEASES[pin] == key
        assert policy._review(root, installed=False) == (key, pin, release.PAYLOADS[key])
        with ZipFile(root / WHEEL) as wheel:
            expected = {name.removeprefix("src/"): digest for name, digest in manifest.items()
                        if name.startswith("src/autograde/")}
            assert len(wheel.namelist()) == len(set(wheel.namelist()))
            actual = {name: _digest(wheel.read(name)) for name in wheel.namelist()
                      if name.startswith("autograde/")}
            assert actual == expected
        manifests.append(manifest)
    prior, latest = manifests
    assert prior.keys() == latest.keys()
    assert {name for name in prior if prior[name] != latest[name]} == CHANGED


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
@pytest.mark.parametrize("action", ["upgrade-plan", "upgrade", "rollback-plan", "rollback"])
def test_only_same_edition_and_direction_allowed(policy, issued, edition, other, action):
    undo = action.startswith("rollback")
    first, last = (2, 1) if undo else (1, 2)
    current, target = issued[edition, first], issued[edition, last]
    check = policy.check_compatibility
    report = check(current, target, action)
    assert report["reviewed_transition"] == (release.REVERSE if undo else release.TRANSITION)
    assert report["edition"] == edition and report["rollback_supported"] is (not undo)
    assert report["source_platform_schema"] == report["platform_schema"] == 28
    assert report["migration_required"] is False and report["proxy_policy"] == "manual-review-required"
    assert report["storage_sha256"] == release.PAYLOADS[edition, first]
    assert report["target_sha256"] == release.PAYLOADS[edition, last]
    assert release.RELEASES[report["source_manifest_sha256"]] == (edition, first)
    assert release.RELEASES[report["target_manifest_sha256"]] == (edition, last)
    if not undo:
        assert "reviewed_transition" not in check(target, target, action)
    for rejected in ((current, issued[other, last]), (target, current), (current, current)):
        with pytest.raises(ValueError):
            check(*rejected, action)


@pytest.mark.parametrize("version,component", [
    (1, "src/autograde/student_browser.py"), (2, WHEEL), (2, MANIFEST),
    (2, PROXY), (2, "web/src/features/student/StudentPortal.tsx"),
    (1, "release/server-requirements.txt"),
])
def test_changed_components_block_both_directions(policy, issued, version, component):
    # The module fixture contains only private scratch copies, never an
    # installation or the reviewer's original archive.
    path = issued["google", version] / component
    previous = path.read_bytes()
    try:
        path.write_bytes(previous + b"changed")
        for action, start in (("upgrade-plan", 1), ("rollback-plan", 2)):
            with pytest.raises(ValueError):
                policy.check_compatibility(issued["google", start], issued["google", 3 - start], action)
    finally:
        path.write_bytes(previous)
