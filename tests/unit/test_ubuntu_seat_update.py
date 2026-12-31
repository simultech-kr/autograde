"""Offline host checks with synthetic reports and tiny in-memory installation inputs."""
import ast
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tarfile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu rehearsal requires the POSIX host tools", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
try:
    import check_ubuntu_seat_update as trial
finally:
    sys.path[:] = saved


def report(edition="standard"):
    data = trial.reference(edition)
    assert data.pop("retained_empty_directories") == 4
    data.update(platform="ubuntu", scratch_removed=True, bytes=123456789,
                guest=dict(ubuntu="24.04", architecture="aarch64", python="3.12.3", node="v26.15.1",
                           boot_id="ac350000-1234-4234-a345-012345678901", network_interfaces=["lo"],
                           containers_remaining=0, checker_sha256=trial.CHECKER),
                interruption=dict(after_source_move=True, recovered="previous-restored", repeat_no_pending=True,
                                  same_runtime=True, data_config_unchanged=True, restore_rehearsal=True,
                                  submission_receipts=4, report_revisions=2))
    data["routes"].append(deepcopy(data["routes"][0]))
    return data


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_only_matching_edition_and_full_guest_trial_accepted(edition, other):
    data = report(edition)
    before = deepcopy(data)
    trial.validate(data, edition)
    assert data == before
    assert data["current"] == [60, 100] and data["previous_best"] == [100, 60]
    assert data["archive_sha256"] == trial.INSTALLERS[edition, 1]
    assert data["target_sha256"] == trial.INSTALLERS[edition, 2]
    assert data["updater_sha256"] == trial.kit.PIN
    for wrong in (other, "../standard", None):
        with pytest.raises(ValueError):
            trial.validate(data, wrong)
    for invalid in (trial.reference(edition), None, [], {}):
        with pytest.raises(ValueError):
            trial.validate(invalid, edition)
    with pytest.raises(ValueError):
        trial.validate(data, edition, retry=True)


@pytest.mark.parametrize("path,bad", [
    (("guest", "boot_id"), "00000000-0000-0000-0000-000000000000"),
    (("guest", "boot_id"), "AC350000-1234-4234-A345-012345678901"),
    (("guest", "python"), "3.12.3\n"), (("guest", "python"), "3.13.1"),
    (("guest", "ubuntu"), "22.04"), (("guest", "architecture"), "x86_64"),
    (("guest", "network_interfaces"), ["lo", "eth0"]), (("guest", "node"), "v24.15.0"),
    (("guest", "containers_remaining"), False), (("guest", "containers_remaining"), 1),
    (("guest", "checker_sha256"), "a" * 64), (("updater_sha256",), "a" * 64),
    (("current", 0), 100), (("previous_best", 1), 100), (("current", 1), 100.0),
    (("checked_exports",), ["latest"]), (("checked_views",), 3), (("original_evidence",), 1),
    (("private_column_hidden",), False), (("denied_peer_downloads",), 7), (("own_source_downloads",), 11),
    (("consent_withdrawal",), False), (("previous_student_cookies_rejected",), False),
    (("routes", 3, "https", "next"), False), (("routes", 3, "internal", "api"), 1),
    (("upgrade", "preservation", "submission_receipts"), 4), (("upgrade", "stale_backup_rejected"), False),
    (("rollback", "preservation", "submission_receipts"), 2), (("rollback", "proxy_changed"), True),
    (("rollback", "fresh_backup_rehearsed_before_restart"), False), (("final_backup_receipts",), 3),
    (("interruption", "after_source_move"), False), (("interruption", "recovered"), "no-pending-upgrade"),
    (("interruption", "repeat_no_pending"), False), (("interruption", "same_runtime"), False),
    (("interruption", "data_config_unchanged"), False), (("interruption", "restore_rehearsal"), False),
    (("interruption", "submission_receipts"), 3), (("interruption", "report_revisions"), 1),
    (("scratch_removed",), False), (("passed",), 1), (("production_approved",), True),
    (("stopped",), False), (("bytes",), 0), (("bytes",), True), (("bytes",), 16 << 30),
])
def test_reject_changed_grade_privacy_recovery_or_cleanup(path, bad):
    data = node = report()
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = bad
    with pytest.raises(ValueError):
        trial.validate(data, "standard")


