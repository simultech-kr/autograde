"""Exercise the .53 private status export with actual SSHSIG and the pinned evidence set."""
from base64 import b64encode
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts import build_portal_sources as tool
from scripts.portal_followup import responses


SSH = "/usr/bin/ssh-keygen"
pytestmark = pytest.mark.skipif(os.name != "posix" or not Path(SSH).is_file(), reason="OpenSSH on macOS or Ubuntu")
PRIVATE = b"private-reply-53-user@example.invalid"
DOC = "confidential-reply-53.txt"
REPLY = b"Private response 53, not a release authorization.\n" + PRIVATE
ITEM = "component-0093"


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    # Mutable fixtures must never point into the original delivery.
    source = Path(os.environ.get("AUTOGRADE_SOURCES_KIT", tool.ROOT.parent / "output" / tool.NAME[:-4]))
    if not source.is_dir() and "AUTOGRADE_SOURCES_KIT" not in os.environ:
        pytest.skip("Supply the R10.49.53 sources kit using AUTOGRADE_SOURCES_KIT")
    index = (source / "index.json").read_bytes()
    assert tool.digest(index) == tool.INDEX_PIN
    root = tmp_path_factory.mktemp("isolated-source-report").resolve()
    (root / "index.json").write_bytes(index)
    for file, pin in json.loads(index)["files"].items():
        target = root / file
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / file, target)
        assert tool.digest(target.read_bytes()) == pin
    # A foreign file placed next to the real evidence is never included.
    (root / "foreign-record.txt").write_bytes(PRIVATE)
    return root


def _ssh(folder, *args):
    return subprocess.run([SSH, *args], cwd=folder, capture_output=True, timeout=12, check=True,
                          env={"HOME": str(folder), "LC_ALL": "C"}).stdout


@pytest.fixture(scope="module")
def inspectors(tmp_path_factory):
    root = tmp_path_factory.mktemp("report-signers").resolve()
    keys = []
    for name in ("reviewer-a", "reviewer-b"):
        _ssh(root, "-q", "-t", "ed25519", "-N", "", "-C", PRIVATE.decode(), "-f", name)
        pub = root / (name + ".pub")
        keys.append((pub, _ssh(root, "-lf", str(pub)).decode().split()[1]))
    return keys


def _batch(kit, folder, key, identity=ITEM, state="reviewed", purpose=responses.NAMESPACE):
    folder.mkdir()
    (folder / DOC).write_bytes(REPLY)
    pub, fp = key
    responses.prepare(kit / "index.json", tool.INDEX_PIN, folder, fp, [(identity, state, DOC)])
    _ssh(folder, "-Y", "sign", "-f", str(pub.with_suffix("")), "-n", purpose, responses.RECEIPT)
    return folder, pub, fp


def _cli(kit, output, batches):
    args = [sys.executable, "-ISB", tool.__file__, "report", "--kit", kit, "--output", output]
    for batch in batches:
        args.extend(["--batch", *batch])
    return subprocess.run(args, timeout=60, capture_output=True)


def test_real_report_contains_only_pinned_evidence_and_redacted_status(kit, inspectors, tmp_path):
    root = tmp_path.resolve()
    output = root / "report"
    batches = [_batch(kit, root / "batch-1", inspectors[0]),
               _batch(kit, root / "batch-2", inspectors[1], "component-0043", "needs-info")]
    done = _cli(kit, output, batches)
    assert done.returncode == 0, done.stderr.decode()
    summary = json.loads(done.stdout)
    assert summary["verified_batches"] == 2 and summary["pending"] == 42
    assert all(summary[k] is v for k, v in tool.notices.FLAGS.items())
    raw = (kit / "index.json").read_bytes()
    names = json.loads(raw)["files"]
    payload = {p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob("*") if p.is_file()}
    assert set(payload) == set(names) | {"index.json", "SHA256SUMS", "START.html", "status.json"}
    assert payload["index.json"] == raw and all(tool.digest(payload[k]) == v for k, v in names.items())
    assert payload["SHA256SUMS"] == tool.sums({k: tool.digest(v) for k, v in payload.items() if k != "SHA256SUMS"})
    status = json.loads(payload["status.json"])
    assert summary["status_sha256"] == tool.digest(payload["status.json"])
    assert len(status["profiles"]) == 7 and len(status["pending"]) == 42 and status["verified_batches"] == 2
    assert ITEM not in status["pending"] and "component-0043" in status["pending"]
    assert all(not status[k] for k in responses.FLAGS)
    assert all(ITEM not in p["pending"] for p in status["profiles"])
    assert all(r["document_sha256"] == tool.digest(REPLY) for r in status["cases"] if r["state"] != "missing")
    expected = tool.encode(dict(index=json.loads(raw), status=status))
    assert b64encode(expected) in payload["START.html"]
    assert output.stat().st_mode & 0o077 == 0
    assert all((output / k).stat().st_mode & 0o077 == 0 for k in payload)
    forbidden = [PRIVATE, DOC.encode(), REPLY, str(root).encode(), b"BEGIN OPENSSH PRIVATE KEY",
                 *(pub.read_bytes().split()[1] for pub, _ in inspectors),
                 *((folder / "responses.json.sig").read_bytes() for folder, _, _ in batches)]
    # Public upstream notices retain their attribution. No inspector data or
    # response material appears in any output or its decoded web payload.
    for value in [done.stdout, done.stderr, expected, *payload.values()]:
        assert not any(secret in value for secret in forbidden)
    assert not (kit / "status.json").exists()
    assert (kit / "foreign-record.txt").read_bytes() == PRIVATE


