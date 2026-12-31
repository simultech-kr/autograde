"""Bind the offline updater to real student-connection media and the first-admin guard."""
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX institution maintenance", allow_module_level=True)

from scripts import build_connection_update as kit
from scripts import check_portal_snapshot as snapshot
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import connection_release as release
from test_fast_update_recovery import _load
from test_progress_update import Distribution


@pytest.fixture(scope="module")
def issued():
    base = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    media = Path(base or kit.builder.ROOT.parent / "output").resolve()
    roots = {}
    with TemporaryDirectory() as tmp:
        for version in (1, 2):
            label = release.COMMITS[version][:12]
            folder = media / ("Autograde-Portal-Review-" + label) / "candidate"
            if not base and not folder.exists() and version == 1:
                pytest.skip("Supply both archived institution kits")
            assert snapshot.check(folder, release=label)["source_commit"] == release.COMMITS[version]
            rows = json.loads((folder / "portal/release.json").read_bytes())["editions"]
            for edition in ("standard", "google"):
                row = rows[edition]
                raw = (folder / "portal" / row["file"]).read_bytes()
                key = edition, version
                assert sha256(raw).hexdigest() == release.INSTALLERS[key] == row["zip_sha256"]
                if version == 2:
                    assert row["server_sha256"] == release.ARCHIVES[edition]
                files = verified_server(BytesIO(raw), edition, row["server_sha256"])
                name = f"{edition}-{version}"
                root = prepare(files, Path(tmp).resolve() / name).parent / "source"
                assert sha256((root / ".autograde-source-manifest.json").read_bytes()).hexdigest() == row["manifest_sha256"]
                roots[key] = root
        yield roots


