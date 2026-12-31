"""Host-only staging and evidence tests. No VM is started or server restored here."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import portal_update
from scripts.portal_update import ops_release


ROOT = Path(__file__).resolve().parents[2]
vm = SimpleNamespace(**run_path(str(ROOT / "tests/isolated/classroom_vm/fast_update.py")))
EDITIONS = ("standard", "google")
OPERATIONS = sha256(b"test operations").hexdigest()


def _media(tmp_path, monkeypatch, release):
    folder = tmp_path.resolve()
    wheel = sha256(b"test wheel").hexdigest()
    servers = {}
    for name, raw in (("setup.pyz", b"test setup"), ("operations.pyz", b"test operations"),
                      ("START.html", b"test selector")):
        (folder / name).write_bytes(raw)
    for edition in EDITIONS:
        payload = f"test {edition} {release}".encode()
        servers[edition] = sha256(payload).hexdigest()
        manifest = dict(edition=edition, release=f"R10.49.{release}", target="ubuntu-arm64",
                        production_approved=False, wheel_sha256=wheel)
        with ZipFile(folder / f"Autograde-Compact-{edition}-ubuntu-arm64.zip", "x") as archive:
            archive.writestr("server.tar.gz", payload)
            archive.writestr("manifest.json", json.dumps(manifest))
    index = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir())).encode()
    target = folder / f"docs/testing/assets/compact{release}/SHA256SUMS"
    target.parent.mkdir(parents=True)
    target.write_bytes(index)
    (folder / "SHA256SUMS").write_bytes(index)
    monkeypatch.setitem(vm.setup_inputs.__globals__, "ROOT", folder)
    if release == 51:
        monkeypatch.setattr(ops_release, "ARCHIVES", servers)
        monkeypatch.setitem(vm.setup_inputs.__globals__, "COMPACT_SUMS", sha256(index).hexdigest())
    else:
        source = SimpleNamespace(ARCHIVES=servers, WHEEL=wheel, VERSION=f"R10.49.{release}",
                                 SUMS_PIN=sha256(index).hexdigest(), SETUP_PIN=sha256(b"test setup").hexdigest(),
                                 OPERATIONS_PIN=OPERATIONS)
        module = {52: "menu_release", 53: "access_release", 54: "fit_release"}[release]
        monkeypatch.setattr(portal_update, module, source, raising=False)
    return folder, folder / "setup.pyz", sha256(b"test setup").hexdigest()


@pytest.fixture
def media(tmp_path, monkeypatch):
    return _media(tmp_path, monkeypatch, 51)


@pytest.mark.parametrize("release", [51, 52, 53, 54])
def test_offline_guest_stages_only_selected_release(tmp_path, monkeypatch, release):
    folder, tool, pin = _media(tmp_path, monkeypatch, release)
    field = folder / vm.ROOM / (vm.ROOM + ".zip")
    field.parent.mkdir()
    with ZipFile(field, "x") as bundle:
        bundle.writestr(f"{vm.ROOM}/arm64/{vm.ROOM}-arm64.zip", b"grader")
        bundle.writestr(f"{vm.ROOM}/offline/google/ubuntu-arm64.zip", b"test dependencies")
    monkeypatch.setitem(vm.inputs.__globals__, "FIELD_SHA", sha256(field.read_bytes()).hexdigest())
    # Stub the guest's copied files only. No boot or installation occurs.
    scripts = (*vm.SCRIPTS, "portal_update/release", "portal_update/next_release", "portal_update/lab_release",
               "portal_update/ux_release", "portal_update/ops_release", "portal_update/menu_release",
               "portal_update/access_release", "portal_update/fit_release")
    tests = (*vm.TESTS, "check_setup_first_class", "operations_round_trip", "check_menu_fit_assets")
    for prefix, units in (("scripts/", scripts), ("tests/isolated/", tests)):
        for unit in units:
            path = folder / (prefix + unit + ".py")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"# fixture")
    path = folder / "input.tar"
    expected = vm.inputs(path, folder, folder, setup=(tool, pin),
                         operations=(folder / "operations.pyz", OPERATIONS), release=release)
    with tarfile.open(path) as tar:
        names = tar.getnames()
        assert [n for n in names if n.startswith("docs/")] == [f"docs/testing/assets/compact{release}/SHA256SUMS"]
        assert ("scripts/portal_update/menu_release.py" in names) is (release >= 52)
        assert ("scripts/portal_update/access_release.py" in names) is (release >= 53)
        assert ("scripts/portal_update/fit_release.py" in names) is (release >= 54)
        assert ("tests/isolated/check_menu_fit_assets.py" in names) is (release >= 54)
        assert b'operations+=(--release "$release")' in tar.extractfile("fast_update_trial").read()
        assert tar.extractfile("kits/SHA256SUMS").read() == (folder / "SHA256SUMS").read_bytes()
        for edition in EDITIONS:
            assert expected[edition]["release"] == f"R10.49.{release}"
            assert expected[edition]["operations_sha256"] == OPERATIONS
            payload = tar.extractfile(f"kits/Autograde-Compact-{edition}-ubuntu-arm64.zip").read()
            assert sha256(payload).hexdigest() == expected[edition]["kit_sha256"]


@pytest.mark.parametrize("failure", ["version", "server", "wheel", "index", "missing-tool", "unknown"])
def test_menu_trial_rejects_mismatched_pins(tmp_path, monkeypatch, failure):
    media = _media(tmp_path, monkeypatch, 52)
    source = portal_update.menu_release
    if failure == "version":
        source.VERSION = "R10.49.51"
    elif failure == "server":
        source.ARCHIVES["google"] = "a" * 64
    elif failure == "wheel":
        source.WHEEL = "b" * 64
    elif failure == "index":
        source.SUMS_PIN = "c" * 64
    extra = None if failure == "missing-tool" else (media[0] / "operations.pyz", OPERATIONS)
    with pytest.raises(ValueError):
        vm.setup_inputs(*media, {}.__setitem__, operations=extra, release=55 if failure == "unknown" else 52)


@pytest.mark.parametrize("tool", ["setup", "operations"])
@pytest.mark.parametrize("release", [53, 54])
def test_rehearsal_rejects_replaced_helper_even_with_matching_supplied_hash(tmp_path, monkeypatch, tool, release):
    folder, setup, setup_pin = _media(tmp_path, monkeypatch, release)
    operations = folder / "operations.pyz"
    (folder / (tool + ".pyz")).write_bytes(b"different tool")
    with pytest.raises(ValueError, match=f"pinned .{release}"):
        vm.setup_inputs(folder, setup, sha256(setup.read_bytes()).hexdigest(), {}.__setitem__, release=release,
                        operations=(operations, sha256(operations.read_bytes()).hexdigest()))


def test_stages_both_tools_only_for_replacement(media):
    folder, tool, pin = media
    files = {}
    setup = vm.setup_inputs(*media, files.__setitem__)
    assert "Autograde-Operate.pyz" not in files and "operations.sha256" not in files
    extra = (folder / "operations.pyz", OPERATIONS)
    replacement = vm.setup_inputs(*media, files.__setitem__, operations=extra)
    assert files["Autograde-Operate.pyz"] == b"test operations"
    assert files["operations.sha256"] == (OPERATIONS + "\n").encode()
    assert files["Autograde-Setup.pyz"] == tool.read_bytes()
    for edition in EDITIONS:
        assert replacement[edition] == dict(setup[edition], operations_sha256=OPERATIONS)
    with pytest.raises(ValueError, match="both setup"):
        vm.inputs(folder / "input.tar", folder, folder, operations=extra)
    assert not (folder / "input.tar").exists()


@pytest.mark.parametrize("invalid", ["wrong", "equal", "truncated", "symlink", "changed", "setup"])
def test_tool_mismatch_cannot_stage_either_program(media, invalid):
    folder, tool, pin = media
    other, digest = folder / "operations.pyz", OPERATIONS
    if invalid == "wrong":
        digest = "0" * 64
    elif invalid == "equal":
        other, digest = tool, pin
    elif invalid == "truncated":
        digest = digest[:-1]
    elif invalid == "symlink":
        (folder / "alias").symlink_to(other)
        other = folder / "alias"
    elif invalid == "changed":
        other.write_bytes(b"new payload")
    else:
        tool.write_bytes(b"new payload")
    staged = {}
    with pytest.raises(ValueError):
        vm.setup_inputs(*media, staged.__setitem__, operations=(other, digest))
    assert not staged


@pytest.fixture
def receipts():
    # Start with genuine first-install receipts. Replacement evidence is synthetic.
    folder = ROOT / "docs/testing/assets/first51/ubuntu"
    pair, expected = {}, {}
    for edition in EDITIONS:
        report = json.loads((folder / (edition + ".json")).read_bytes())
        expected[edition] = {k: report[k] for k in ("release", "target", "tool_sha256", "kit_sha256",
                                                   "server_sha256", "wheel_sha256")}
        vm.check_setup(report, edition, expected)
        expected[edition]["operations_sha256"] = OPERATIONS
        with pytest.raises(ValueError):
            vm.check_setup(report, edition, expected, replacement=True)
        pair[edition] = dict(report, restored=True, operations_sha256=OPERATIONS, restored_course_count=1,
                             status_sequence=["stopped", "https", "ready"] * 2, same_path_fresh_install=True,
                             bad_digest_rejected=True, wrong_confirmation_rejected=True, second_restore_rejected=True,
                             replacement_backup_verified=True, previous_ide_session_revoked=True,
                             restore_history_verified=True)
    return pair, expected


def test_fit_replacement_requires_fresh_install_menu_evidence(receipts):
    pair, expected = receipts
    report = pair["standard"]
    expected["standard"]["release"] = report["release"] = "R10.49.54"
    with pytest.raises(ValueError, match="menu fit"):
        vm.check_setup(report, "standard", expected, replacement=True)
    report["navigation"]["fit_assets"] = dict(routes=3, python_menu=True, compact_css=True,
                                              instructor_js=True, student_breadcrumb=True, materials_visit=True)
    vm.check_setup(report, "standard", expected, replacement=True)


@pytest.mark.parametrize("key,invalid", [
    ("operations_sha256", "f" * 64), ("restored", False), ("status_sequence", ["stopped", "https", "ready"]),
    ("restored_course_count", True), ("restored_course_count", 0), ("same_path_fresh_install", False),
    ("bad_digest_rejected", False), ("wrong_confirmation_rejected", False), ("second_restore_rejected", False),
    ("replacement_backup_verified", False), ("previous_ide_session_revoked", 1), ("restore_history_verified", False),
    ("portal_and_api_history", [60, 100]), ("previous_best", 60), ("routes", []), ("clean_stops", 1),
])
def test_incomplete_replacement_rejected(receipts, key, invalid):
    pair, expected = receipts
    report = pair["standard"]
    vm.check_setup(report, "standard", expected, replacement=True)
    with pytest.raises(ValueError):
        vm.check_setup(report, "standard", expected)
    report[key] = invalid
    with pytest.raises(ValueError):
        vm.check_setup(report, "standard", expected, replacement=True)
    del report[key]
    with pytest.raises(ValueError):
        vm.check_setup(report, "standard", expected, replacement=True)


def test_receipts_published_only_as_a_verified_pair(receipts, tmp_path):
    pair, expected = receipts
    for authorized in (False, True):
        log = ["Ubuntu 24.04", "FINISHED", "[VM] trial result 0", "STOP"]
        raw = bytearray(4 << 20)
        pair["google"]["previous_ide_session_revoked"] = authorized
        for offset, edition in enumerate(EDITIONS, 1):
            data = json.dumps(pair[edition]).encode()
            raw[offset << 20:(offset << 20) + len(data)] = data
            log.append(f"{sha256(data).hexdigest()}  {edition}.json")
        (tmp_path / "guest.log").write_text("\n".join(log))
        (tmp_path / "report.raw").write_bytes(raw)
        if not authorized:
            with pytest.raises(ValueError, match="replacement"):
                vm.collect(tmp_path, setup=True, expected=expected, replacement=True)
            assert not list(tmp_path.glob("*.json")) and not (tmp_path / "vm.txt").exists()
    vm.collect(tmp_path, setup=True, expected=expected, replacement=True)
    assert "Operations tool SHA-256 " + OPERATIONS in (tmp_path / "vm.txt").read_text()
    for edition in EDITIONS:
        assert json.loads((tmp_path / (edition + ".json")).read_bytes()) == pair[edition]
