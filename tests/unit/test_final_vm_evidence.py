"""Validate retained Ubuntu evidence and test the reader with synthetic disks."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pytest

if os.name != "posix":
    pytest.skip("VM evidence uses POSIX descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets"
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import check_amd64_final_backup as amd
    import first_class_negative as probes
    import first_class_verify as gate
    import ide_rehearsal as suite
finally:
    sys.path[:] = paths


def test_verify_cli_keeps_progress_out_of_json(monkeypatch, capsys, tmp_path):
    def verify(media, output, *, final_only, release):
        assert final_only and release == 61
        print("private progress")
        return {"final": {"rejected": 120}}

    monkeypatch.setattr(suite, "verify", verify)
    suite.print_verification(tmp_path, tmp_path, final_only=True)
    out, err = capsys.readouterr()
    assert json.loads(out) == {"final": {"rejected": 120}}
    assert "private progress" in err


def test_final_requires_its_own_release_and_manifest():
    assert gate.base._digest(gate.input_pin(61, "final"))
    assert gate.input_pin(61, "final") not in gate.IDE_INPUTS.values()
    for release in range(56, 61):
        with pytest.raises(ValueError):
            gate.input_pin(release, "final")
        with pytest.raises(ValueError):
            gate.expected("standard", "final", release)


def test_published_ubuntu_evidence_only_contains_verified_aggregates():
    folder = ASSETS / "ubuntu-dr71"
    index = gate.base._sums((folder / "SHA256SUMS").read_bytes())
    assert set(index) == {"verified.json", "standard.json", "google.json", "negative.json",
                          "amd64.json", "copy.json", "delivery.json"}
    assert set(index) | {"SHA256SUMS"} == {path.name for path in folder.iterdir()}
    records = {}
    for file, digest in index.items():
        raw = (folder / file).read_bytes()
        assert sha256(raw).hexdigest() == digest
        assert not any(key in raw for key in (b"/home/", b"/Users/", b"/tmp/", b"snapshot_id", b"Bearer ",
                                             b"Set-Cookie:", b"access_token", b"client_secret"))
        records[file] = json.loads(raw, object_pairs_hook=gate._unique)
    arm = records["verified.json"]
    assert arm["ok"] is arm["virtual_machine"] is arm["synthetic"] is True
    assert arm["production_approved"] is arm["browser_tested"] is arm["external_google_account_tested"] is False
    assert arm["inputs_sha256"] == gate.FINAL_INPUT and arm["mode"] == "final" and arm["release"] == "R10.49.61"
    assert arm["receipts"] == {file: index[file] for file in ("standard.json", "google.json")}
    rejected = records["negative.json"]
    assert rejected["mode"] == "final" and rejected["release"] == arm["release"]
    assert rejected["count"] == len(rejected["rejected"]) == len(set(rejected["rejected"]))
    for edition in ("standard", "google"):
        gate.base._exact(records[edition + ".json"], gate.expected(edition, "final", 61), edition)
        for denial in gate.FINAL_DENIALS:
            assert f"{edition}/unproven-{denial}" in rejected["rejected"]
    amd.verify(records["amd64.json"])
    copy = records["copy.json"]
    assert copy["scratch_removed"] is copy["ubuntu_arm64_vm"] is copy["passed"] is copy["synthetic"] is True
    assert copy["observed"] == [key + " " + code for key in ("standard", "google")
                                for code in ("matched", "record", "mismatch", "mismatch", "archive", "record")]
    shipment = records["delivery.json"]
    assert shipment["checked"] is True and shipment["release"] == arm["release"]
    assert copy["production_approved"] is shipment["production_approved"] is shipment["signed"] is False
    assert copy["tool_sha256"] == shipment["sha256"]["Autograde-CheckCopy.pyz"]


def test_amd64_evidence_requires_every_detached_check_and_no_service_claim():
    report = json.loads((ASSETS / "ubuntu-dr71/amd64.json").read_bytes())
    amd.verify(report)
    for edit in ("tool_sha256", "editions"):
        altered = deepcopy(report)
        del altered[edit]
        with pytest.raises(ValueError):
            amd.verify(altered)
    for edition, data in report["editions"].items():
        for field, value in data["final"].items():
            for remove in (True, False):
                altered = deepcopy(report)
                section = altered["editions"][edition]["final"]
                if remove:
                    del section[field]
                else:
                    section[field] = not value if type(value) is bool else True
                with pytest.raises(ValueError):
                    amd.verify(altered)


def test_final_guest_manifest_includes_the_reviewed_tool():
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Requires original evaluation media")
    listing = probes.runner.manifest(Path(media).resolve(strict=True), "final", release=61)
    pins = gate.base._sums(listing, gate.input_pin(61, "final"))
    assert pins["media/Autograde-Continuity.pyz"] == gate.FINAL_TOOL
    assert {"tests/isolated/ide_vm_install.py", "tests/isolated/final_guest.py"} <= pins.keys()


@pytest.mark.parametrize("case", ["passed", "verify_failed", "unexpected_file", "new_base"])
def test_only_verified_unchanged_final_base_is_disposable(tmp_path, monkeypatch, case):
    root = tmp_path.resolve()
    media, node, output = root / "media", root / "node.tar.gz", root / "results"
    media.mkdir()
    node.write_bytes(b"retained")
    commands, trees = [], []

    def run(script, *args):
        commands.append(script)
        if script == "practice/prepare.py":
            base = args[1]
            vm = base / "autograde-classroom.abc123"
            trees.append(vm)
            for file in [base / f for f in suite.BASE_FILES] + [vm / f for f in suite.arm.run.ASSETS]:
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(str(vm) if file.name == "path" else "fixture")
        else:
            assert args[0] == "final"

    def recheck(source, path, *, final_only, release):
        assert final_only and source == media and path == output and release == 61
        if case == "verify_failed":
            raise ValueError("verification")
        if case == "unexpected_file":
            (trees[0] / "diagnosis").write_bytes(b"preserve")
        if case == "new_base":
            (trees[0] / "root.img").write_bytes(b"changed media")
        return {"final": {"verified": "test"}}

    monkeypatch.setattr(suite, "_command", run)
    monkeypatch.setattr(suite.arm, "manifest", lambda *args, **kwargs: None)
    monkeypatch.setattr(suite, "verify", recheck)
    if case == "passed":
        suite.rehearse(media, output, node, final_only=True)
        assert not trees[0].parent.parent.exists()
        summary = json.loads((output / "summary.json").read_bytes())
        assert summary["scratch_removed"] and set(summary["modes"]) == {"final"}
    else:
        with pytest.raises(ValueError):
            suite.rehearse(media, output, node, final_only=True)
        assert (trees[0] / "root.img").is_file() and not (output / "summary.json").exists()
    assert commands == ["practice/prepare.py", "first_class.py", "first_class_negative.py"]
    assert media.is_dir() and node.read_bytes() == b"retained"


def test_final_contract_and_negative_probes(monkeypatch):
    # Combine known independent observations in memory. These fabricated
    # bytes are for exercising the reader, never evidence of a VM run.
    sealed = json.loads((ASSETS / "confidence-70/verification.json").read_bytes())["editions"]
    listing = (sha256(b"fixture").hexdigest() + "  arm64.zip\n").encode()
    monkeypatch.setattr(gate, "FINAL_INPUT", sha256(listing).hexdigest())
    lines = ['PRETTY_NAME="Ubuntu 24.04"', "Linux fixture aarch64", "v26.15.1", "Python 3.12.0",
             "VZ OK", "arm64.zip: OK"]
    disk = bytearray(probes.runner.run.DISK_SIZE)
    disk[:10] = b"0000000000"
    for slot, edition in enumerate(("standard", "google"), 1):
        row = json.loads((ASSETS / f"ubuntu-68/install/{edition}.json").read_bytes())
        with pytest.raises(ValueError):
            gate.base._exact(row, gate.expected(edition, "final", 61), edition)
        row.update(detached=sealed[edition]["detached"], restore_history_verified=False)
        row["ide_history"].pop(1)
        with pytest.raises(ValueError):
            gate.base._exact(row, gate.expected(edition, "install", 61), edition)
        payload = json.dumps(row).encode()
        start = slot << 20
        disk[start:start + len(payload)] = payload
        lines.extend(["START " + edition, sha256(payload).hexdigest() + f"  {edition}.json", "CLEAN " + edition])
    lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "STOP"])
    with TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        (home / "staged.sha256").write_bytes(listing)
        (home / "guest.log").write_bytes("\n".join(lines).encode())
        (home / "report.raw").write_bytes(disk)
        gate.verify(home, "final", listing, False, 61)
        report = probes.check(home, "final", 61)
    rejected = set(report["rejected"])
    assert report["count"] == len(rejected)
    for edition in ("standard", "google"):
        for name in ("unchecked-closure", "missing-access-review", "missing-confirmation", "incomplete-rehearsal",
                     "false-online-comparison", "wrong-continuity-tool", "incomplete-denials"):
            assert f"{edition}/{name}" in rejected
        for denial in sealed[edition]["detached"]["rejected"]:
            assert f"{edition}/unproven-{denial}" in rejected
