"""Verify publication boundaries without access to any real signing keys."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/build_delivery_signature.py"
pytestmark = pytest.mark.skipif(os.name != "posix" or not Path("/usr/bin/ssh-keygen").is_file(),
                                reason="Requires macOS or Ubuntu OpenSSH")


@pytest.fixture
def tool():
    return runpy.run_path(str(SCRIPT))


def keygen(directory, *args, data=None):
    env = {"HOME": str(directory), "PATH": "/usr/bin:/bin", "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}
    return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=directory, env=env, input=data,
                          capture_output=True, check=True, timeout=15).stdout


def test_release_inventory_is_the_reviewed_exact_set(tool):
    raw = tool["manifest"]()
    records = json.loads(raw)
    assert sha256(raw).hexdigest() == "e8c9965effd5bf96e870ffeaae257b7820f92a148fb5c04165c552dbe6875668"
    assert records["production_approved"] is False
    assert [(e["name"], e["audience"]) for e in records["artifacts"]] == [
        ("Autograde-Python-Workshop-R9.7.zip", "instructor"),
        ("Autograde-Institution-Evaluation-R9.8.zip", "institution"),
        ("Autograde-Installation-Review-R9.8.zip", "institution"),
        ("Signal-Practice.html", "student"),
        ("Autograde-Ubuntu-0.5.34-R9.4.zip", "student"),
    ]
    for e in records["artifacts"]:
        assert ("chunks" in e) is (e["size"] > 32 << 20)
        assert tool["CLI"]["_select"](raw, e["name"], e["audience"]) == e


def test_manifest_substitution_requires_a_new_review(tool, tmp_path, monkeypatch):
    monkeypatch.setitem(tool["manifest"].__globals__, "SOURCE", tmp_path)
    (tmp_path / "delivery.json").write_bytes(b'{"production_approved":true}')
    with pytest.raises(ValueError):
        tool["build"](tmp_path / "changed")
    assert not (tmp_path / "changed").exists()


def test_evaluation_verifiers_are_independent_deterministic_and_self_contained(tool, tmp_path):
    first = tmp_path / "first"
    assert tool["build"](first) == tool["build"](tmp_path / "other")
    assert {p.name for p in first.iterdir()} == {"Autograde-Verify.pyz", "VERIFY.html", "SHA256SUMS", "delivery.json"}
    raw = (first / "delivery.json").read_bytes()
    with zipfile.ZipFile(first / "Autograde-Verify.pyz") as z:
        assert set(z.namelist()) == {"__main__.py", "verifier.py"}
        assert b"practice=False" in z.read("__main__.py")
        assert b64encode(raw) in z.read("__main__.py")
    page = (first / "VERIFY.html").read_bytes()
    assert b64encode(raw) in page
    assert b"unsafe-inline" not in page and b"connect-src 'none'" in page
    assert b'src="' not in page and b'href="' not in page and b"XMLHttpRequest" not in page
    assert b'autograde-practice-v1@' not in page
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page
    with pytest.raises(ValueError):
        tool["build"](first)


def test_training_uses_a_disposable_identity_and_cannot_pass_as_evaluation(tool, tmp_path):
    folder, other, real = tmp_path / "practice", tmp_path / "other", tmp_path / "real"
    tool["practice"](folder)
    tool["practice"](other)
    tool["build"](real)
    assert (folder / "fingerprint.txt").read_bytes() != (other / "fingerprint.txt").read_bytes()
    assert {p.name for p in folder.iterdir()} == {
        "delivery.json", "delivery.json.sig", "SHA256SUMS", "START.html", "Signal-Practice.html",
        "signer.pub", "fingerprint.txt", "Autograde-Practice.pyz"}
    for p in folder.iterdir():
        assert b"PRIVATE KEY" not in p.read_bytes()
    assert (folder / "delivery.json").read_bytes() == (real / "delivery.json").read_bytes()
    inputs = ["--artifact", "Signal-Practice.html", "--audience", "student", "--public-key", "signer.pub",
              "--fingerprint", (folder / "fingerprint.txt").read_text().strip(), "--signature", "delivery.json.sig"]
    (folder / "verifier.py").write_text("raise ValueError('untrusted fallback')")
    for path, rc in ((folder / "Autograde-Practice.pyz", 0), (real / "Autograde-Verify.pyz", 1)):
        check = subprocess.run([sys.executable, "-ISB", path, *inputs], cwd=folder, capture_output=True, timeout=10)
        assert check.returncode == rc and b"Traceback" not in check.stderr


@pytest.fixture
def publisher(tool, tmp_path, monkeypatch):
    # Only miniature synthetic artifacts are signed by this fixture.
    payloads = []
    records = json.loads(tool["manifest"]())
    for i, entry in enumerate(records["artifacts"]):
        p = tmp_path / entry["name"]
        data = f"synthetic-{i}".encode()
        p.write_bytes(data)
        payloads.append(p)
        entry.update(size=len(data), sha256=sha256(data).hexdigest())
        entry.pop("chunks", None)
    manifest = json.dumps(records).encode()
    monkeypatch.setitem(tool["prepare"].__globals__, "manifest", lambda: manifest)
    keygen(tmp_path, "-q", "-t", "ed25519", "-N", "", "-C", "private@school.example", "-f", "qa")
    pin = keygen(tmp_path, "-lf", "qa.pub").decode().split()[1]
    proof = tmp_path / "proof"
    proof.write_bytes(keygen(tmp_path, "-Y", "sign", "-n", tool["EVALUATION"], "-f", "qa", data=manifest))
    return payloads, manifest, dict(signature=proof, public_key=tmp_path / "qa.pub", fingerprint=pin)


def test_sealed_sidecar_is_filtered_and_verifies_every_recipient(tool, tmp_path, publisher):
    inputs, raw, signing = publisher
    target = tmp_path / "release"
    tool["prepare"](tmp_path / "prepared", inputs)
    assert (tmp_path / "prepared/delivery.json").read_bytes() == raw
    tool["prepare"](target, list(reversed(inputs)), **signing)
    assert {p.name for p in target.iterdir()} == {"delivery.json", "delivery.json.sig", "signer.pub", "SHA256SUMS"}
    assert b"private@school" not in (target / "signer.pub").read_bytes()
    for entry, artifact in zip(json.loads(raw)["artifacts"], inputs, strict=True):
        assert tool["CLI"]["verify"](raw, target / "delivery.json.sig", target / "signer.pub",
                                     signing["fingerprint"], artifact, entry["audience"]) == entry


@pytest.mark.parametrize("problem", ["changed", "linked", "omitted", "duplicate", "trailing", "practice",
                                     "pin", "missing-public", "blank-proof", "destination-exists"])
def test_no_publication_after_partial_or_invalid_input(tool, tmp_path, publisher, problem):
    files, raw, signing = publisher
    out = tmp_path / "output"
    if problem == "changed":
        files[0].write_bytes(b"synthetic-5")
    elif problem == "linked":
        os.link(files[2], tmp_path / "copy")
    elif problem == "omitted":
        files.pop()
    elif problem == "duplicate":
        files.append(files[1])
    elif problem == "trailing":
        signing["signature"].write_bytes(signing["signature"].read_bytes() + b"other")
    elif problem == "practice":
        signing["signature"].write_bytes(keygen(tmp_path, "-Y", "sign", "-f", "qa", "-n", tool["PRACTICE"], data=raw))
    elif problem == "pin":
        signing["fingerprint"] = "SHA256:" + "Z" * 43
    elif problem == "missing-public":
        del signing["public_key"]
    elif problem == "blank-proof":
        signing["signature"].write_bytes(b"")
    else:
        out.mkdir()
    with pytest.raises(ValueError):
        tool["prepare"](out, files, **signing)
    assert not out.exists() or not list(out.iterdir())
