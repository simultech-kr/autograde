"""Check the actual offline tool, both school and attachment ZIPs, and their backup readers."""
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
    pytest.skip("Institutional maintenance requires POSIX locks.", allow_module_level=True)

from scripts import build_attachment_check, build_attachment_rehearsal
from scripts import build_attachment_update as kit, build_portal_candidate, build_progress_update
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import attachment_release as release, deadlines_release, interruptions_release
import test_classwork_update as reports
import test_fast_update_recovery as recovery
import test_progress_update as switches
from test_restore_lab_reports import _publish, classroom, lab, publish, room  # noqa: F401


SCHOOL = "3d1ca87cd4ba"
TARGET = "81c570880dc0"
EDITIONS = ("standard", "google")
MANIFEST = ".autograde-source-manifest.json"
CANDIDATES = {
    SCHOOL: "5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e",
    TARGET: "9e990b0465057b64e0c6d73631716c7673591234ac34185c2ad2cca483dcafb7",
}


@pytest.fixture(scope="module")
def packet():
    data = kit.package()
    assert sha256(data).hexdigest() == kit.PIN
    return data


@pytest.fixture
def distribution(monkeypatch, packet):
    monkeypatch.setattr(build_progress_update, "package", lambda pair: {release: packet}[pair])
    return switches.Distribution(release)


def candidate(root, label):
    return root / ("Autograde-Portal-Review-" + label) / "candidate"


@pytest.fixture(scope="module")
def media_root():
    supplied = os.getenv("AUTOGRADE_ASSISTED_MEDIA") or os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(supplied or Path(__file__).resolve().parents[3] / "output").resolve()
    if not supplied and not all(candidate(root, v).is_dir() for v in (*CANDIDATES, "e27cbae6b282", "1f6b3a7eeeec")):
        pytest.skip("Provide the reviewed releases and both intermediate installers.")
    return root


@pytest.fixture(scope="module")
def media(media_root):
    sources = {}
    with TemporaryDirectory() as scratch:
        for index, label in ((1, SCHOOL), (2, TARGET)):
            base = candidate(media_root, label)
            build_portal_candidate.verify(base, CANDIDATES[label])
            metadata = json.loads((base / "portal/release.json").read_bytes())
            assert metadata["source_commit"] == release.COMMITS[index]
            assert metadata["trial"] is True and metadata["production_approved"] is False
            for edition in EDITIONS:
                item = metadata["editions"][edition]
                data = (base / "portal" / item["file"]).read_bytes()
                assert sha256(data).hexdigest() == item["zip_sha256"] == release.INSTALLERS[edition, index]
                assert item["server_sha256"] == (release if index == 2 else deadlines_release).ARCHIVES[edition]
                files = verified_server(BytesIO(data), edition, item["server_sha256"])
                staging = Path(scratch).resolve() / f"{edition}-{index}"
                sources[edition, index] = prepare(files, staging).parent / "source"
        yield sources