def test_reject_missing_checks_and_additional_private_fields():
    data = report()
    canary = "private-value-must-not-appear-in-errors"
    for node in (data, data["guest"], data["routes"][3]["https"], data["rollback"]["preservation"],
                 data["interruption"]):
        node["student_id"] = canary
        with pytest.raises(ValueError) as exc:
            trial.validate(data, "standard")
        assert canary not in str(exc.value)
        del node["student_id"]
        key, value = node.popitem()
        with pytest.raises(ValueError):
            trial.validate(data, "standard")
        node[key] = value
    data["routes"].pop()
    with pytest.raises(ValueError):
        trial.validate(data, "standard")


def test_lesson_matches_the_reviewed_checks_without_host_only_dependencies(monkeypatch):
    source = (trial.HERE.parent / "check_seat_update.py").read_bytes()
    code = trial.lesson()
    assert b"check_mac_pair" not in code and b"check_installed_shared_seat" not in code
    assert b"playwright" not in code and b"build_seat_update" not in code

    def functions(raw):
        return {node.name: ast.dump(node) for node in ast.parse(raw).body if isinstance(node, ast.FunctionDef)}

    original = functions(source)
    assert functions(code) == {k: original[k] for k in ("fingerprint", "transition", "exercise")}
    monkeypatch.setattr(trial, "_read", lambda *_: source + b"\n")
    with pytest.raises(ValueError):
        trial.lesson()


@pytest.fixture
def media(tmp_path, monkeypatch):
    root = tmp_path.resolve()

    def fixture_file(name):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        return path, sha256(path.read_bytes()).hexdigest()

    installers = {}
    paths = {}
    for edition in ("standard", "google"):
        for version, archive in enumerate(("old.zip", "new.zip"), 1):
            label = trial.COMMITS[version][:12]
            path, pin = fixture_file(f"Autograde-Portal-Review-{label}/candidate/portal/Autograde-Portal-{edition}.zip")
            installers[edition, version] = pin
            if edition == "standard":
                paths[archive] = path
    paths["update.pyz"], updater = fixture_file(f"Autograde-Portal-Update-{trial.COMMITS[2][:12]}/{trial.kit.NAME}")
    paths["checker.pyz"], checker = fixture_file("Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz")
    monkeypatch.setattr(trial, "INSTALLERS", installers)
    monkeypatch.setattr(trial.kit, "PIN", updater)
    monkeypatch.setattr(trial, "CHECKER", checker)
    return root, paths


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_staged_inputs_are_identical_to_dry_run_and_contain_no_unlisted_files(media, edition):
    folder, _ = media
    pins = trial.manifest(folder, edition)
    assert pins["old.zip"] == trial.INSTALLERS[edition, 1]
    assert pins["new.zip"] == trial.INSTALLERS[edition, 2]
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        assert trial.manifest(folder, edition, archive) == pins
    buffer.seek(0)
    with tarfile.open(fileobj=buffer, mode="r") as archive:
        assert archive.getnames() == [*pins, "SHA256SUMS"]
        assert all(item.isfile() and item.mode == 0o600 for item in archive.getmembers())
        contents = {name: archive.extractfile(name).read() for name in archive.getnames()}
    assert contents.pop("SHA256SUMS") == trial.vm.arm.run.sums(pins)
    assert {name: sha256(raw).hexdigest() for name, raw in contents.items()} == pins
    assert contents["seat_lesson.py"] == trial.lesson()
    assert f"python3.12 -ISB seat_update_guest.py {edition}\n".encode() in contents["fast_update_trial"]
    assert b"@EDITION@" not in contents["fast_update_trial"]


@pytest.mark.parametrize("name", ["old.zip", "new.zip", "checker.pyz", "update.pyz"])
def test_manifest_rejects_substituted_or_linked_inputs(media, name):
    folder, paths = media
    path = paths[name]
    original = path.rename(folder / "original")
    path.write_bytes(b"other edition")
    with pytest.raises(ValueError):
        trial.manifest(folder, "standard")
    path.unlink()
    path.symlink_to(original)
    with pytest.raises(ValueError):
        trial.manifest(folder, "standard")


def test_wrong_edition_and_old_recovery_mode_do_not_stage_any_inputs(media):
    folder, paths = media
    for edition, retry in (("standard", True), ("../other", False)):
        with pytest.raises(ValueError):
            trial.manifest(folder, edition, retry=retry)
    new = paths["new.zip"]
    new.write_bytes(new.with_name("Autograde-Portal-google.zip").read_bytes())
    with pytest.raises(ValueError):
        trial.manifest(folder, "standard")
