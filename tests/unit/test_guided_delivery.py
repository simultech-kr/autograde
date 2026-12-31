"""Small handoff fixtures. The isolated acceptance test also runs real signatures."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import build_guided_delivery as builder

client = builder.client
choice = "standard-amd64"


def digest(data):
    return sha256(data).hexdigest()


def fixture(root, *, extra=None):
    root.mkdir()
    original = {name: name.encode() for name in client.parts(choice)}
    extra_tools = {name: name.encode() for name in client.ADDONS}
    selected = {**original, **extra_tools, "START.html": choice.encode()}
    archives = {
        client.archive_name(choice): builder.installer._bundle({
            **original, "START.html": b"old", "SHA256SUMS": b"unused", **(extra or {})}),
        client.TOOLS: builder.installer._bundle({
            **extra_tools, **{f"START-{key}.html": key.encode() for key in client.PROFILES}}),
    }
    for name, data in {**archives, **{n: b"header" for n in client.HEADER}}.items():
        (root / name).write_bytes(data)
    rows = []
    for name in [client.TOOLS, *map(client.archive_name, client.PROFILES)]:
        fp = builder.classroom.shared.Fingerprint()
        fp.write(archives.get(name, b"unselected"))
        rows.append(dict(fp.item(name), release=client.RELEASE))
    raw = json.dumps(dict(artifacts=rows, schema="autograde.delivery.v1", production_approved=False)).encode()
    profiles = {key: {} for key in client.PROFILES}
    profiles[choice]["members"] = {k: digest(v) for k, v in selected.items()}
    return raw, profiles, root, "publisher"


@pytest.fixture
def local(tmp_path, monkeypatch):
    # These tests cover invariants AFTER signature verification only.
    monkeypatch.setattr(client.io, "authorize", lambda *_: None)
    return tmp_path.resolve()


def test_only_selected_guide_and_recovery_files_are_published(local):
    args = fixture(local / "delivery")
    (args[2] / ".DS_Store").write_bytes(b"metadata")
    out = local / "prepare"
    receipt = client.receive(*args, output=out, expect=choice)
    assert receipt["action"] == "prepare" and receipt["production_approved"] is False
    assert receipt["receipt_signed"] is False
    assert str(local) not in json.dumps(receipt)
    assert (out / "START.html").read_text() == choice
    pins = args[1][choice]["members"]
    assert {path.name for path in out.iterdir()} == {*pins, "SHA256SUMS"}
    assert (out / "SHA256SUMS").read_text() == "".join(f"{pins[k]}  {k}\n" for k in sorted(pins))
    assert all(digest((out / k).read_bytes()) == pin for k, pin in pins.items())


@pytest.mark.parametrize("problem", ["parent", "nested", "wrong_pin", "release", "dup", "both", "relative"])
def test_invalid_contents_never_publish(local, problem):
    extra = {"parent": {"../outside": b"bad"}, "nested": {"folder/a": b"bad"}}.get(problem)
    raw, profiles, root, key = fixture(local / "delivery", extra=extra)
    opts = {"output": local / "new"}
    if problem == "wrong_pin":
        profiles[choice]["members"]["START.html"] = digest(b"wrong")
    if problem == "release":
        raw = raw.replace(client.RELEASE.encode() + b'"', b'previous"')
    if problem == "dup":
        (root / client.archive_name("google-arm64")).write_bytes(b"second")
    if problem == "both":
        opts["directory"] = local
    if problem == "relative":
        opts = {"directory": Path("test")}
    with pytest.raises(ValueError):
        client.receive(raw, profiles, root, key, **opts)
    assert set(local.iterdir()) == {root}


@pytest.mark.parametrize("changed", ["delivery.json.sig", "publisher.pub", client.TOOLS,
                                      client.archive_name(choice), "new_file", "destination"])
def test_change_at_publication_keeps_existing_material_and_discards_only_staging(local, monkeypatch, changed):
    args = fixture(local / "delivery")
    prepare = client._prepare
    out = local / "prepared"

    def alter(*values):
        prepare(*values)
        if changed == "destination":
            out.mkdir()
            (out / "operator").write_bytes(b"keep")
        else:
            (args[2] / changed).write_bytes(b"different")

    monkeypatch.setattr(client, "_prepare", alter)
    with pytest.raises((OSError, ValueError)):
        client.receive(*args, output=out)
    assert not list(local.glob(".ag-receive-*"))
    if changed == "destination":
        assert list(out.iterdir()) == [out / "operator"]
        assert (out / "operator").read_bytes() == b"keep"
    else:
        assert not out.exists()


@pytest.mark.parametrize("option", ["--delivery", "--expect", "--fingerprint", "--output"])
def test_duplicate_recipient_arguments_fail_before_publication(tmp_path, option):
    raw, profiles, root, _ = fixture(tmp_path.resolve() / "delivery")
    verifier = root.parent / "Receive.pyz"
    verifier.write_bytes(builder._app(raw, profiles))
    output = root.parent / "result"
    args = {"--delivery": str(root), "--expect": choice, "--fingerprint": "publisher", "--output": str(output)}
    result = subprocess.run([sys.executable, "-ISB", verifier, "prepare",
                             *(part for pair in args.items() for part in pair), option, args[option]],
                            capture_output=True, timeout=20)
    assert result.returncode == 2 and not output.exists()
    assert b"Traceback" not in result.stderr and str(root).encode() not in result.stderr


def test_reviewed_catalog_reproducible_and_no_unsigned_issue(tmp_path):
    if not os.getenv("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("independent institution media required")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    root = tmp_path.resolve()
    catalog = root / "catalog"
    pin = builder.catalog(media, catalog)
    assert builder.catalog(media, catalog, check=True) == pin
    assert digest((catalog / "SHA256SUMS").read_bytes()) == builder.CATALOG_PIN
    with pytest.raises(ValueError):
        builder.catalog(media, catalog)
    bad = root / "bad"
    bad.write_bytes(b"not signed")
    with pytest.raises(ValueError):
        builder.issue(media, catalog, root / "order", "standard", "amd64", bad, bad, "unverified")
    assert not (root / "order").exists()
    (catalog / "Receive.pyz").write_bytes(b"changed")
    with pytest.raises(ValueError):
        builder.catalog(media, catalog, check=True)
    assert (catalog / "Receive.pyz").read_bytes() == b"changed"
