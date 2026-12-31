"""Checks for the R10.49.48 operator handoff. Signing material is temporary and local."""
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

from scripts import build_portal_receiving as app


def test_reviewed_manifest_is_institution_only():
    raw = app.manifest()
    assert sha256(raw).hexdigest() == "40099803c286498301bd5b13aeb180b75948f5b9be6320c73aa7467d392ca1c3"
    assert json.loads(raw) == {
        "schema": "autograde.delivery.v1", "production_approved": False,
        "artifacts": [dict(audience="institution", release="R10.49.48", size=41490536,
                          name="Autograde-Portal-R10.49.48-Operator.zip",
                          sha256="fd97d4e7f2dd617889585a7089e9a28f49c371173a8f731c33804ce22adcf869")],
    }
    for other in ("instructor", "student"):
        with pytest.raises(ValueError):
            app.kit.verifier._select(raw, app.OPERATOR, other)


@pytest.fixture()
def root(monkeypatch):
    if os.name != "posix":
        pytest.skip("Packaging runs on Ubuntu or macOS")
    with TemporaryDirectory() as work:
        folder = Path(work).resolve()
        data = b"mock-operator-private-content"
        (folder / app.OPERATOR).write_bytes(data)
        monkeypatch.setattr(app, "PACKAGES", {app.OPERATOR: ("institution", "", len(data), sha256(data).hexdigest())})
        yield folder


def test_reproducible_verifiers_are_separate_from_delivery(root):
    out = root / "verify"
    pins = app.prepare(root, out)
    assert app.prepare(root, out, check=True) == app.prepare(root, root / "again") == pins
    with ZipFile(out / app.TOOL) as archive:
        assert set(archive.namelist()) == {"delivery.json", "VERIFY.html", "Autograde-Verify.pyz", "README.md",
                                           "SHA256SUMS"}
        for name in archive.namelist():
            data = archive.read(name)
            assert sha256(data).hexdigest() == pins[name]
            assert b"mock-operator-private-content" not in data
        assert archive.read("delivery.json") == app.manifest()
        encoded = b64encode(app.manifest())
        page = archive.read("VERIFY.html").decode()
        assert encoded.decode() in page and app.kit.NAMESPACE in page
        assert app.OPERATOR in page and "@@" not in page and "<select" not in page
        assert "default-src 'none'" in page and "connect-src 'none'" in page
        for tag in ("style", "script"):
            block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            assert f"{tag}-src 'sha256-{b64encode(sha256(block.encode()).digest()).decode()}'" in page
        with ZipFile(BytesIO(archive.read("Autograde-Verify.pyz"))) as cli:
            assert encoded in cli.read("__main__.py")
    (out / "delivery.json").write_bytes(b"changed")
    with pytest.raises(ValueError):
        app.prepare(root, out, check=True)
    with pytest.raises(FileExistsError):
        app.prepare(root, out)
    assert (out / "delivery.json").read_bytes() == b"changed"


@pytest.mark.parametrize("problem", ["missing", "changed", "symlink", "hardlink"])
def test_wrong_operator_zip_never_publishes_tools(root, problem):
    source = root / app.OPERATOR
    if problem == "missing":
        source.unlink()
    elif problem == "changed":
        source.write_bytes(source.read_bytes()[:-1] + b"!")
    elif problem == "symlink":
        source.symlink_to(source.rename(root / "real"))
    else:
        (root / "alias").hardlink_to(source)
    with pytest.raises(ValueError):
        app.prepare(root, root / "verify")
    assert not (root / "verify").exists()


def test_unsigned_or_duplicate_arguments_are_rejected(root):
    command = ["stage", "--folder", str(root), "--output", str(root / "absent")]
    for args in ([], ["--fingerprint", "one", "--fingerprint", "two", "--signature", "sig", "--public-key", "pub"]):
        with pytest.raises(SystemExit) as error:
            app.main(command + args)
        assert error.value.code == 2
    assert not (root / "absent").exists()


def test_signed_stage_and_independent_cli_reject_substitutions(root):
    exe = "/usr/bin/ssh-keygen"
    if not Path(exe).is_file():
        pytest.skip("OpenSSH required for detached signature tests")
    options = dict(cwd=root, capture_output=True, timeout=15,
                   env={"PATH": "/usr/bin:/bin", "HOME": str(root), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"})

    def ssh(*args, data=b""):
        return subprocess.run([exe, *args], input=data, **options, check=True).stdout

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "discard-test-comment", "-f", "ephemeral")
    pub = root / "ephemeral.pub"
    pin = ssh("-lf", pub, "-E", "sha256").decode().split()[1]
    proof = root / "delivery.json.sig"
    source = root / app.OPERATOR
    raw = app.manifest()
    app.prepare(root, root / "tool")
    archive = root / "tool/Autograde-Verify.pyz"

    def sign(payload=raw, namespace=app.kit.NAMESPACE):
        return ssh("-Y", "sign", "-f", "ephemeral", "-n", namespace, "-O", "hashalg=sha512", data=payload)

    def check(file, signature, public_key, fingerprint=pin):
        return subprocess.run([sys.executable, "-ISB", archive, "--audience", "institution", "--artifact", file,
                               "--signature", signature, "--public-key", public_key, "--fingerprint", fingerprint],
                              **options).returncode

    signed = sign()
    proof.write_bytes(signed)
    out = root / "verified"
    result = app.stage(root, out, signature=proof, public_key=pub, fingerprint=pin)
    assert result["signature_verified"] is True and result["production_approved"] is False
    assert result["audience"] == "institution" and result["files"] == [app.OPERATOR]
    assert {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} == {
        "delivery.json", "delivery.json.sig", "publisher.pub", "artifacts/" + app.OPERATOR}
    staged = out / "artifacts" / app.OPERATOR
    assert staged.read_bytes() == source.read_bytes() and (out / "delivery.json").read_bytes() == raw
    assert b"discard-test-comment" not in (out / "publisher.pub").read_bytes()
    assert check(staged, out / "delivery.json.sig", out / "publisher.pub") == 0
    with pytest.raises(FileExistsError):
        app.stage(root, out, signature=proof, public_key=pub, fingerprint=pin)

    def reject(signature, fingerprint=pin):
        proof.write_bytes(signature)
        with pytest.raises(ValueError):
            app.stage(root, root / "refused", signature=proof, public_key=pub, fingerprint=fingerprint)
        assert not (root / "refused").exists()
        assert check(source, proof, pub, fingerprint) == 1

    reject(b"invalid")
    reject(sign(raw + b" "))
    reject(sign(namespace=app.delivery.PRACTICE))
    reject(signed, pin[:-1] + ("A" if pin[-1] != "A" else "B"))
    source.write_bytes(source.read_bytes()[:-1] + b"!")
    reject(signed)
