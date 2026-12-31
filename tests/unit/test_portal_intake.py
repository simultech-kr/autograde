"""Test the single-file handoff using synthetic signing keys only."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Institution signing and receiving use POSIX", allow_module_level=True)

from scripts import build_portal_intake as builder
from scripts.institution_receiving import receive as transfer
from scripts.portal_intake import catalog, intake


MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", builder.ROOT.parent / "output")).resolve()


def digest(data):
    return sha256(data).hexdigest()


def test_exact_list_shared_by_offline_page_and_isolated_cli():
    raw = builder.manifest()
    assert set(catalog.expected()) == intake.names()
    assert len(intake.names()) == 7
    for name, pin in catalog.expected().items():
        entry = intake.selected(raw, name)
        assert entry["sha256"] == pin and entry["audience"] == "institution"
    with pytest.raises(ValueError):
        intake.selected(raw + b" ", intake.UPDATE)
    with pytest.raises(ValueError):
        intake.selected(raw, "Autograde-Portal-Update-R10.49.51.zip")
    page = builder.screen(raw)
    assert b64encode(raw) in page and b"connect-src 'none'" in page
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>".encode(), page, re.S)
        assert b"'sha256-" + b64encode(sha256(block).digest()) + b"'" in page
    with ZipFile(BytesIO(builder.terminal(raw))) as cli:
        assert b64encode(raw) in cli.read("__main__.py")
        assert cli.read("verifier.py") == (builder.ROOT / "scripts/delivery_signature/verify.py").read_bytes()
    assert not json.loads(raw)["production_approved"]


def test_reproducible_kit_from_real_media_and_modified_checker_is_refused(tmp_path):
    if not catalog.source(MEDIA, intake.UPDATE).is_file() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply .52 server and updater media in AUTOGRADE_SOURCE_TEST_KITS")
    out = tmp_path.resolve() / "receiver"
    result = builder.prepare(MEDIA, out)
    assert not result["signed"] and not result["redistribution_approved"]
    assert builder.prepare(MEDIA, out, check=True) == dict(result, checked=True)
    with ZipFile(out / builder.TOOL) as kit:
        assert len(kit.namelist()) == len(set(kit.namelist())) == 6
        for f in kit.namelist():
            assert kit.read(f) == (out / f).read_bytes()
    with pytest.raises(ValueError):
        builder.prepare(MEDIA, out)
    with (out / "VERIFY.html").open("ab") as handle:
        handle.write(b"x")
    with pytest.raises(ValueError):
        builder.prepare(MEDIA, out, check=True)


@pytest.fixture(scope="module")
def fixture():
    payloads = {name: ("synthetic " + name).encode() for name in sorted(intake.names())}
    rows = [dict(name=k, audience="institution", sha256=digest(v), size=len(v), chunks=[digest(v)],
                 release=intake.RELEASE) for k, v in payloads.items()]
    raw = json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)).encode()
    with TemporaryDirectory() as path:
        work = Path(path).resolve()
        def ssh(*args, data=b""):
            return subprocess.run(["/usr/bin/ssh-keygen", *args], input=data, cwd=work, check=True,
                                  env={"HOME": str(work), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"},
                                  timeout=10, capture_output=True).stdout
        ssh("-q", "-t", "ed25519", "-C", "test-only", "-N", "", "-f", "test")
        pub = (work / "test.pub").read_bytes()
        pin = ssh("-lf", "test.pub", "-E", "sha256").decode().split()[1]
        def proof(body, scope=transfer.NAMESPACE):
            return ssh("-Y", "sign", "-f", "test", "-n", scope, "-O", "hashalg=sha512", data=body)
        signatures = (proof(raw), proof(raw + b"x"), proof(raw, "autograde-practice-v1@simultech-kr"))
    assert not work.exists()
    return raw, payloads, pub, pin, signatures


@pytest.fixture
def prepared(fixture, tmp_path, monkeypatch):
    raw, files, pub, pin, signatures = fixture
    root = tmp_path.resolve()
    monkeypatch.setattr(intake, "PIN", digest(raw))
    monkeypatch.setattr(builder, "manifest", lambda: raw)
    (root / "pub").write_bytes(pub)
    (root / "proof").write_bytes(signatures[0])
    for name, contents in files.items():
        source = catalog.source(root, name)
        source.parent.mkdir(exist_ok=True)
        source.write_bytes(contents)
    return root


def send(root, name, pin):
    return builder.stage(root, root / "delivery", name, root / "proof", root / "pub", pin)


@pytest.mark.parametrize("name", sorted(intake.names()))
def test_stage_exactly_one_and_recheck_saved_copy(prepared, fixture, name):
    raw, files, _, pin, _ = fixture
    target = prepared / "saved"
    assert send(prepared, name, pin)["signature_verified"]
    packet = prepared / "delivery"
    assert {p.name for p in packet.iterdir()} == transfer.HEAD | {"artifacts"}
    assert [p.name for p in (packet / "artifacts").iterdir()] == [name]
    r = intake.receive(raw, packet, name, pin, target)
    assert r == json.loads((target / "receipt.json").read_bytes())
    assert (target / "verified/artifacts" / name).read_bytes() == files[name]
    assert r["signature_verified"] and not r["receipt_signed"] and not r["production_approved"]
    assert intake.receive(raw, target / "verified", name, pin)["artifacts"] == r["artifacts"]
    assert all(not x.stat().st_mode & 0o077 for x in target.rglob("*"))
    with pytest.raises(ValueError):
        intake.receive(raw, packet, name, pin, target)


@pytest.mark.parametrize("fault", ["missing", "modified", "short", "extra", "extra-header", "symlink",
                                   "hardlink", "dirlink", "key", "namespace", "other-manifest", "list",
                                   "signature-missing", "pub-link", "fingerprint", "different-target"])
def test_untrusted_input_cannot_leave_a_receipt_or_copy(prepared, fixture, fault):
    raw, _, _, pin, signatures = fixture
    name = intake.UPDATE
    send(prepared, name, pin)
    packet, saved = prepared / "delivery", prepared / "saved"
    path = packet / "artifacts" / name
    if fault == "missing":
        path.unlink()
    elif fault == "modified":
        path.write_bytes(b"x" * path.stat().st_size)
    elif fault == "short":
        path.write_bytes(b"x")
    elif fault == "extra":
        (path.parent / "extra").write_bytes(b"extra")
    elif fault == "extra-header":
        (packet / "START.html").write_bytes(b"extra")
    elif fault in ("symlink", "hardlink", "pub-link", "dirlink"):
        obj = {"pub-link": packet / "publisher.pub", "dirlink": path.parent}.get(fault, path)
        other = obj.rename(prepared / "other")
        if fault == "hardlink":
            obj.hardlink_to(other)
        else:
            obj.symlink_to(other)
    elif fault == "key":
        (packet / "publisher.pub").write_bytes(b"bad")
    elif fault in ("namespace", "other-manifest"):
        (packet / "delivery.json.sig").write_bytes(signatures[2 if fault == "namespace" else 1])
    elif fault == "list":
        (packet / "delivery.json").write_bytes(raw[:-1] + b"!")
    elif fault == "signature-missing":
        (packet / "delivery.json.sig").unlink()
    elif fault == "fingerprint":
        pin = "SHA256:" + "x" * 43
    else:
        name = intake.install("google", "macos-arm64")
    with pytest.raises((ValueError, OSError)):
        intake.receive(raw, packet, name, pin, saved)
    assert not saved.exists() and not list(prepared.glob(".ag-receive-*"))


@pytest.mark.parametrize("fault", ["scope", "other-manifest", "bad-file", "key", "fingerprint"])
def test_issuer_does_not_publish_invalid_deliveries(prepared, fixture, fault):
    _, _, _, pin, signatures = fixture
    if fault in ("scope", "other-manifest"):
        (prepared / "proof").write_bytes(signatures[2 if fault == "scope" else 1])
    elif fault == "bad-file":
        catalog.source(prepared, intake.UPDATE).write_bytes(b"x")
    elif fault == "key":
        (prepared / "pub").unlink()
    else:
        pin = ""
    with pytest.raises((ValueError, OSError)):
        send(prepared, intake.UPDATE, pin)
    assert not (prepared / "delivery").exists() and not list(prepared.glob(".ag-receive-*"))


@pytest.mark.parametrize("fault", ["out-of-space", "partial-write", "changed-source", "changed-proof",
                                   "racing-folder", "inside-source"])
def test_errors_before_publication_are_atomic(prepared, fixture, monkeypatch, fault):
    raw, _, _, pin, _ = fixture
    name = intake.UPDATE
    send(prepared, name, pin)
    root = prepared / "delivery"
    output = prepared / "saved"
    original = transfer._transfer

    def modified(stream, row, dst):
        original(stream, row, dst)
        if fault == "out-of-space":
            raise OSError("full")
        if fault == "partial-write":
            dst.truncate(4)
        if fault == "changed-proof":
            (root / "delivery.json.sig").write_bytes(b"x")
        if fault == "changed-source":
            (root / "artifacts" / name).write_bytes(b"x")
        if fault == "racing-folder" and not output.exists():
            output.mkdir()
            (output / "mine").write_bytes(b"keep")

    monkeypatch.setattr(transfer, "_transfer", modified)
    if fault == "inside-source":
        output = root / "new"
    with pytest.raises((ValueError, OSError)):
        intake.receive(raw, root, name, pin, output)
    if fault == "racing-folder":
        assert (output / "mine").read_bytes() == b"keep" and len(list(output.iterdir())) == 1
    else:
        assert not output.exists()
    assert not list(prepared.glob(".ag-receive-*"))


@pytest.mark.parametrize("options", [
    ["--update", "--update"], ["--update", "--install", "google", "macos-arm64"],
    ["--install", "unsupported", "ubuntu-amd64"], ["--install", "standard", "linux-amd64"],
    ["--update", "--check"], ["--update", "--fingerprint", "extra"],
    ["--update", "--received", "extra"], ["--update", "--output", "other"], [],
])
def test_ambiguous_receiving_options_are_never_executed(tmp_path, monkeypatch, options):
    monkeypatch.setattr(intake, "receive", lambda *a, **k: pytest.fail("invalid options reached receiver"))
    monkeypatch.setattr(intake.os, "umask", lambda _: None)
    try:
        result = intake.main(builder.manifest(), [*options, "--received", str(tmp_path),
                                                   "--fingerprint", "SHA256:example", "--check"])
    except SystemExit as exc:
        result = exc.code
    assert result in (1, 2)
