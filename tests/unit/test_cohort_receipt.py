"""Offline R10.49.24 audience checks with disposable SSH keys and synthetic ZIP bytes."""
from datetime import datetime, timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "scripts/delivery_signature"
SSH = "/usr/bin/ssh-keygen"
pytestmark = pytest.mark.skipif(os.name != "posix" or not Path(SSH).is_file(), reason="OpenSSH on POSIX")
INSTRUCTOR = "Autograde-Python-Portable-R10.49.24.zip"
INSTITUTION = ("Autograde-Python-Cohort-R10.49.24.zip", "Autograde-Compare-R10.49.24.zip",
               "Autograde-Classroom-Readiness-R10.49.24.zip")


def _module(name, file):
    spec = spec_from_file_location(name, SOURCE / file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "verifier", _module("verifier", "verify.py"))
    cli = _module("cohort_receipt", "cohort_receipt.py")
    root = tmp_path.resolve() / "시험 교실"
    root.mkdir()
    env = {"HOME": str(root), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}
    rows = []
    for audience, names in (("institution", INSTITUTION), ("instructor", (INSTRUCTOR,))):
        folder = root / audience
        folder.mkdir()
        for name in names:
            data = ("opaque-test-data " + name).encode()
            (folder / name).write_bytes(data)
            rows.append(dict(name=name, audience=audience, release="R10.49.24",
                             size=len(data), sha256=sha256(data).hexdigest()))
    raw = (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False,
                           artifacts=rows), sort_keys=True) + "\n").encode()

    def ssh(*args, data=None):
        return subprocess.run([SSH, *args], input=data, capture_output=True, cwd=root,
                              timeout=12, check=True, env=env).stdout

    ssh("-q", "-t", "ed25519", "-C", "sensitive-comment", "-N", "", "-f", "key")
    fingerprint = ssh("-E", "sha256", "-lf", "key.pub").decode().split()[1]
    for file, namespace in (("delivery.sig", "autograde-evaluation-v1"), ("test.sig", "autograde-practice-v1")):
        signed = ssh("-Y", "sign", "-f", "key", "-n", namespace + "@simultech-kr", data=raw)
        (root / file).write_bytes(signed)
    (root / "key").unlink()
    receipt = root / "receipt.json"
    monkeypatch.chdir(root)

    def args(audience="institution", folder=None, proof="delivery.sig", pin=fingerprint, dest=receipt.name):
        return ["--audience", audience, "--directory", folder or audience, "--signature", proof,
                "--public-key", "key.pub", "--fingerprint", pin, "--receipt", dest]

    def run(**kw):
        return cli.main(raw, args(**kw))

    return SimpleNamespace(**locals())


@pytest.mark.parametrize("role", ["institution", "instructor"])
def test_real_zipapp_verifies_every_expected_file_and_stores_only_role_metadata(sample, role):
    s = sample
    with ZipFile("verify.pyz", "w") as archive:
        archive.write(SOURCE / "verify.py", "verifier.py")
        archive.write(SOURCE / "cohort_receipt.py", "cohort_receipt.py")
        archive.writestr("__main__.py", f"import cohort_receipt\nraise SystemExit(cohort_receipt.main({s.raw!r}))")
    (s.root / role / ".DS_Store").write_bytes(b"")
    proc = subprocess.run([sys.executable, "-ISB", "verify.pyz", *s.args(audience=role)],
                          timeout=15, capture_output=True, env=s.env)
    assert proc.returncode == 0 and not proc.stderr and "확인 완료" in proc.stdout.decode()
    raw = s.receipt.read_bytes()
    result = json.loads(raw)
    timestamp = datetime.fromisoformat(result.pop("verified_at_utc"))
    assert timestamp.tzinfo == timezone.utc
    assert result == dict(
        schema="autograde.cohort-receipt.v1", release="R10.49.24", audience=role, verification_mode="signature",
        artifacts=[row for row in s.rows if row["audience"] == role], signer_fingerprint=s.fingerprint,
        manifest_sha256=sha256(s.raw).hexdigest(),
        signature_sha256=sha256((s.root / "delivery.sig").read_bytes()).hexdigest(),
        signature_verified=True, production_approved=False, receipt_signed=False,
    )
    assert not (s.receipt.stat().st_mode & 0o077) and s.receipt.stat().st_nlink == 1
    assert s.run(audience=role) == 1 and s.receipt.read_bytes() == raw


