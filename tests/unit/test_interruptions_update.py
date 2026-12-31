"""Exercise the direct school → interruption-board update against retained, sealed inputs."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution maintenance requires POSIX locks.", allow_module_level=True)

from scripts import build_interruptions_update as kit, build_portal_candidate, build_progress_update
from scripts.operations_check import profile
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import deadlines_release
import test_classwork_update as previous
import test_fast_update_recovery as recovery
import test_progress_update as switches
from test_restore_lab_reports import _publish, classroom, lab, publish, room  # noqa: F401


release = kit.release
EDITIONS = ("standard", "google")
SCHOOL = "3d1ca87cd4ba"
TARGET = "e27cbae6b282"
INTERMEDIATE = "7e38d1d20d87"
MANIFEST = ".autograde-source-manifest.json"
CANDIDATES = {
    1: "5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e",
    2: "92ce111a2bd04af64af0ea5b66c944480a70aadb87063a06d703100f153d63f6",
}


@pytest.fixture(scope="module")
def packet():
    raw = kit.package()
    assert sha256(raw).hexdigest() == kit.PIN
    return raw


@pytest.fixture
def distribution(monkeypatch, packet):
    # Use exactly the packaged engine in the earlier switch/recovery fault harness.
    monkeypatch.setattr(build_progress_update, "package", lambda pair: {release: packet}[pair])
    return switches.Distribution(release)


@pytest.fixture(scope="module")
def media_root():
    supplied = os.getenv("AUTOGRADE_ASSISTED_MEDIA") or os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    directory = Path(supplied or kit.ROOT.parent / "output").resolve()
    if not supplied and any(not (directory / f"Autograde-Portal-Review-{k}/candidate").exists()
                            for k in (SCHOOL, INTERMEDIATE, TARGET)):
        pytest.skip("Provide the three retained portal candidates.")
    return directory


def _path(media_root, version, edition):
    return media_root / f"Autograde-Portal-Review-{version}/candidate/portal/Autograde-Portal-{edition}.zip"


@pytest.fixture(scope="module")
def media(media_root):
    sources = {}
    with TemporaryDirectory() as scratch:
        for step, version in ((1, SCHOOL), (2, TARGET)):
            folder = media_root / ("Autograde-Portal-Review-" + version) / "candidate"
            build_portal_candidate.verify(folder, CANDIDATES[step])
            metadata = json.loads((folder / "portal/release.json").read_bytes())
            assert metadata["source_commit"] == release.COMMITS[step]
            assert metadata["trial"] is True and metadata["production_approved"] is False
            for edition in EDITIONS:
                raw = _path(media_root, version, edition).read_bytes()
                item = metadata["editions"][edition]
                assert sha256(raw).hexdigest() == release.INSTALLERS[edition, step] == item["zip_sha256"]
                assert item["server_sha256"] == (deadlines_release if step == 1 else release).ARCHIVES[edition]
                files = verified_server(BytesIO(raw), edition, item["server_sha256"])
                dest = Path(scratch).resolve() / f"{edition}-{step}"
                sources[edition, step] = prepare(files, dest).parent / "source"
        yield sources


def test_checker_recognition_does_not_enable_other_update_routes(packet):
    assert kit.NAME == f"Autograde-Update-{TARGET}.pyz"
    assert kit.FOLDER == f"Autograde-Portal-Maintenance-{TARGET}"
    assert release.COMMITS == {1: profile.COMMITS[1], 2: profile.COMMITS[3]}
    assert (release.TRANSITION, release.REVERSE) == (
        f"classwork-{SCHOOL}-{TARGET}", f"classwork-{TARGET}-{SCHOOL}")
    assert release.RELEASES == {pin: (ed, 1 if n == 1 else 2)
                                for pin, (ed, n) in profile.RELEASES.items() if n != 2}
    assert release.INSTALLERS == {(ed, 1 if n == 1 else 2): pin
                                  for (ed, n), pin in profile.INSTALLERS.items() if n != 2}
    assert not set(release.RELEASES).intersection(
        pin for pin, (_, number) in deadlines_release.RELEASES.items() if number == 1)
    with ZipFile(BytesIO(packet)) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        assert all(name.endswith(".py") for name in z.namelist())
        assert z.read("progress_release.py") == Path(release.__file__).read_bytes()
        for name in ("__main__.py", "assisted_diagnostics.py", "operator_checks.py", "engine/upgrade_web.py"):
            assert INTERMEDIATE.encode() not in z.read(name)


@pytest.mark.parametrize("edition,other", [EDITIONS, EDITIONS[::-1]])
def test_same_edition_only(media, distribution, edition, other, tmp_path, monkeypatch):
    root = tmp_path.resolve() / "tool"
    distribution.install_tool(root)
    launcher, _, policy = recovery._load(root, monkeypatch)
    for index in (1, 2):
        source = media[edition, index]
        identity = json.loads((source / MANIFEST).read_bytes())
        assert launcher["identify"](identity) == (edition, index)
        assert policy.core._fingerprint(policy.core._inspect(source)) == release.PAYLOADS[edition, index]
        assert (source / "src/autograde/operations_interruptions.py").is_file() == (index == 2)
    for action in ("upgrade-plan", "upgrade", "rollback-plan", "rollback"):
        undo = action.startswith("rollback")
        start, end = (2, 1) if undo else (1, 2)
        source, target = media[edition, start], media[edition, end]
        result = policy.check_compatibility(source, target, action)
        assert result["reviewed_transition"] == (release.REVERSE if undo else release.TRANSITION)
        assert result["edition"] == edition and result["migration_required"] is False
        assert result["source_platform_schema"] == result["platform_schema"] == 29
        assert result["storage_sha256"] == release.PAYLOADS[edition, start]
        assert result["target_sha256"] == release.PAYLOADS[edition, end]
        with pytest.raises(ValueError):
            policy.check_compatibility(source, media[other, end], action)
        with pytest.raises(ValueError):
            policy.check_compatibility(target, source, action)


@pytest.mark.parametrize("edition", EDITIONS)
@pytest.mark.parametrize("step", [1, 2])
def test_report_and_deadline_changes_invalidate_backup(media, packet, lab, tmp_path, edition, step):
    previous.test_latest_backup_must_include_extension_and_draft(media, packet, lab, tmp_path, edition, step)


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or sqlite3.sqlite_version_info < (3, 37) or not os.geteuid(),
                    reason="The packaged launcher requires 3.12, SQLite 3.37+ and a non-root owner.")
@pytest.mark.parametrize("command,step,version,edition,code", [
    ("upgrade", 1, TARGET, "standard", "UPD-BACKUP"),
    ("rollback", 2, TARGET, "standard", "UPD-BACKUP"),
    ("rollback-plan", 1, TARGET, "standard", "UPD-MEDIA"),
    ("upgrade-plan", 1, TARGET, "google", "UPD-MEDIA"),
    ("upgrade-plan", 1, SCHOOL, "standard", "UPD-MEDIA"),
    ("upgrade-plan", 1, INTERMEDIATE, "standard", "UPD-MEDIA"),
    ("upgrade-plan", 1, "changed", "standard", "UPD-MEDIA"),
    ("upgrade-plan", 1, "pending", "standard", "UPD-RECOVER"),
    ("unsupported", 1, TARGET, "standard", "UPD-ARGUMENT"),
])
def test_no_staging_for_bad_input_and_actionable_errors(
        media, media_root, packet, tmp_path, command, step, version, edition, code):
    base = tmp_path.resolve()
    tool = base / kit.NAME
    tool.write_bytes(packet)
    root = base / "private school"
    (root / "source").mkdir(parents=True)
    (root / "deployment.json").write_text(json.dumps({"install_dir": str(root)}))
    (root / "source" / MANIFEST).write_bytes((media["standard", step] / MANIFEST).read_bytes())
    if version == "changed":
        path = base / "stale-operator.zip"
        path.write_bytes(_path(media_root, TARGET, edition).read_bytes() + b"changed ZIP")
    else:
        if version == "pending":
            (root / "run").mkdir()
            (root / "run/upgrade.json").write_text("private marker")
            version = TARGET
        path = _path(media_root, version, edition)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    result = subprocess.run([sys.executable, "-ISB", tool, "--root", root, "--installer", path, command],
                            cwd=base, timeout=45, capture_output=True)
    assert result.returncode != 0 and not result.stdout
    reply = json.loads(result.stderr)
    assert reply["ok"] is False and reply["code"] == code
    assert reply["release"] == TARGET and reply["message"] and reply["next_action"]
    if code == "UPD-RECOVER":
        assert reply["state"] == "recovery_required"
    assert not any(word in result.stderr for word in (b"Traceback", b"private marker", b"private school",
                                                     INTERMEDIATE.encode(), str(base).encode()))
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_packed_guides_target_the_shipped_tool_and_refuse_overwrites(tmp_path, packet):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    digest, name = kit.pack(folder)
    assert kit.pack(folder, check=True) == (digest, name)
    archive = folder.parent / name
    assert sha256(archive.read_bytes()).hexdigest() == digest
    with ZipFile(archive) as bundle:
        names = sorted((kit.NAME, "Mac.html", "START.html"))
        assert bundle.namelist() == sorted(f"{kit.FOLDER}/{item}" for item in [*names, "SHA256SUMS"])
        files = {item: bundle.read(f"{kit.FOLDER}/{item}") for item in [*names, "SHA256SUMS"]}
        assert files[kit.NAME] == packet
        assert files["SHA256SUMS"] == "".join(
            f"{sha256(files[item]).hexdigest()}  {item}\n" for item in names).encode()
        for title in ("Mac.html", "START.html"):
            for value in (SCHOOL, TARGET, kit.NAME, kit.PIN, "rollback-plan", "recover-upgrade", "채점 중단",
                          "grading_at_switch", "interrupted", "running", "waiting", "other_failures",
                          release.INSTALLERS["standard", 2], release.INSTALLERS["google", 2]):
                assert value.encode() in files[title]
            assert f"Autograde-Update-{INTERMEDIATE}.pyz".encode() not in files[title]
    for method in (kit.build, kit.pack):
        with pytest.raises((ValueError, OSError)):
            method(folder)
    (folder / "START.html").write_bytes(b"older guide")
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    assert sha256(archive.read_bytes()).hexdigest() == digest
