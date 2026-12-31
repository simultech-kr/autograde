"""Exercise the readiness switcher, including the draft both releases understand."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The institution updater requires POSIX locks.", allow_module_level=True)

from scripts import build_portal_candidate, build_progress_update, build_readiness_update as kit
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import gradebook_release as previous
import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
import test_progress_update as switches
from test_gradebook_update import _draft, school as school
from test_progress_update import Distribution, populated as populated, verify_class


@pytest.fixture(scope="module")
def contents():
    return kit.files()


@pytest.fixture
def distribution(monkeypatch, contents):
    # Reuse the SQLite switch and fault harness, loading only this reviewed engine.
    packet = contents[kit.NAME]
    monkeypatch.setattr(build_progress_update, "package", lambda pair: {kit.release: packet}[pair])
    return Distribution(kit.release)


def test_guide_launcher_and_engine_agree_on_the_same_review(contents):
    release = kit.release
    old, new = (release.COMMITS[v][:12] for v in (1, 2))
    assert (old, new) == ("abc69d6ee0b9", "e0d6c0c18db4")
    assert release.COMMITS[1] == previous.COMMITS[2]
    assert kit.FOLDER.endswith(new) and kit.NAME.endswith(new + ".pyz")
    assert sha256(contents[kit.NAME]).hexdigest() == kit.PIN
    assert set(contents) == {"START.html", "Mac.html", "SHA256SUMS", kit.NAME}
    assert contents["SHA256SUMS"] == "".join(
        f"{sha256(data).hexdigest()}  {name}\n"
        for name, data in sorted(contents.items()) if name != "SHA256SUMS").encode()
    with ZipFile(BytesIO(contents[kit.NAME])) as packet:
        assert packet.read("progress_release.py") == Path(release.__file__).read_bytes()
        engine = "\n".join(packet.read(name).decode() for name in packet.namelist())
    for page in (contents["START.html"].decode(), contents["Mac.html"].decode()):
        for pin in (old, new, kit.NAME, kit.PIN, release.INSTALLERS["standard", 2],
                    release.INSTALLERS["google", 2]):
            assert pin in page
        for retired in ("UPD-GRADEBOOK-DRAFT", "복원 초안이 남아 있으면 복귀가 중단",
                        "직전 판은 성적표 복원을 지원하지 않습니다", previous.COMMITS[1][:12]):
            assert retired not in page and retired not in engine
    for edition in ("standard", "google"):
        assert release.INSTALLERS[edition, 1] == previous.INSTALLERS[edition, 2]
        assert release.PAYLOADS[edition, 1] == previous.PAYLOADS[edition, 2]
    for digest, (edition, version) in previous.RELEASES.items():
        assert release.RELEASES.get(digest) == ((edition, 1) if version == 2 else None)


def test_no_overwrite_or_repacking_a_mixed_guide(tmp_path, contents):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    digest, name = kit.pack(folder)
    out = folder.parent / name
    original = out.read_bytes()
    assert sha256(original).hexdigest() == digest and kit.pack(folder, check=True) == (digest, name)
    with ZipFile(out) as archive:
        assert archive.namelist() == sorted(f"{kit.FOLDER}/{key}" for key in contents)
        for key, expected in contents.items():
            assert archive.read(f"{kit.FOLDER}/{key}") == expected
    for make in (kit.build, kit.pack):
        with pytest.raises((OSError, ValueError)):
            make(folder)
    assert out.read_bytes() == original
    out.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    out.unlink()
    guide = folder / "Mac.html"
    guide.write_bytes(guide.read_bytes().replace(kit.PIN.encode(), b"0" * 64))
    with pytest.raises(ValueError):
        kit.pack(folder)
    assert not out.exists()


@pytest.mark.parametrize("draft_before_upgrade", [True, False])
def test_pending_restoration_preserved_across_rollback_and_reupgrade(school, draft_before_upgrade):
    if draft_before_upgrade:
        _draft(school)
        school.original = recovery._private(school.root)
    assert school.run("upgrade")["status"] == "upgraded"
    verify_class(school)
    if not draft_before_upgrade:
        _draft(school)
        school.original = recovery._private(school.root)
    assert school.run("rollback-plan")["status"] == "rollback-available"
    assert school.run("rollback")["status"] == "rolled-back"
    verify_class(school)
    assert school.run("upgrade")["backup_checks"] == 2
    verify_class(school)


@pytest.mark.parametrize("action,step", [(op, step) for op in ("upgrade", "rollback")
                                         for step in transactions._STEPS] + [("rollback", "place-.venv")])
def test_interrupted_switch_preserves_draft_and_all_student_records(school, action, step):
    # The child exits mid-switch. Recovery must be repeatable even if the last
    # durable write committed the new version but left the journal in place.
    _draft(school)
    school.original = recovery._private(school.root)
    switches.test_durable_recovery(school, action, step)
    assert recovery._private(school.root) == school.original


@pytest.mark.parametrize("failure", ["build", "second-check", "portal"])
def test_failure_before_completion_keeps_the_unpublished_draft(school, monkeypatch, failure):
    _draft(school)
    school.original = recovery._private(school.root)
    switches.test_failed_upgrade_restores_previous_class(school, monkeypatch, failure)
    assert recovery._private(school.root) == school.original


@pytest.fixture(scope="module")
def media():
    base = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    output = Path(base or Path(__file__).resolve().parents[3] / "output").resolve()
    pins = {1: "08de10c0aa15965f1fcb8092a6f759c74c8388e0c5c91cfe898ac84d922bfffb",
            2: "8ace802cfd512ea53d153d081f3be16247d383f07d5c834dafd883bf7a792b2e"}
    roots = {}
    with TemporaryDirectory() as tmp:
        for version, commit in kit.release.COMMITS.items():
            folder = output / ("Autograde-Portal-Review-" + commit[:12]) / "candidate"
            if not base and not folder.exists():
                pytest.skip("Supply both reviewed institution kits for the archive check.")
            build_portal_candidate.verify(folder, pins[version])
            report = json.loads((folder / "portal/release.json").read_bytes())
            assert report["source_commit"] == commit
            for edition, row in report["editions"].items():
                raw = (folder / "portal" / row["file"]).read_bytes()
                key = edition, version
                assert sha256(raw).hexdigest() == kit.release.INSTALLERS[key] == row["zip_sha256"]
                if version == 2:
                    assert row["server_sha256"] == kit.release.ARCHIVES[edition]
                files = verified_server(BytesIO(raw), edition, row["server_sha256"])
                roots[key] = prepare(files, Path(tmp).resolve() / f"{edition}-{version}").parent / "source"
        yield roots


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_real_portal_archives_require_same_edition_and_direction(tmp_path, monkeypatch, distribution,
                                                                media, edition, other):
    folder = tmp_path.resolve() / "tool"
    distribution.install_tool(folder)
    launcher, _, policy = recovery._load(folder, monkeypatch)
    for version in (1, 2):
        root = media[edition, version]
        manifest = json.loads((root / ".autograde-source-manifest.json").read_bytes())
        assert launcher["identify"](manifest) == (edition, version)
    for action in ("upgrade-plan", "upgrade", "rollback-plan", "rollback"):
        undo = action.startswith("rollback")
        start, end = (2, 1) if undo else (1, 2)
        current, target = media[edition, start], media[edition, end]
        report = policy.check_compatibility(current, target, action)
        assert report["reviewed_transition"] == (kit.release.REVERSE if undo else kit.release.TRANSITION)
        assert report["edition"] == edition and report["migration_required"] is False
        assert report["target_sha256"] == kit.release.PAYLOADS[edition, end]
        with pytest.raises(ValueError):
            policy.check_compatibility(current, media[other, end], action)
        with pytest.raises(ValueError):
            policy.check_compatibility(target, current, action)


@pytest.mark.parametrize("field, invalid", [
    ("operator_zip", "standard"), ("production_approved", True), ("target_sha256", "a" * 64),
    ("maintenance_sha256", "b" * 64), ("updater_sha256", "0" * 64), ("other_downloads_denied", False),
    ("latest", [100, 60]), ("previous_best", [60, 100]), ("draft_identical_both_switches", False),
    ("gradebook.republished_after_rollback", False), ("google_connection.synthetic_provider", False),
    ("upgrade.stale_backup_rejected", False), ("rollback.before", "abc69d6ee0b9"),
    ("rollback.preservation.submission_receipts", 2), ("same_report_head", False),
    ("routes", []), ("teacher_scoped", False), ("scratch_removed", None),
])
def test_record_must_cover_the_whole_rehearsal(monkeypatch, field, invalid):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_readiness_update_records as review

    record = review._load(review.PROOF / "google.json")
    assert review.verify(record, "google")[0] > 0
    item = record
    *path, key = field.split(".")
    for part in path:
        item = item[part]
    item[key] = invalid
    with pytest.raises(ValueError):
        review.verify(record, "google")