def test_manifest_is_bound_to_the_entire_fixed_release_even_for_a_single_instructor_zip(sample):
    for problem in ("count", "role", "release", "unknown", "chunks", "duplicate"):
        document = json.loads(sample.raw)
        rows = document["artifacts"]
        if problem == "count":
            rows.pop(1)
        elif problem == "role":
            rows[1]["audience"] = "instructor"
        elif problem == "release":
            rows[1]["release"] = "R10.49.23"
        elif problem == "unknown":
            rows.append(dict(rows[0], name="unlisted.zip"))
        elif problem == "chunks":
            rows[1]["chunks"] = [rows[1]["sha256"]]
        else:
            rows.append(rows[0])
        with pytest.raises(ValueError):
            sample.cli._items(json.dumps(document).encode(), "instructor")


def test_wrong_role_pin_signature_namespace_and_duplicate_options_never_create_receipt(sample):
    assert sample.run(folder="instructor") == sample.run(audience="instructor", folder="institution") == 1
    assert sample.run(pin="SHA256:" + "0" * 43) == sample.run(proof="test.sig") == 1
    assert sample.cli.main(sample.raw + b" ", sample.args()) == 1
    for extra in (["--audience", "institution"], ["--receipt", "copy.json"], ["--aud", "institution"]):
        with pytest.raises(SystemExit) as exc:
            sample.cli.main(sample.raw, sample.args() + extra)
        assert exc.value.code == 2
    assert not sample.receipt.exists()


def test_missing_changed_or_mixed_files_fail_before_receipt(sample):
    for role, files in (("institution", INSTITUTION), ("instructor", [INSTRUCTOR])):
        folder = sample.root / role
        for name in files:
            path = folder / name
            saved = path.read_bytes()
            path.unlink()
            assert sample.run(audience=role) == 1
            path.write_bytes(saved[:-1] + b"x")
            assert sample.run(audience=role) == 1
            path.write_bytes(saved)
        for extra in ("readme.txt", ".extra", "unknown.zip", INSTRUCTOR if role == "institution" else INSTITUTION[0]):
            path = folder / extra
            path.write_bytes(b"extra")
            assert sample.run(audience=role) == 1
            path.unlink()
        (folder / ".DS_Store").mkdir()
        assert sample.run(audience=role) == 1
    assert not sample.receipt.exists()


def test_payload_links_receipt_links_and_receipt_inside_payload_are_rejected(sample):
    folder = sample.root / "institution"
    assert sample.run(dest="institution/check.json") == sample.run(dest="record.txt") == 1
    alias = sample.root / "alias"
    alias.symlink_to(folder)
    assert sample.run(folder="alias") == sample.run(dest="alias/check.json") == 1
    assert sample.run(folder="institution/../institution") == 1
    sample.receipt.symlink_to(sample.root / "unwritten")
    assert sample.run() == 1 and not (sample.root / "unwritten").exists()
    sample.receipt.unlink()
    entry = folder / ".DS_Store"
    entry.symlink_to(sample.root / "key.pub")
    assert sample.run() == 1
    entry.unlink()
    original = folder / INSTITUTION[0]
    moved = original.rename(sample.root / "original")
    original.symlink_to(moved)
    assert sample.run() == 1
    original.unlink()
    original.hardlink_to(moved)
    assert sample.run() == 1 and not sample.receipt.exists()


@pytest.mark.parametrize("action", ["replace", "extra", "disk_full"])
def test_mid_check_changes_and_failed_publication_leave_no_receipt(sample, monkeypatch, action):
    folder = sample.root / "institution"
    digest = sample.cli.file_digest
    calls = 0

    def during(stream, *args):
        nonlocal calls
        calls += 1
        if calls == 3:
            if action == "replace":
                first = folder / INSTITUTION[0]
                first.write_bytes(first.read_bytes()[:-1] + b"!")
            elif action == "extra":
                (folder / "late.zip").write_bytes(b"late")
        return digest(stream, *args)

    def fail(_fd):
        raise OSError("simulated full disk")

    monkeypatch.setattr(sample.cli, "file_digest", during)
    if action == "disk_full":
        monkeypatch.setattr(sample.cli.os, "fsync", fail)
    before = set(sample.root.iterdir())
    assert sample.run() == 1 and calls == 3
    assert set(sample.root.iterdir()) == before and not sample.receipt.exists()
