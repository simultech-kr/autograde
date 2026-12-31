"""Regression tests for the isolated .62 new server and detached recovery trial."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu VM evidence uses private POSIX paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import fresh_arm64 as trial
finally:
    sys.path[:] = original


def test_fresh_driver_consumes_the_new_media_without_running_an_updater():
    inputs = dict(trial._fixtures())
    shell = inputs["fast_update_trial"]
    subprocess.run(["bash", "-n"], input=shell, check=True)
    assert b'Autograde-Classroom-R10.49.62-$edition-ubuntu-arm64.zip' in shell
    assert b"Autograde-Server-" not in shell and b"field/prepare.pyz" not in shell
    assert b'"$exercise" install --media' in shell
    assert b'"$exercise" update' not in shell
    assert b'reply["release"] == "R10.49.62"' in inputs["tests/isolated/final_guest.py"]
    installation = inputs["tests/isolated/ide_vm_install.py"]
    for text in (b"_probe(path, web, 62)", b"args.media, work, 62", b"detached.seal(", b"detached.restore("):
        assert text in installation
    for name, data in inputs.items():
        if name.endswith(".py"):
            compile(data, name, "exec")


def _row(edition):
    row = trial.expected(edition)
    row["elapsed_seconds"] = 42.1
    return row


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_pinned_inputs_and_refusals(edition):
    old = trial.gate.expected(edition, "final", 61)
    receipt = _row(edition)
    assert receipt["checked_files"] == old["checked_files"]
    assert receipt["classroom"]["sha256"] == trial.package(edition)["sha256"]
    assert receipt["portal_and_api_history"] == [60, 100, 60]
    assert receipt["detached"]["original_unreadable_during_recovery"]
    assert not receipt["detached"]["latest_data_compared"]
    assert receipt["detached"]["tool_sha256"] != old["detached"]["tool_sha256"]
    assert all(s["receipt_recovery_enabled"] for s in receipt["account_checks"]["starts"])
    before = deepcopy(receipt)
    assert trial.refusals(edition, receipt) == len(trial.ALTERATIONS) >= 40
    assert receipt == before
    assert old == trial.gate.expected(edition, "final", 61)
    receipt["secret"] = "unexpected extra field"
    with pytest.raises(ValueError):
        trial.refusals(edition, receipt)


@pytest.fixture
def raw_guest(tmp_path, monkeypatch):
    output = tmp_path.resolve()
    output.chmod(0o700)
    home = output / trial.MODE
    home.mkdir(mode=0o700)
    listing = b"b" * 64 + b"  media/trial.zip\n"
    monkeypatch.setattr(trial, "INPUT_PIN", sha256(listing).hexdigest())
    monkeypatch.setattr(trial, "manifest", lambda media: listing)
    (home / "staged.sha256").write_bytes(listing)
    lines = ['PRETTY_NAME="Ubuntu 24.04.5 LTS"', 'media/trial.zip: OK', 'v26.15.1',
             'Python 3.12.3', 'Linux 6.8.0 aarch64']
    payload = bytearray(trial.arm.run.DISK_SIZE)
    payload[:10] = b"1234567890"
    for offset, ed in enumerate(("standard", "google"), 1):
        row = json.dumps(_row(ed), sort_keys=True).encode()
        position = offset << 20
        payload[position:position+len(row)] = row
        lines += ["START " + ed, sha256(row).hexdigest() + "  " + ed + ".json", "CLEAN " + ed]
    lines += ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"]
    (home / "guest.log").write_text("\n".join(lines) + "\n")
    (home / "report.raw").write_bytes(payload)
    trial.verify(home, listing, create=True)
    return home


def _snapshot(home):
    return {p.name: (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest()) for p in home.iterdir()}


def test_recheck_does_not_cross_legacy_pins_or_change_its_inputs(raw_guest, monkeypatch):
    monkeypatch.syspath_prepend(str(trial.HERE))
    before = _snapshot(raw_guest)
    records = trial.recheck(None, raw_guest.parent)
    assert records["mode"] == "fresh-final" and records["release"] == "R10.49.62"
    assert not records["production_approved"] and not records["external_google_account_tested"]
    assert records["malformed_reports_rejected"] == {"standard": 40, "google": 40}
    assert before == _snapshot(raw_guest)
    assert trial.gate.input_pin(61, "final") != trial.INPUT_PIN
    assert trial.gate.input_pin(62, "update") != trial.INPUT_PIN
    assert trial.gate.input_pin(62, "capacity40") != trial.INPUT_PIN
    with pytest.raises(ValueError):
        trial.gate.input_pin(62, "final")


@pytest.mark.parametrize("name", ["report.raw", "guest.log", "staged.sha256", "standard.json", "verified.json",
                                  "root.img", "input.tar"])
def test_incomplete_recheck_preserves_all_evidence(raw_guest, name):
    with (raw_guest / name).open("ab") as stream:
        stream.write(b"changed")
    before = _snapshot(raw_guest)
    with pytest.raises((ValueError, OSError)):
        trial.recheck(None, raw_guest.parent)
    assert before == _snapshot(raw_guest)


def test_unknown_input_set_cannot_be_staged(monkeypatch):
    monkeypatch.setattr(trial, "inventory", lambda media, packages: [("file", b"changed")])
    with pytest.raises(ValueError, match="Review fresh"):
        trial.manifest(None)
    monkeypatch.setattr(trial, "inventory", lambda media, packages: [("file", b"a"), ("file", b"b")])
    with pytest.raises(ValueError, match="Repeated"):
        trial.manifest(None)


def test_actual_media_includes_only_both_new_classrooms_and_the_final_tool():
    source = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not source:
        pytest.skip("Requires original evaluation media")
    raw = trial.manifest(Path(source).resolve(strict=True))
    pins = trial.gate.base._sums(raw, trial.INPUT_PIN)
    media = {k: v for k, v in pins.items() if k.startswith("media/")}
    assert media == {"media/Autograde-Continuity.pyz": trial.TOOL_PIN, **{
        "media/" + trial.package(ed)["name"]: trial.package(ed)["sha256"]
        for ed in ("standard", "google")
    }}
    assert not {"arm64.zip", "deps.zip"} & pins.keys()


@pytest.mark.parametrize("fault", ["media", "negative", "replaced", None])
def test_clone_is_retained_until_rechecking_originals_and_rejections(tmp_path, monkeypatch, fault):
    parent = tmp_path.resolve()
    base, home = parent / "base", parent / "trial"
    base.mkdir(mode=0o700)
    checks = []

    def listing(media, tar=None, packages=None):
        if tar is None and fault == "media":
            return b"changed"
        return b"original"

    def guest(base_path, folder, on_staged):
        assert base_path == base and folder == home
        for name in trial.arm.run.ASSETS:
            (home / name).write_bytes(b"clone")
        on_staged()
        (home / "report.raw").write_bytes(b"keep")

    def compare(folder, original):
        assert (folder, original) == (home, b"original")
        checks.append(True)
        if fault == "negative":
            raise ValueError("malformed receipt accepted")
        if fault == "replaced":
            (folder / "input.tar").rename(folder / "prior.tar")
            (folder / "input.tar").write_bytes(b"preserve")

    monkeypatch.setattr(trial, "manifest", listing)
    monkeypatch.setattr(trial.arm.run, "boot_arm", guest)
    monkeypatch.setattr(trial, "verify", lambda *args, **kwargs: None)
    monkeypatch.setattr(trial, "confirmed", compare)
    if fault:
        with pytest.raises(ValueError):
            trial.boot(base, home, parent)
        assert all((home / name).exists() for name in (*trial.arm.run.ASSETS, "input.tar"))
    else:
        size = trial.boot(base, home, parent)
        assert size > 5 * len(trial.arm.run.ASSETS)
        assert not any((home / name).exists() for name in (*trial.arm.run.ASSETS, "input.tar"))
    assert (home / "report.raw").read_bytes() == b"keep"
    assert len(checks) == (0 if fault == "media" else 1)


@pytest.mark.parametrize("outcome", ["passed", "failed", "changed"])
def test_disposable_base_removed_only_after_successful_recheck(tmp_path, monkeypatch, outcome):
    root = tmp_path.resolve()
    media, output = root / "originals", root / "trial"
    media.mkdir()
    node = media / "node.tgz"
    node.write_bytes(b"original")

    def provision(script, cpu, base, flag, source):
        assert (script, cpu, flag, source) == ("practice/prepare.py", "arm64", "--node", node)
        vm = base / "autograde-classroom.Trial1"
        vm.mkdir(parents=True)
        for name in trial.plan.BASE_FILES:
            path = base / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(str(vm).encode() if name == "path" else b"fixture")
        for name in trial.arm.run.ASSETS:
            (vm / name).write_bytes(b"scratch")

    def boot(base, home, source):
        assert source == media and home == output / trial.MODE
        home.mkdir()
        (home / "report.raw").write_bytes(b"guest")
        if outcome == "changed":
            (base / "unrecognized").write_bytes(b"preserve")
        return 321

    def recheck(source, directory):
        assert source == media and directory == output
        assert len(list(output.glob("work-*/base/*/root.img"))) == 1
        if outcome == "failed":
            raise ValueError("trial failed")
        return dict(ok=True, production_approved=False)

    monkeypatch.setattr(trial, "manifest", lambda _: b"fixture")
    monkeypatch.setattr(trial.plan, "_command", provision)
    monkeypatch.setattr(trial, "boot", boot)
    monkeypatch.setattr(trial, "recheck", recheck)
    if outcome == "passed":
        trial.rehearse(media, output, node)
        assert not list(output.glob("work-*"))
        record = json.loads((output / "summary.json").read_bytes())
        assert record["scratch_removed"] is True and record["clone_and_input_bytes"] == 321
        assert record["temporary_file_bytes"] == record["base_bytes"] + 321
    else:
        with pytest.raises(ValueError):
            trial.rehearse(media, output, node)
        assert len(list(output.glob("work-*/base/*/root.img"))) == 1
        assert not (output / "summary.json").exists()
    assert (output / trial.MODE / "report.raw").read_bytes() == b"guest"
    assert node.read_bytes() == b"original"


def test_retained_receipts_match_guest_inputs_and_fresh_policy():
    folder = ROOT / "docs/testing/assets/fresh79-arm"
    hashes = trial.gate.base._sums((folder / "SHA256SUMS").read_bytes())
    assert set(hashes) == {"standard.json", "google.json", "verified.json", "staged.sha256",
                           "negative.json", "storage.json"}
    for name, digest in hashes.items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest
    verified = json.loads((folder / "verified.json").read_bytes())
    assert verified["release"] == "R10.49.62" and verified["mode"] == trial.MODE
    assert verified["ok"] is True and verified["production_approved"] is False
    assert verified["inputs_sha256"] == hashes["staged.sha256"] == trial.INPUT_PIN
    assert verified["browser_tested"] is False and verified["external_google_account_tested"] is False
    negative = json.loads((folder / "negative.json").read_bytes())
    assert negative["fields_checked"] == sorted(trial.ALTERATIONS)
    assert negative["total_rejected"] == 2 * len(trial.ALTERATIONS)
    for edition in ("standard", "google"):
        name = edition + ".json"
        assert verified["receipts"][name] == hashes[name]
        row = json.loads((folder / name).read_bytes())
        assert negative["rejected_per_edition"][edition] == trial.refusals(edition, row)
    storage = json.loads((folder / "storage.json").read_bytes())
    assert storage["scratch_removed"] is True and storage["physical_total_measured"] is False
    assert storage["measured_total_bytes"] == sum(storage["temporary_file_bytes"].values())