def test_package_has_one_reviewed_transition(packet):
    assert kit.NAME == f"Autograde-Update-{TARGET}.pyz"
    assert kit.FOLDER == f"Autograde-Portal-Maintenance-{TARGET}"
    assert release.COMMITS[1] == deadlines_release.COMMITS[2]
    assert release.COMMITS[2][:12] == TARGET
    assert release.TRANSITION == f"classwork-{SCHOOL}-{TARGET}"
    assert release.REVERSE == f"classwork-{TARGET}-{SCHOOL}"
    assert len(release.RELEASES) == len(release.INSTALLERS) == 4
    assert not set(release.RELEASES).intersection(
        pin for pin, (_, step) in interruptions_release.RELEASES.items() if step == 2)
    with ZipFile(BytesIO(packet)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        assert all(name.endswith(".py") for name in archive.namelist())
        assert archive.read("progress_release.py") == Path(release.__file__).read_bytes()
        assert not any(b"e27cbae6b282" in archive.read(name) for name in archive.namelist())


def test_guide_and_helper_pins_match_the_operator_archive(packet, tmp_path):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    digest, name = kit.pack(folder)
    assert kit.pack(folder, check=True) == (digest, name)
    archive = folder.parent / name
    support, info = build_attachment_check.assemble()
    assert sha256(support).hexdigest() == info["archive_sha256"]
    with ZipFile(archive) as bundle:
        names = sorted(("Mac.html", "START.html", kit.NAME))
        assert bundle.namelist() == sorted(f"{kit.FOLDER}/{part}" for part in (*names, "SHA256SUMS"))
        files = {key: bundle.read(f"{kit.FOLDER}/{key}") for key in (*names, "SHA256SUMS")}
    assert files[kit.NAME] == packet
    assert files["SHA256SUMS"] == "".join(
        f"{sha256(files[name]).hexdigest()}  {name}\n" for name in names).encode()
    for page in ("START.html", "Mac.html"):
        for marker in (kit.NAME, kit.PIN, SCHOOL, TARGET, info["archive_sha256"], build_attachment_check.NAME,
                       build_attachment_rehearsal.NAME, build_attachment_rehearsal.PIN, "grading_at_switch",
                       "recover-upgrade", "rollback-plan", *(release.INSTALLERS[ed, 2] for ed in EDITIONS)):
            assert marker.encode() in files[page]
    for operation in (kit.build, kit.pack):
        with pytest.raises((ValueError, OSError)):
            operation(folder)
    (folder / "Mac.html").write_text("old page")
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    assert sha256(archive.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("edition,other", [EDITIONS, EDITIONS[::-1]])
def test_edition_and_direction_bound_to_installed_files(media, distribution, edition, other, tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "tool"
    distribution.install_tool(folder)
    launcher, _, policy = recovery._load(folder, monkeypatch)
    for index in (1, 2):
        source = media[edition, index]
        identity = json.loads((source / MANIFEST).read_bytes())
        assert launcher["identify"](identity) == (edition, index)
        assert policy.core._fingerprint(policy.core._inspect(source)) == release.PAYLOADS[edition, index]
        for filename, marker in (("src/autograde/platform_http.py", b"_send_attachment"),
                                 ("src/autograde/operations_live_view.py", b"data-ops-attachments"),
                                 ("web/src/features/student/workbench.ts", b"practice_download_interrupted")):
            assert (marker in (source / filename).read_bytes()) is (index == 2)
    for action in ("upgrade", "upgrade-plan", "rollback", "rollback-plan"):
        reverse = action.startswith("rollback")
        start, end = (2, 1) if reverse else (1, 2)
        source, target = media[edition, start], media[edition, end]
        receipt = policy.check_compatibility(source, target, action)
        assert receipt["reviewed_transition"] == (release.REVERSE if reverse else release.TRANSITION)
        assert receipt["edition"] == edition and receipt["migration_required"] is False
        assert receipt["source_platform_schema"] == receipt["platform_schema"] == 29
        assert receipt["storage_sha256"] == release.PAYLOADS[edition, start]
        assert receipt["target_sha256"] == release.PAYLOADS[edition, end]
        with pytest.raises(ValueError):
            policy.check_compatibility(source, media[other, end], action)
        with pytest.raises(ValueError):
            policy.check_compatibility(target, source, action)


@pytest.mark.parametrize("edition", EDITIONS)
@pytest.mark.parametrize("step", [1, 2])
def test_changed_deadline_or_report_invalidates_snapshot(media, packet, lab, tmp_path, edition, step):
    reports.test_latest_backup_must_include_extension_and_draft(media, packet, lab, tmp_path, edition, step)


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or sqlite3.sqlite_version_info < (3, 37) or not os.geteuid(),
                    reason="The shipped launcher requires Python 3.12, SQLite 3.37+ and a non-root user.")
@pytest.mark.parametrize("edition,other", [EDITIONS, EDITIONS[::-1]])
@pytest.mark.parametrize("action,invalid,code", [
    ("upgrade-plan", "edition", "UPD-MEDIA"),
    ("rollback-plan", "edition", "UPD-MEDIA"),
    ("upgrade-plan", SCHOOL, "UPD-MEDIA"),
    ("upgrade-plan", "e27cbae6b282", "UPD-MEDIA"),
    ("upgrade-plan", "1f6b3a7eeeec", "UPD-MEDIA"),
    ("upgrade", "backup", "UPD-BACKUP"),
    ("rollback", "backup", "UPD-BACKUP"),
    ("upgrade-plan", "pending", "UPD-RECOVER"),
])
def test_launcher_rejects_before_staging(media, media_root, packet, tmp_path, edition, other, action, invalid, code):
    base = tmp_path.resolve()
    tool = base / kit.NAME
    tool.write_bytes(packet)
    root = base / "private school"
    (root / "source").mkdir(parents=True)
    (root / "deployment.json").write_text(json.dumps({"install_dir": str(root)}))
    step = 2 if action.startswith("rollback") else 1
    (root / "source" / MANIFEST).write_bytes((media[edition, step] / MANIFEST).read_bytes())
    label = TARGET if invalid in ("edition", "pending", "backup") else invalid
    variant = other if invalid == "edition" else edition
    archive = candidate(media_root, label) / "portal" / f"Autograde-Portal-{variant}.zip"
    assert archive.is_file()
    if invalid == "pending":
        (root / "run").mkdir()
        (root / "run/upgrade.json").write_text("private marker")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    cli = [sys.executable, "-ISB", tool, "--root", root, "--installer", archive, action]
    result = subprocess.run(cli, cwd=base, timeout=45, capture_output=True)
    assert result.returncode != 0 and not result.stdout
    reply = json.loads(result.stderr)
    assert reply["ok"] is False and reply["code"] == code
    assert reply["release"] == TARGET and reply["message"] and reply["next_action"]
    assert not any(text in result.stderr for text in (b"Traceback", b"private marker", b"private school",
                                                      str(base).encode()))
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
