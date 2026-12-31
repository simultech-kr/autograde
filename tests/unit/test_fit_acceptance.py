"""Offline controls for the .54 acceptance gate. All generated trials live in tmp_path."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import shutil
import sys
from types import SimpleNamespace

import pytest


if sys.platform == "win32":
    pytest.skip("The institutional media gate requires POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
gate = SimpleNamespace(**run_path(str(ROOT / "tests/isolated/check_fit_release.py")))
release, prior = gate.release, gate.prior
SAMPLE = ROOT / "docs/testing/assets/access53"
TOOLS = {key: sha256(key.encode()).hexdigest() for key in ("classroom", "maintain")}
PAGES = {f"Autograde-Server-{release.VERSION}-{ed}-macos-arm64.zip": sha256(ed.encode()).hexdigest()
         for ed in gate.base.EDITIONS}


def _staging(folder, update, kits):
    if update:
        digest = release.DELIVERIES[release.UPDATE]
        lines = ["Update SHA-256 " + digest]
        pair = "".join(f"{prior.ARCHIVES[ed]}  before/{ed}.tar.gz\n"
                       f"{release.ARCHIVES[ed]}  maintenance/server/{ed}.tar.gz\n" for ed in gate.base.EDITIONS)
        pair += "".join(f"{pin}  maintenance/{name}.py\n" for name, pin in TOOLS.items())
        inputs = {"update.zip": digest, "portal-pair.sha256": sha256(pair.encode()).hexdigest(),
                  "portal-update.sha256": sha256((digest + "  update.zip\n").encode()).hexdigest(),
                  **{f"before/{ed}.tar.gz": prior.ARCHIVES[ed] for ed in gate.base.EDITIONS}}
    else:
        lines = ["Setup tool SHA-256 " + release.SETUP_PIN]
        lines.extend(f"{ed} compact ZIP SHA-256 " + kits[f"Autograde-Compact-{ed}-ubuntu-arm64.zip"]
                     for ed in gate.base.EDITIONS)
        lines.append("Operations tool SHA-256 " + release.OPERATIONS_PIN)
        inputs = {"docs/testing/assets/compact54/SHA256SUMS": release.SUMS_PIN,
                  "kits/SHA256SUMS": release.SUMS_PIN, "kits/START.html": kits["START.html"],
                  "Autograde-Setup.pyz": release.SETUP_PIN, "Autograde-Operate.pyz": release.OPERATIONS_PIN,
                  "setup.sha256": sha256((release.SETUP_PIN + "\n").encode()).hexdigest(),
                  "operations.sha256": sha256((release.OPERATIONS_PIN + "\n").encode()).hexdigest(),
                  **{"kits/" + name: pin for name, pin in kits.items() if name.endswith("-ubuntu-arm64.zip")}}
    inputs["tests/isolated/check_menu_fit_assets.py"] = gate.VM_CHECKER_SHA
    script = "scripts/portal_update/fit_release.py"
    inputs[script] = sha256((ROOT / script).read_bytes()).hexdigest()
    (folder / "staged.sha256").write_text("".join(f"{pin}  {name}\n" for name, pin in inputs.items()))
    lines += ['PRETTY_NAME="Ubuntu 24.04.5 LTS"', "Linux 6.8 aarch64", "v26.15.1", "Python 3.12.3"]
    lines += [f"{sha256((folder / name).read_bytes()).hexdigest()}  {name}" for name in ("standard.json", "google.json")]
    (folder / "vm.txt").write_text("\n".join(lines + ["FINISHED", "[VM] trial result 0", "STOP"]))


@pytest.fixture
def receipts(tmp_path, monkeypatch):
    # Retain the previous release's detailed HTTPS observations as test data.
    # No generated receipt from these tests is real .54 installation evidence.
    root = tmp_path.resolve() / "docs/testing/assets/portal54"
    caches = {v.VERSION: gate.base._compact(v) for v in (prior, release)}
    kits = caches[release.VERSION]
    for scope in ("mac-new", "mac-update", "ubuntu-new", "ubuntu-update"):
        mac, update = scope.startswith("mac"), scope.endswith("update")
        folder = root / scope
        folder.mkdir(parents=True)
        for ed in gate.base.EDITIONS:
            row = json.loads((SAMPLE / scope / f"{ed}.json").read_bytes())
            nav = row["navigation"]
            nav["fit_assets"] = gate.FIT_ASSETS
            if mac:
                menu = nav["installed_menu"]
                menu.update(faculty_fit=dict(settings_sizes=[[1366, 768], [1101, 640], [1280, 720]], settings_checks=6,
                                             results_heights=[340, 320], current_visible=True, page_scroll_px=0,
                                             manual_scroll_retained=True),
                            student_fit=dict(widths=[320, 640, 641, 660, 680, 701, 768, 830, 1101, 1366],
                                             display_names=2, simulated_labels=True, layouts=60, shifted=0))
            if update:
                row.update(transition=release.TRANSITION, before=prior.ARCHIVES[ed], after=release.ARCHIVES[ed],
                           maintenance_sha256=TOOLS["maintain"], classroom_sha256=TOOLS["classroom"])
                row["rollback"]["transition"] = release.REVERSE
                if mac:
                    cached = prior.VERSION if ed == "standard" else release.VERSION
                    row.update(cache_release=cached, update_sha256=release.DELIVERIES[release.UPDATE],
                               offline_sha256=caches[cached][f"Autograde-Compact-{ed}-macos-arm64.zip"])
            else:
                row.update(release=release.VERSION, tool_sha256=release.SETUP_PIN, operations_sha256=release.OPERATIONS_PIN,
                           server_sha256=release.ARCHIVES[ed], wheel_sha256=release.WHEEL,
                           kit_sha256=kits[f"Autograde-Compact-{ed}-{row['target']}.zip"],
                           page_sha256=PAGES.get(f"Autograde-Server-{release.VERSION}-{ed}-{row['target']}.zip"))
            (folder / f"{ed}.json").write_text(json.dumps(row))
        if not mac:
            _staging(folder, update, kits)
    (root / "compact-linux").mkdir()
    for arch in ("arm64", "amd64"):
        name = f"compact-linux/{arch}.json"
        row = json.loads((SAMPLE / name).read_bytes())
        row["release"] = release.VERSION
        for ed, details in row["editions"].items():
            details.update(release=release.VERSION, server_sha256=release.ARCHIVES[ed], wheel_sha256=release.WHEEL,
                           token_sha256=gate.TOKEN_SHA, kit_sha256=kits[f"Autograde-Compact-{ed}-ubuntu-{arch}.zip"],
                           fit_assets=gate.FIT_ASSETS)
        (root / name).write_text(json.dumps(row))
    monkeypatch.setattr(gate.base, "_read_media", lambda *_: (PAGES, TOOLS))
    return root


def test_portable_matrix_and_false_claims(receipts):
    output = receipts / "acceptance.json"
    args = ["--evidence", str(receipts), "--server", "server", "--update", "update", "--output", str(output)]
    gate.main(args)
    data = json.loads(output.read_bytes())
    assert data["ok"] is data["synthetic"] is True
    assert data["release"] == "R10.49.54" and data["tested_targets"] == ["macos-arm64", "ubuntu-arm64"]
    assert data["compact_targets"] == ["ubuntu-arm64", "ubuntu-amd64"]
    assert data["upgrades"] == data["program_rollbacks"] == data["fresh_installs"] == data["verified_restores"] == 4
    assert data["compact_builds"] == data["mac_browser_trials"] == 4 and data["fit_assets_verified"] == 12
    assert data["student_layouts_per_trial"] == 60 and data["short_settings_checks_per_trial"] == 6
    assert data["access_transitions_per_trial"] == 24 and data["simulated_course_names"] is True
    assert all(data[key] is False for key in ("actual_student_data_used", "production_approved", "signed",
               "redistribution_approved", "license_review_complete", "ubuntu_vm_browser_tested",
               "ubuntu_vm_fault_injection", "external_google_account_tested", "compact_services_started",
               "compact_install_network"))
    assert str(receipts) not in output.read_text() and len(data["evidence_sha256"]) == 14
    for name, pin in data["evidence_sha256"].items():
        assert sha256((receipts / name).read_bytes()).hexdigest() == pin
    with pytest.raises(SystemExit):
        gate.main(args)


@pytest.mark.parametrize("name,key,value", [
    ("mac-new/google", "release", prior.VERSION),
    ("mac-new/google", "wheel_sha256", prior.WHEEL),
    ("mac-new/google", "navigation.installed_menu.faculty_fit.settings_sizes", [[1366, 768]]),
    ("mac-new/google", "navigation.installed_menu.faculty_fit.current_visible", 1),
    ("mac-new/google", "navigation.installed_menu.faculty_fit.manual_scroll_retained", False),
    ("mac-new/google", "navigation.installed_menu.faculty_fit.page_scroll_px", 1),
    ("mac-new/google", "navigation.installed_menu.student_fit.simulated_labels", False),
    ("mac-update/standard", "navigation.installed_menu.student_fit.widths", [640, 641]),
    ("mac-update/standard", "navigation.installed_menu.student_fit.shifted", False),
    ("mac-update/standard", "navigation.installed_menu.student_fit.layouts", 59),
    ("mac-update/standard", "navigation.installed_menu.access.restricted_links_hidden", False),
    ("mac-update/standard", "navigation.installed_menu.access.transitions", 12),
    ("mac-update/standard", "rollback.transition", prior.REVERSE),
    ("mac-update/standard", "navigation.fit_assets.python_menu", False),
    ("mac-update/standard", "operator_status", {}),
    ("ubuntu-new/google", "navigation.fit_assets.compact_css", 1),
    ("ubuntu-new/google", "navigation.fit_assets.materials_visit", False),
    ("ubuntu-new/google", "previous_ide_session_revoked", False),
    ("ubuntu-new/google", "production_approved", 0),
    ("ubuntu-update/standard", "before", release.ARCHIVES["standard"]),
    ("ubuntu-update/standard", "rollback.program_only", False),
    ("ubuntu-update/standard", "preservation.submission_receipts", 3),
    ("ubuntu-update/standard", "interruption_recovery", True),
    ("compact-linux/amd64", "production_approved", True),
    ("compact-linux/amd64", "editions.standard.fit_assets.routes", 2),
    ("compact-linux/amd64", "editions.google.permission_slots_checked", 1),
    ("compact-linux/arm64", "started", True),
    ("compact-linux/arm64", "install_network", True),
    ("compact-linux/arm64", "editions.google.machine", "x86_64"),
    ("compact-linux/arm64", "editions.google.fit_assets.student_breadcrumb", False),
    ("compact-linux/arm64", "editions.standard.token_sha256", "da" * 32),
])
def test_inconsistent_trial_is_rejected(receipts, name, key, value):
    path = receipts / (name + ".json")
    child = row = json.loads(path.read_bytes())
    *parts, end = key.split(".")
    for part in parts:
        child = child[part]
    child[end] = value
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError, match=name):
        gate.check(receipts, None, None)


@pytest.mark.parametrize("file,marker", [
    ("ubuntu-new/staged.sha256", "docs/testing/assets/compact54/SHA256SUMS"),
    ("ubuntu-new/staged.sha256", gate.VM_CHECKER_SHA),
    ("ubuntu-update/staged.sha256", "tests/isolated/check_menu_fit_assets.py"),
    ("ubuntu-update/staged.sha256", "scripts/portal_update/fit_release.py"),
    ("ubuntu-update/vm.txt", "Ubuntu 24.04"),
    ("ubuntu-new/vm.txt", "  google.json"),
])
def test_vm_receipts_require_real_inputs_and_output_paths(receipts, file, marker):
    path = receipts / file
    raw = path.read_text()
    assert marker in raw
    path.write_text(raw.replace(marker, "ab" * 32 if marker == gate.VM_CHECKER_SHA else "missing"))
    with pytest.raises(ValueError, match="Ubuntu"):
        gate.check(receipts, None, None)


@pytest.mark.parametrize("file", ["setup.json", "operations.json", "build.json", "delivery.sha256", "SHA256SUMS"])
def test_report_uses_the_actual_compact_documentation(tmp_path, monkeypatch, file):
    assert gate.COMPACT == ROOT / "docs/testing/assets/compact54"
    assert len(gate._catalog()) == 7
    target = tmp_path.resolve() / "compact54"
    shutil.copytree(gate.COMPACT, target)
    path = target / file
    if file.endswith(".json"):
        row = json.loads(path.read_bytes())
        row["production_approved"] = 0
        path.write_text(json.dumps(row))
    else:
        path.write_bytes(path.read_bytes() + b"\n")
    monkeypatch.setitem(gate._catalog.__globals__, "COMPACT", target)
    with pytest.raises(ValueError):
        gate._catalog()


def test_operator_result_checks_both_release_tools_and_rejection(receipts):
    path = receipts / "mac-update/standard.json"
    row = json.loads(path.read_bytes())
    name = "Autograde-Compact-standard-macos-arm64.zip"
    status = {"release": release.VERSION, "kit_sha256": gate.base._compact(release)[name],
              "operations_sha256": release.OPERATIONS_PIN, "code": "ready", "routes_per_scope": 8,
              "rejected_kit_sha256": gate.base._compact(prior)[name], "rejected_code": "integrity"}
    row["operator_status"] = dict(upgraded=status, rolled_back=dict(
        release=prior.VERSION, operations_sha256=prior.OPERATIONS_PIN, kit_sha256=gate.base._compact(prior)[name],
        code="ready", routes_per_scope=8))
    path.write_text(json.dumps(row))
    assert gate.check(receipts, None, None)["ok"] is True
    status["rejected_kit_sha256"] = status["kit_sha256"]
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="rejected_kit_sha256"):
        gate.check(receipts, None, None)


@pytest.mark.parametrize("defect", ["duplicate", "missing", "symlink", "unknown_key"])
def test_invalid_linux_record_never_writes_an_acceptance(receipts, defect):
    path = receipts / "compact-linux/amd64.json"
    if defect == "duplicate":
        path.write_text('{"started":true,' + path.read_text()[1:])
    elif defect == "missing":
        path.unlink()
    elif defect == "symlink":
        path.rename(path.with_suffix(".backup"))
        path.symlink_to(path.with_suffix(".backup"))
    else:
        path.write_text('{"extra":false,' + path.read_text()[1:])
    output = receipts / "acceptance.json"
    with pytest.raises(SystemExit):
        gate.main(["--evidence", str(receipts), "--server", "s", "--update", "u", "--output", str(output)])
    assert not output.exists()
