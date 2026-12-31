"""Two signed inventories, tiny synthetic payloads and no real orders or installations."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional intake requires POSIX", allow_module_level=True)

from scripts import build_offline_order as order
from scripts.assisted_delivery import offline
from test_assisted_delivery import SCOPE, sign

EDITION, TARGET = "google", "ubuntu-arm64"
PACKAGE, PAGE = offline.names(EDITION, TARGET)
SERVER = order.intake.server(EDITION)
KIT = b"offline test payload, never executed"


def test_reviewed_catalog_binds_six_installers_and_locked_guides():
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
    if not location:
        pytest.skip("Set AUTOGRADE_ASSISTED_MEDIA to the local reviewed media root.")
    base = (Path(location).resolve(strict=True) / order.original.FOLDER / "delivery.json").read_bytes()
    raw = order.catalog(base)
    assert sha256(raw).hexdigest() == order.CATALOG
    rows = {item["name"]: item for item in json.loads(raw)["artifacts"]}
    assert len(rows) == 13 and rows["delivery.json"]["sha256"] == order.intake.CATALOG
    profiles = order.profiles()
    for edition in ("standard", "google"):
        for target in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64"):
            profile = profiles[f"{edition}-{target}"]
            package, page = offline.names(edition, target)
            assert rows[package]["sha256"] == profile["sha256"]
            assert rows[package]["size"] == profile["bytes"]
            assert rows[page]["sha256"] == sha256(order.guide(edition, target)).hexdigest()
    with pytest.raises(ValueError):
        order.catalog(base + b"\n")


def sign_pair(root, base, supplement):
    """The single-catalog helper removes its ephemeral key after one signature."""
    def ssh(*args, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=root, input=data, capture_output=True,
                              env={"HOME": str(root), "LC_ALL": "C"}, timeout=15, check=True).stdout

    key = root / "publisher"
    ssh("-q", "-t", "ed25519", "-N", "", "-C", "disposable-test-only", "-f", key)
    try:
        for name, raw in (("delivery.json.sig", base), (offline.SIGNATURE, supplement)):
            (root / name).write_bytes(ssh("-Y", "sign", "-n", SCOPE, "-f", key, data=raw))
        return ssh("-l", "-f", key.with_suffix(".pub")).decode().split()[1]
    finally:
        key.unlink()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, desk = root / "media", root / "desk"
    source = media / order.original.FOLDER
    source.mkdir(parents=True)
    rows = []
    for name in (SERVER, order.intake.ARCHIVE):
        payload = name.encode()
        (source / name).write_bytes(payload)
        pin = order.digest(payload)
        rows.append(dict(name=name, release=order.intake.RELEASE, size=len(payload), sha256=pin,
                         audience="institution", chunks=[pin]))
    base = json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)).encode()
    (source / "delivery.json").write_bytes(base)
    for module in (order.original, order.intake):
        monkeypatch.setattr(module, "CATALOG", order.digest(base))
    profile = dict(edition=EDITION, target=TARGET, release=order.intake.RELEASE, installer_sha256=rows[0]["sha256"],
                   sha256=order.digest(KIT), bytes=len(KIT))
    monkeypatch.setattr(order, "profiles", lambda: {f"{EDITION}-{TARGET}": profile})
    supplement = order.catalog(base)
    fingerprint = sign_pair(root, base, supplement)
    files = {order.TOOL: b"dummy", "SHA256SUMS": b"dummy", "offline.json": supplement}
    monkeypatch.setattr(order, "CATALOG", order.digest(supplement))
    monkeypatch.setattr(order, "handout", lambda _: files)
    monkeypatch.setattr(offline, "local_target", lambda: TARGET)
    monkeypatch.setitem(order.intake.COUNTS, EDITION, 1)
    monkeypatch.setattr(order.intake.installer_reader, "verified_server", lambda *_: {"START-HERE.md": b"demo"})

    def portal(_media, _desk, *, output, signature, public_key, **kwargs):
        output.mkdir()
        for src in (signature, public_key, source / SERVER, source / order.intake.ARCHIVE):
            shutil.copyfile(src, output / src.name)

    monkeypatch.setattr(order.original, "issue", portal)
    monkeypatch.setattr(order.build_portal_offline, "build", lambda *args: args[-1].write_bytes(KIT))
    assert order.publish(media, desk)["orders_created"] == 0
    assert order.publish(media, desk, verify=True)["offline_manifest_sha256"] == order.digest(supplement)
    common = dict(expect=EDITION, target=TARGET, fingerprint=fingerprint)
    issue = dict(**common, media=media, desk=desk, signature=root / "delivery.json.sig",
                 public_key=root / "publisher.pub", offline_signature=root / offline.SIGNATURE, output=root / "order")
    return issue, dict(**common, base=base, supplement=supplement, delivery=issue["output"])


@pytest.fixture
def received(sample):
    issue, receipt = sample
    result = order.issue(**issue)
    assert result["orders_created"] == 1 and result["signature_verified"] and result["offline_signature_verified"]
    return receipt


def test_check_only_then_prepare_on_native_machine(received, monkeypatch):
    out = received["delivery"].parent / "prepared"
    monkeypatch.setattr(offline, "local_target", lambda: "macos-arm64")
    assert offline.receive(**received)["prepared_files"] == 0
    with pytest.raises(ValueError) as error:
        offline.receive(**received, output=out)
    assert str(error.value) == offline.ADVICE["target"] and not out.exists()
    monkeypatch.setattr(offline, "local_target", lambda: TARGET)
    result = offline.receive(**dict(received, target=None), output=out)
    assert result["prepared_files"] == 3 and result["server_files"] == 1
    assert not any(result[key] for key in ("installed", "service_started", "production_approved", "redistribution_approved"))
    assert (out / offline.PACKAGE).read_bytes() == KIT
    assert (out / offline.GUIDE).read_bytes() == order.guide(EDITION, TARGET)
    assert (out / order.intake.installer_reader.ROOT / "START-HERE.md").read_bytes() == b"demo"
    assert all(not p.stat().st_mode & 0o077 for p in out.rglob("*"))


@pytest.mark.parametrize("defect", ["pin", "mixed", "desk", "partial", "changed"])
def test_issue_failure_never_publishes_partial_folder(sample, monkeypatch, defect):
    issue, receipt = sample
    root = issue["output"].parent
    if defect == "pin":
        issue["fingerprint"] = "SHA256:" + "A" * 43
    elif defect == "mixed":
        other = root / "other"
        other.mkdir()
        assert sign(other, receipt["supplement"]) != issue["fingerprint"]
        issue["offline_signature"] = other / "delivery.json.sig"
    elif defect == "desk":
        (issue["desk"] / "offline.json").write_bytes(b"stale")
    else:
        def build(*args):
            args[-1].write_bytes(KIT)
            if defect == "partial":
                raise OSError("simulated I/O failure")
            (issue["desk"] / order.TOOL).write_bytes(b"changed")

        monkeypatch.setattr(order.build_portal_offline, "build", build)
    before = set(root.iterdir())
    with pytest.raises(ValueError) as error:
        order.issue(**issue)
    if defect in ("pin", "mixed", "partial"):
        stage = {"pin": "publisher", "mixed": "offline_signature", "partial": "kit"}[defect]
        assert str(error.value) == offline.ADVICE[stage]
    assert set(root.iterdir()) == before and not issue["output"].exists()


@pytest.mark.parametrize("defect,stage", [
    ("wrong-base", "catalog"), ("wrong-release", "catalog"), ("duplicate", "catalog"),
    ("pin", "publisher"), ("mixed", "offline_signature"), ("extra", "layout"),
    ("portal-extra", "delivery"), ("extra-hidden", "extras"), ("symlink", "extras"),
    ("folder-link", "delivery"), ("hardlink", "extras"), ("kit", "kit"), ("guide", "guide"),
])
def test_both_modes_reject_untrusted_or_mismatched_input(received, defect, stage):
    folder = received["delivery"]
    extra = folder / "offline"
    root = folder.parent
    if stage == "catalog":
        data = json.loads(received["supplement"])
        rows = data["artifacts"]
        if defect == "wrong-base":
            rows[0]["sha256"] = "0" * 64
        elif defect == "wrong-release":
            rows[1]["release"] = "previous"
        else:
            rows.append(rows[1])
        received["supplement"] = json.dumps(data).encode()
    elif defect == "pin":
        received["fingerprint"] = "SHA256:" + "A" * 43
    elif defect == "mixed":
        other = root / "other"
        other.mkdir()
        sign(other, received["supplement"])
        shutil.copyfile(other / "delivery.json.sig", extra / offline.SIGNATURE)
    elif defect in ("extra", "portal-extra", "extra-hidden"):
        parent = {"extra": folder, "portal-extra": folder / "portal", "extra-hidden": extra}[defect]
        (parent / ".DS_Store").touch()
    elif defect in ("symlink", "folder-link"):
        original = folder / "portal" if defect == "folder-link" else extra / PAGE
        original.symlink_to(original.rename(root / "outside"))
    elif defect == "hardlink":
        (root / "alias").hardlink_to(extra / PACKAGE)
    else:
        file = extra / (PACKAGE if defect == "kit" else PAGE)
        file.write_bytes(b"x" * file.stat().st_size)
    before = set(root.iterdir())
    for output in (None, root / "prepared"):
        with pytest.raises(ValueError) as error:
            offline.receive(**received, output=output)
        assert str(error.value) == offline.ADVICE[stage]
        assert set(root.iterdir()) == before


@pytest.mark.parametrize("race", ["source", "destination"])
def test_late_changes_roll_back_staged_installation(received, race, monkeypatch):
    folder = received["delivery"]
    out = folder.parent / "ready"
    copy = offline._copy

    def interrupted(path, row, dest):
        copy(path, row, dest)
        if path.name == PAGE:
            if race == "source":
                (folder / "portal" / SERVER).write_bytes(b"changed after verification")
            else:
                out.mkdir()

    monkeypatch.setattr(offline, "_copy", interrupted)
    with pytest.raises((ValueError, OSError)) as error:
        offline.receive(**received, output=out)
    if race == "source":
        assert str(error.value) == offline.ADVICE["changed"] and not out.exists()
    else:
        assert out.is_dir() and not list(out.iterdir())
    assert not list(out.parent.glob(".ag-receive-*"))


def test_outputs_must_be_new_physical_paths_outside_input(sample, received):
    issue, _ = sample
    root = received["delivery"].parent
    (root / "alias").symlink_to(root)
    for path in (root / "alias" / "ready", root / "order", Path("relative")):
        with pytest.raises(ValueError):
            order.issue(**dict(issue, output=path))
        with pytest.raises(ValueError):
            offline.receive(**received, output=path)
    for path in (issue["media"], issue["desk"]):
        with pytest.raises(ValueError):
            order.issue(**dict(issue, output=path / "order"))
        assert not (path / "order").exists()
    with pytest.raises(ValueError):
        offline.receive(**received, output=received["delivery"] / "ready")
    assert not (root / "ready").exists() and offline.receive(**received)["ok"]


@pytest.mark.parametrize("receiver", [False, True])
def test_repeated_path_rejected_before_processing(monkeypatch, receiver):
    monkeypatch.setattr(os, "umask", lambda _: None)
    monkeypatch.setattr(order.intake, "environment", lambda: pytest.fail("unexpected host check"))
    if receiver:
        args = ["tool", "check", "--expect", EDITION, "--fingerprint", "test", "--delivery", "a", "--delivery", "b"]
    else:
        args = ["tool", "catalog", "--media", "a", "--desk", "b", "--desk", "c"]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as error:
        offline.main(b"", b"") if receiver else order.main()
    assert error.value.code == 2
