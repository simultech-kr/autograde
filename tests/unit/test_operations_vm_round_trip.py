"""Host-side rejection tests only. These synthetic data never count as a live VM run."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts.portal_update import access_release, fit_release, menu_release, ops_release, ux_release


vm = SimpleNamespace(**run_path(str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm/fast_update.py")))


def test_cli_accepts_only_the_requested_pair(tmp_path, monkeypatch):
    data = {edition: f"trial-{edition}".encode() for edition in ("standard", "google")}
    pins = {edition: sha256(payload).hexdigest() for edition, payload in data.items()}
    monkeypatch.setattr(ops_release, "ARCHIVES", pins)
    archive = tmp_path / "test.zip"
    with ZipFile(archive, "x") as f:
        for name in ("classroom.py", "maintain.py"):
            f.writestr(name, name.encode())
        for key, payload in data.items():
            f.writestr(f"server/{key}.tar.gz", payload)
    digest = sha256(archive.read_bytes()).hexdigest()
    _, expected = vm.portal_upgrade(archive, digest, portal51=True)
    for edition in pins:
        assert expected[edition]["transition"] == ops_release.TRANSITION
        assert expected[edition]["before"] == ux_release.ARCHIVES[edition]
        assert expected[edition]["after"] == pins[edition]
    with pytest.raises(ValueError, match="Choose one"):
        vm.portal_upgrade(archive, digest, portal50=True, portal51=True)
    with pytest.raises(ValueError, match="archive mismatch"):
        vm.portal_upgrade(archive, digest, portal50=True)
    with pytest.raises(ValueError, match="hash mismatch"):
        vm.portal_upgrade(archive, "0" * 64, portal51=True)
    with pytest.raises(ValueError, match="portal51-upgrade"):
        vm.inputs(tmp_path / "input.tar", tmp_path, archive, before49=tmp_path, before50=tmp_path, upgrade_sha=digest)
    assert not (tmp_path / "input.tar").exists()


@pytest.fixture
def round_trip():
    endpoints = ("api", "api_route", "instructor_login", "instructor_portal", "next",
                 "student_bootstrap", "student_portal", "web")
    routes = [{kind: dict.fromkeys(endpoints, True) for kind in ("internal", "https")} for _ in range(4)]
    return dict(
        routes=routes, local_google_config_checked=False, external_google_account_tested=False,
        admin_readiness_checked=True, partial_backup_refused_at_prepare=True,
        rollback_rejected_legacy_backup_exclusions=True, short_lived_certificate_warnings=2,
        wrong_sha_rejected=True, stale_account_backup_rejected=True, idempotent_update=True,
        synthetic=True, loopback=True, docker=True, backup_checks=2,
        schema=dict(verified=True, from_schema=28, to_schema=28, data_changed=False),
        preservation=dict(submission_receipts=2, material_objects=1, external_digest_checked=True,
                          assignment_history_compared=True, closure_history_compared=True, identity_history_compared=True,
                          seat_history_compared=True, submission_history_compared=True),
        rollback=dict(transition=ops_release.REVERSE, program_only=True, stale_backup_blocked=True,
                      configured_files_and_databases_equal=True, new_backup_verified=True, resubmission_preserved=True,
                      latest_and_best_exports_verified=True, draft_materials_and_mfa_verified=True,
                      backup_checks=2, submission_sources_verified=3, latest_score=60, previous_best=100))


@pytest.mark.parametrize("group,key,value", [
    (None, "admin_readiness_checked", False), (None, "short_lived_certificate_warnings", 1),
    (None, "partial_backup_refused_at_prepare", False), (None, "rollback_rejected_legacy_backup_exclusions", False),
    ("preservation", "identity_history_compared", False), ("preservation", "closure_history_compared", False),
    ("rollback", "submission_sources_verified", 2), ("rollback", "new_backup_verified", False),
    ("rollback", "program_only", False), ("rollback", "transition", ops_release.TRANSITION),
    ("rollback", "latest_score", 100), ("rollback", "previous_best", 60),
    ("rollback", "configured_files_and_databases_equal", False), ("rollback", "backup_checks", 1),
    ("rollback", "latest_and_best_exports_verified", False), ("rollback", "stale_backup_blocked", False),
    ("schema", "data_changed", True),
])
def test_receipt_requires_complete_rollback(round_trip, group, key, value):
    vm.check_round_trip(round_trip, "standard")
    (round_trip[group] if group else round_trip)[key] = value
    with pytest.raises(ValueError, match="program rollback"):
        vm.check_round_trip(round_trip, "standard")


def test_receipt_requires_the_same_endpoints_after_program_rollback(round_trip):
    with pytest.raises(ValueError, match="program rollback"):
        vm.check_round_trip(round_trip, "google")
    round_trip["local_google_config_checked"] = True
    vm.check_round_trip(round_trip, "google")
    checks = round_trip["routes"][-1]["https"]
    checks["different"] = checks.pop("student_portal")
    with pytest.raises(ValueError, match="route checks"):
        vm.check_round_trip(round_trip, "google")


@pytest.mark.parametrize("previous,current,number", [(ux_release, ops_release, 51), (ops_release, menu_release, 52),
                                                      (menu_release, access_release, 53),
                                                      (access_release, fit_release, 54)])
def test_offline_upgrade_stages_exact_pair_and_guest_command(tmp_path, monkeypatch, previous, current, number):
    # No VM, program installation or subprocess. These are just opaque test payloads.
    field = tmp_path / vm.ROOM / (vm.ROOM + ".zip")
    field.parent.mkdir()
    with ZipFile(field, "x") as bundle:
        bundle.writestr(f"{vm.ROOM}/arm64/{vm.ROOM}-arm64.zip", b"grader")
        bundle.writestr(f"{vm.ROOM}/offline/google/ubuntu-arm64.zip", b"dependencies")
    monkeypatch.setitem(vm.inputs.__globals__, "FIELD_SHA", sha256(field.read_bytes()).hexdigest())
    before = tmp_path / "server"
    before.mkdir()
    update = tmp_path / "update.zip"
    pair = {}
    for release in (previous, current):
        monkeypatch.setattr(release, "ARCHIVES", {})
    with ZipFile(update, "x") as kit:
        for tool in ("classroom.py", "maintain.py"):
            kit.writestr(tool, tool.encode())
            pair[f"maintenance/{tool}"] = sha256(tool.encode()).hexdigest()
        for edition in ("standard", "google"):
            old, new = (f"{release.VERSION}/{edition}".encode() for release in (previous, current))
            (before / f"{edition}.tar.gz").write_bytes(old)
            kit.writestr(f"server/{edition}.tar.gz", new)
            previous.ARCHIVES[edition] = pair[f"before/{edition}.tar.gz"] = sha256(old).hexdigest()
            current.ARCHIVES[edition] = pair[f"maintenance/server/{edition}.tar.gz"] = sha256(new).hexdigest()
    pin = sha256(update.read_bytes()).hexdigest()
    options = {f"before{number - 1}": before, "upgrade_sha": pin}
    target = tmp_path / "input.tar"
    if number >= 53:
        # Two valid server archives do not authenticate the enclosing tools.
        with pytest.raises(ValueError, match=f"issued .{number} update"):
            vm.inputs(target, tmp_path, update, **options)
        assert not target.exists()
        monkeypatch.setitem(current.DELIVERIES, current.UPDATE, pin)
    expected = vm.inputs(target, tmp_path, update, **options)
    with tarfile.open(target) as files:
        manifest = files.extractfile("SHA256SUMS").read().decode().splitlines()
        assert len(files.getnames()) == len(set(files.getnames())) == len(manifest) + 1
        for line in manifest:
            digest, path = line.split("  ")
            assert sha256(files.extractfile(path).read()).hexdigest() == digest
        for edition, pins in expected.items():
            assert pins["before"] == previous.ARCHIVES[edition] and pins["after"] == current.ARCHIVES[edition]
            assert pins["transition"] == current.TRANSITION
        assert files.extractfile("tests/isolated/operations_round_trip.py")
        assert files.extractfile("scripts/portal_update/ops_release.py")
        trial = files.extractfile("fast_update_trial").read().decode()
        assert '--before "$HOME/before"' in trial and f"--guided --portal{number})" in trial
        assert "Autograde-Setup.pyz" not in trial
        assert ("scripts/portal_update/menu_release.py" in files.getnames()) is (number >= 52)
        assert ("scripts/portal_update/access_release.py" in files.getnames()) is (number >= 53)
        assert ("scripts/portal_update/fit_release.py" in files.getnames()) is (number >= 54)
        assert ("tests/isolated/check_menu_fit_assets.py" in files.getnames()) is (number >= 54)
        assert ("portal-pair.sha256" in files.getnames()) is (number >= 52)
        assert ("sha256sum -c portal-pair.sha256" in trial) is (number >= 52)
        if number >= 52:
            lines = files.extractfile("portal-pair.sha256").read().decode().splitlines()
            assert sorted(lines) == sorted(f"{digest}  {path}" for path, digest in pair.items())
    (before / "google.tar.gz").write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="portal archive for google"):
        vm.inputs(tmp_path / "bad.tar", tmp_path, update, **options)
    with pytest.raises(ValueError, match="Choose one"):
        vm.portal_upgrade(update, pin, portal51=True, portal52=True)


@pytest.mark.parametrize("key", ["EXAMPLES", "PAYLOADS", "MANIFESTS"])
def test_web_only_pair_rejects_inconsistent_pins_before_reading_zip(tmp_path, monkeypatch, key):
    index = "google" if key == "MANIFESTS" else ("google", 53)
    value = menu_release.MANIFESTS["google"] if key == "MANIFESTS" else "0" * 64
    monkeypatch.setitem(getattr(access_release, key), index, value)
    with pytest.raises(ValueError, match="web-only transition"):
        vm.portal_upgrade(tmp_path / "absent", access_release.DELIVERIES[access_release.UPDATE], portal53=True)


@pytest.mark.parametrize("key", ["WHEEL", "MANIFESTS", "PAYLOADS", "EXAMPLES"])
def test_fit_pair_requires_new_python_and_web_without_example_change(tmp_path, monkeypatch, key):
    if key == "WHEEL":
        monkeypatch.setattr(fit_release, key, access_release.WHEEL)
    elif key == "MANIFESTS":
        monkeypatch.setitem(fit_release.MANIFESTS, "google", access_release.MANIFESTS["google"])
    else:
        old = access_release.PAYLOADS["google", 53] if key == "PAYLOADS" else "0" * 64
        monkeypatch.setitem(getattr(fit_release, key), ("google", 54), old)
    with pytest.raises(ValueError, match="wheel and web transition"):
        vm.portal_upgrade(tmp_path / "absent", fit_release.DELIVERIES[fit_release.UPDATE], portal54=True)


def test_fit_round_trip_requires_installed_menu_evidence(round_trip):
    round_trip["rollback"]["transition"] = fit_release.REVERSE
    round_trip["lock_named_material_preserved"] = True
    with pytest.raises(ValueError, match="menu fit"):
        vm.check_round_trip(round_trip, "standard", transition=fit_release.TRANSITION)
    assets = dict(routes=3, python_menu=True, compact_css=True, instructor_js=True,
                  student_breadcrumb=True, materials_visit=True)
    round_trip["navigation"] = dict(fit_assets=assets)
    vm.check_round_trip(round_trip, "standard", transition=fit_release.TRANSITION)
    assets["student_breadcrumb"] = 1
    with pytest.raises(ValueError, match="menu fit"):
        vm.check_round_trip(round_trip, "standard", transition=fit_release.TRANSITION)


@pytest.mark.parametrize("previous,current", [(ops_release, menu_release), (menu_release, access_release)])
def test_menu_receipts_require_matching_rollback_and_lock_material_in_both_editions(tmp_path, previous, current):
    # Preserve the shape of actual .51 evidence. All new fields are synthetic.
    folder = vm.ROOT / "docs/testing/assets/ops51-update/ubuntu"
    reports, expected = {}, {}
    for edition in ("standard", "google"):
        report = json.loads((folder / f"{edition}.json").read_bytes())
        vm.check_round_trip(report, edition)
        del report["partial_backup_refused_at_prepare"], report["rollback_rejected_legacy_backup_exclusions"]
        expected[edition] = dict(transition=current.TRANSITION, before=previous.ARCHIVES[edition],
                                 after=current.ARCHIVES[edition], classroom_sha256="a" * 64,
                                 maintenance_sha256="b" * 64)
        report.update(expected[edition], lock_named_material_preserved=True)
        report["rollback"]["transition"] = current.REVERSE
        reports[edition] = report
    for bad in ({"lock_named_material_preserved": False}, {"clean_stops": 3},
                {"rollback": dict(reports["google"]["rollback"], transition=ops_release.REVERSE)},
                {"navigation": dict(reports["google"]["navigation"], same_course_menu=False)}, {}):
        raw = bytearray(4 << 20)
        log = ["Ubuntu 24.04", "FINISHED", "[VM] trial result 0", "STOP"]
        for offset, (edition, report) in enumerate(reports.items(), 1):
            data = json.dumps(dict(report, **bad) if edition == "google" else report).encode()
            raw[offset << 20:(offset << 20) + len(data)] = data
            log.append(f"{sha256(data).hexdigest()}  {edition}.json")
        (tmp_path / "guest.log").write_text("\n".join(log))
        (tmp_path / "report.raw").write_bytes(raw)
        if bad:
            with pytest.raises(ValueError, match="google"):
                vm.collect(tmp_path, upgrade_sha="f" * 64, expected=expected)
            assert not list(tmp_path.glob("*.json")) and not (tmp_path / "vm.txt").exists()
    vm.collect(tmp_path, upgrade_sha="f" * 64, expected=expected)
    assert "Update SHA-256 " + "f" * 64 in (tmp_path / "vm.txt").read_text()
    for edition, report in reports.items():
        assert json.loads((tmp_path / f"{edition}.json").read_bytes()) == report