@pytest.fixture
def policy(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "tool"
    Distribution(release).install_tool(folder)
    return _load(folder, monkeypatch)[2]


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_reviewed_source_and_wheel_only(issued, policy, edition):
    pair = []
    for version, count in ((1, 480), (2, 485)):
        key = edition, version
        root = issued[key]
        manifest = json.loads((root / ".autograde-source-manifest.json").read_bytes())
        assert len(manifest) == count
        pair.append(manifest)
        pin = policy.core._fingerprint(manifest)
        assert release.RELEASES[pin] == key
        assert policy._review(root, installed=False) == (key, pin, release.PAYLOADS[key])
        wheel, = (root / "release").glob("*.whl")
        with ZipFile(wheel) as z:
            assert len(z.namelist()) == len(set(z.namelist()))
            assert {f: sha256(z.read(f)).hexdigest() for f in z.namelist() if f.startswith("autograde/")} == {
                f.removeprefix("src/"): pin for f, pin in manifest.items() if f.startswith("src/autograde/")}
    old, new = pair
    assert old.keys() < new.keys() and new.keys() - old.keys() == {
        "src/autograde/student_ide_connection.py", "web/src/features/student/StudentIdeConnection.tsx",
        "web/src/features/student/ideConnection.ts", "web/tests/student-ide-connection.test.ts",
        "web/tests/student-seat-probe.test.ts"}
    changes = sorted(k for k, pin in new.items() if old.get(k) != pin)
    assert len(changes) == 63 and not any(f.startswith("config/") or "backup" in f for f in changes)
    assert sha256(json.dumps(changes, separators=(",", ":")).encode()).hexdigest() == (
        "d92af5724f926e1fcfe5dbaf19118fd470c80f0c1379007645b29fb6ca70e204")


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
@pytest.mark.parametrize("action", ["upgrade-plan", "upgrade", "rollback-plan", "rollback"])
def test_direction_and_edition(policy, issued, edition, other, action):
    undo = action.startswith("rollback")
    a, b = (2, 1) if undo else (1, 2)
    check = policy.check_compatibility
    current, target = issued[edition, a], issued[edition, b]
    report = check(current, target, action)
    assert report["reviewed_transition"] == (release.REVERSE if undo else release.TRANSITION)
    assert report["edition"] == edition and report["rollback_supported"] is (not undo)
    assert report["target_sha256"] == release.PAYLOADS[edition, b]
    assert report["source_platform_schema"] == report["platform_schema"] == 28
    assert report["migration_required"] is False and report["proxy_policy"] == "manual-review-required"
    for invalid in [(current, issued[other, b]), (target, current), (current, current)]:
        with pytest.raises(ValueError):
            check(*invalid, action)


@pytest.mark.parametrize("file", ["scripts/deploy/first_admin.py", "src/autograde/student_ide_connection.py",
                                  "config/nginx-autograde-portal.conf.example", "docs/operations/google-classroom.md",
                                  "web/src/features/student/StudentIdeConnection.tsx"])
def test_changed_installation_stops_both_directions(policy, issued, file):
    path = issued["google", 2] / file
    original = path.read_bytes()
    try:
        path.write_bytes(original + b" ")
        for action, before in (("upgrade-plan", 1), ("rollback-plan", 2)):
            with pytest.raises(ValueError):
                policy.check_compatibility(issued["google", before], issued["google", 3-before], action)
    finally:
        path.write_bytes(original)


def test_review_cannot_use_a_pre_setup_switcher(tmp_path, monkeypatch):
    with ZipFile(BytesIO(kit.package())) as archive:
        assert b'"first_admin.py"' in archive.read("__main__.py")
        assert b"if recovering and not pending:" in archive.read("engine/upgrade_release.py")
    monkeypatch.setattr(kit.builder, "FIRST_ADMIN_SWITCHER", "0" * 64)
    with pytest.raises(ValueError):
        kit.build(tmp_path.resolve() / "absent")
    assert not (tmp_path / "absent").exists()


def test_operator_guide_previews_exact_delivered_pair_from_path_with_spaces(tmp_path):
    root = tmp_path.resolve() / "lab one"
    cmd = [sys.executable, "-ISB", Path(kit.__file__).resolve(), "--output", root]
    subprocess.run(cmd, cwd=tmp_path, check=True)
    subprocess.run([*cmd, "--check"], cwd=tmp_path, check=True)
    assert subprocess.run(cmd, cwd=tmp_path, capture_output=True).returncode != 0
    assert {f.name: f.read_bytes() for f in root.iterdir()} == kit.files()
    guide = (root / "START.html").read_text()
    commands = [unescape(s) for s in re.findall(r"<pre><code>(.*?)</code></pre>", guide, re.S)]
    assert guide.count(kit.PIN) == 2 and len(commands) == 12
    for i, edition in enumerate(("standard", "google")):
        assert release.INSTALLERS[edition, 2] in guide and release.INSTALLERS[edition, 1] not in guide
        script = "set -eu\npython3.12() { printf '%s\\0' \"$@\"; }\nshasum() { :; }\n"
        preview = subprocess.run(["/bin/bash", "--norc", "--noprofile", "-c",
                                  script + commands[i] + "\n" + commands[2]], cwd=tmp_path,
                                 env={"HOME": str(root), "PATH": "/usr/bin:/bin"}, capture_output=True, check=True)
        base = str(root) + "/Autograde/Autograde-Portal-"
        assert preview.stdout.decode().split("\0") == [
            "-ISB", base + "Update-6927bcf50145/" + kit.NAME, "--root", str(root / "autograde-server"),
            "--installer", base + f"Review-6927bcf50145/candidate/portal/Autograde-Portal-{edition}.zip",
            "upgrade-plan", ""]


@pytest.mark.parametrize("name", [kit.NAME, "START.html", "SHA256SUMS"])
def test_delivery_cannot_be_overwritten_or_checked_after_change(tmp_path, name):
    folder = tmp_path.resolve() / "handoff"
    kit.build(folder)
    entry = folder / name
    entry.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.build(folder, check=True)
    assert entry.read_bytes() == b"changed"