@pytest.mark.parametrize("fault", ["wrong-key", "wrong-pin", "purpose", "changed-response", "missing-document",
                                   "changed-receipt", "missing-signature", "reused", "in-kit", "in-batch",
                                   "kit-alias", "existing"])
def test_reject_invalid_batch_without_partial_or_secret_output(kit, inspectors, tmp_path, fault):
    root = tmp_path.resolve()
    output = root / "refused"
    namespace = "autograde-evaluation-v1@simultech-kr" if fault == "purpose" else responses.NAMESPACE
    batch = _batch(kit, root / "batch", inspectors[0], purpose=namespace)
    folder, pub, fp = batch
    if fault == "wrong-key":
        batch = (folder, *inspectors[1])
    if fault == "wrong-pin":
        batch = (folder, pub, inspectors[1][1])
    if fault == "changed-response":
        (folder / DOC).write_bytes(REPLY[::-1])
    if fault == "missing-document":
        (folder / DOC).unlink()
    if fault == "changed-receipt":
        receipt = folder / responses.RECEIPT
        receipt.write_bytes(receipt.read_bytes().replace(b"reviewed", b"received"))
    if fault == "missing-signature":
        (folder / (responses.RECEIPT + ".sig")).unlink()
    if fault == "in-kit":
        output = kit / "refused"
    if fault == "in-batch":
        output = folder / "refused"
    if fault == "kit-alias":
        alias = root / "kit-alias"
        alias.symlink_to(kit, target_is_directory=True)
        kit = alias
    if fault == "existing":
        output.mkdir()
        (output / "keep.txt").write_bytes(PRIVATE)
    result = _cli(kit, output, [batch, batch] if fault == "reused" else [batch])
    assert result.returncode != 0 and not result.stdout
    assert not any(secret in result.stderr for secret in (PRIVATE, DOC.encode(), REPLY, str(root).encode()))
    if fault == "existing":
        assert [p.name for p in output.iterdir()] == ["keep.txt"]
        assert (output / "keep.txt").read_bytes() == PRIVATE
    else:
        assert not output.exists()


@pytest.mark.parametrize("member", ["index.json", "arm-node/sharp/attestation.json", "arm-node/swc/attestation.json",
                                    "arm-wheels/cffi.txt", "registry", "symlink", "missing", "hardlink"])
def test_kit_evidence_rechecked_after_attestation(kit, inspectors, tmp_path, member):
    root = tmp_path.resolve()
    batch = _batch(kit, root / "snapshot", inspectors[0])
    source = json.loads((kit / "index.json").read_bytes())
    proof = next(p["proof"] for p in source["packages"] if p.get("attestation"))
    target = kit / (proof if member in {"registry", "symlink", "missing", "hardlink"} else member)
    backup = root / "original"
    original = target.read_bytes()
    target.rename(backup)
    try:
        if member == "symlink":
            target.symlink_to(backup)
        elif member == "hardlink":
            os.link(backup, target)
        elif member != "missing":
            target.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        with pytest.raises((ValueError, OSError)):
            tool.report(kit, root / "output", [batch])
        assert not (root / "output").exists()
    finally:
        target.unlink(missing_ok=True)
        backup.rename(target)
    assert original == target.read_bytes()
