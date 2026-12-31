"""Public receipt validation only. Never launch a server, browser, container or VM."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Requires POSIX receipts", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original_path = sys.path[:]
try:
    here = ROOT / "tests/isolated"
    sys.path[:0] = [str(here), str(here / "classroom_vm"), str(ROOT)]
    import check_readiness_delivery as records
finally:
    sys.path[:] = original_path


@pytest.mark.parametrize("arch", records.ARCH)
def test_new_and_previous_intake_are_independent(arch):
    old = records.previous
    before = old.read("intake-" + arch)
    now = records.read("intake-" + arch)
    old.intake(before, arch)
    records.intake(now, arch)
    with pytest.raises(ValueError):
        records.intake(before, arch)
    with pytest.raises(ValueError):
        old.intake(now, arch)


@pytest.mark.parametrize("key,value", [
    ("institutional_approval", True), ("publisher_verified", True), ("production_approved", 0),
    ("intake_network", True), ("host_mounts", True), ("temporary_image_removed", 1),
    ("installed", True), ("machine", "aarch64"), ("ubuntu_image", "ubuntu:latest"),
])
def test_unsupported_claims_rejected(key, value):
    data = records.read("intake-amd64")
    data[key] = value
    with pytest.raises(ValueError):
        records.intake(data, "amd64")


@pytest.mark.parametrize("key", ["server_sha256", "initial_manifest", "updater_sha256"])
def test_intake_requires_current_files(key):
    data = records.read("intake-arm64")
    data["editions"]["standard"][key] = records.previous.read("intake-arm64")["editions"]["standard"][key]
    with pytest.raises(ValueError):
        records.intake(data, "arm64")


@pytest.mark.parametrize("name,key,value", [
    ("intake-guide", "javascript", True), ("intake-guide", "layouts", 63),
    ("site-guide", "manual_readiness_steps", 0), ("site-guide", "external_requests", 1),
    ("site-guide", "classroom_items", {"google": 9, "standard": 9}),
    ("site-guide", "zip_sha256", records.previous.SITE),
])
def test_guides_require_manual_checks_and_offline_use(monkeypatch, name, key, value):
    read = records.read
    monkeypatch.setattr(records, "read", lambda path: {**read(path), key: value} if path == name else read(path))
    with pytest.raises(ValueError):
        records.guides()


@pytest.mark.parametrize("invalid", [b'{"passed":true,"passed":true}', b'{"n":NaN}', b'{"n":Infinity}'])
def test_bad_json_rejected(monkeypatch, invalid):
    monkeypatch.setattr(records.engine, "_read", lambda *_: invalid)
    with pytest.raises(ValueError):
        records.read("site-guide")


@pytest.mark.parametrize("kind", ["replace", "upgrade"])
def test_mac_reference_pins_are_checked_before_comparison(monkeypatch, kind):
    reader = records.machines.inputs._read
    monkeypatch.setattr(records.machines.inputs, "_read", lambda *args: reader(*args) + b"\n")
    with pytest.raises(ValueError):
        records._baseline(kind + "-standard")


def test_missing_archive_is_not_recreated(monkeypatch):
    def missing(path, limit):
        assert path == ROOT / (records.delivery.FOLDER + ".zip")
        raise FileNotFoundError(path)

    def check_only(media, desk, *, verify):
        assert verify is True
        return dict(ok=True, orders_created=0, production_approved=False,
                    sha256sums=records.delivery.SUMS, manifest_sha256=records.delivery.CATALOG)

    monkeypatch.setattr(records.delivery, "publish", check_only)
    monkeypatch.setattr(records.delivery, "bundle", lambda *_: pytest.fail("would build a missing archive"))
    monkeypatch.setattr(records, "_read", missing)
    with pytest.raises(FileNotFoundError):
        records.verify_media(ROOT)


@pytest.mark.parametrize("edition", records.EDITIONS)
@pytest.mark.parametrize("upgrade", [False, True])
def test_site_links_to_the_correct_mac_source(edition, upgrade):
    row = records.read(("change-" if upgrade else "site-") + edition)
    assert records.field(row, edition, upgrade) > 0
    with pytest.raises(ValueError):
        records.field(row, edition, not upgrade)
    with pytest.raises(ValueError):
        records.field(dict(row, temporary_file_bytes=1), edition, upgrade)


@pytest.mark.parametrize("key,value", [
    ("report_partial", {"https": []}), ("upgrade", {"configuration_and_databases_unchanged": False}),
    ("report_previous", {"routes": "passed"}), ("kit", {"zip_sha256": records.previous.SITE}),
])
def test_checksum_alone_cannot_prove_route_recovery(key, value):
    row = records.read("change-standard")
    row[key].update(value)
    payload = {k: v for k, v in row.items() if k not in ("scratch_removed", "result_sha256")}
    row["result_sha256"] = sha256(records.engine._encoded(payload)).hexdigest()
    with pytest.raises(ValueError):
        records.field(row, "standard", True)


def test_arm_pair_requires_matching_reuse(monkeypatch):
    read = records.engine.read

    def altered(name):
        row = read(name)
        if name == "arm64-reuse":
            row["receipts"]["google"] = row["receipts"]["standard"]
        return row

    monkeypatch.setattr(records.engine, "read", altered)
    with pytest.raises(ValueError):
        records.linux("arm64")


@pytest.mark.parametrize("name", ["summary.json", "verified.json"])
def test_both_arm_receipts_required(monkeypatch, name):
    host = records.machines.arm64()
    read = host._read

    def missing(path, limit):
        if path.parent.name == "google" and path.name == name:
            raise FileNotFoundError(name)
        return read(path, limit)

    monkeypatch.setattr(host, "_read", missing)
    monkeypatch.setattr(records.machines, "arm64", lambda: host)
    with pytest.raises(FileNotFoundError, match=name):
        records.linux("arm64")


def test_missing_amd64_intake_always_fails(monkeypatch):
    read = records.read

    def missing(name):
        if name == "intake-amd64":
            raise FileNotFoundError(name)
        return read(name)

    monkeypatch.setattr(records, "read", missing)
    with pytest.raises(FileNotFoundError, match="intake-amd64"):
        records.check()


def test_missing_vm_receipt_cannot_fall_back_to_intake(monkeypatch):
    calls = []

    def absent(cpu, media):
        calls.append(cpu)
        if cpu == "amd64":
            raise FileNotFoundError("x86")
        return 1

    monkeypatch.setattr(records, "linux", absent)
    with pytest.raises(FileNotFoundError, match="x86"):
        records.check(include_amd64=True)
    assert calls == ["arm64", "amd64"]


def test_replay_includes_arm_pair_and_excludes_x86_vm_by_default():
    summary = records.check()
    records.match(summary, passed=True, intake_paths=12, reviewed_classrooms=4, site_scenarios=4,
                  ubuntu_trials=2, amd64_included=False, media_checked=False, live_installations=0,
                  production_approved=False, publisher_verified=False)
    assert summary["ubuntu_logical_bytes"] == {"arm64": records.read("pair/result")["temporary_file_bytes"]}
