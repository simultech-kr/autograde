"""Exercise all three delivery packets with disposable, local-only OpenSSH fixtures."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
from shutil import copyfileobj
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


TOOL = Path(__file__).resolve().parents[2] / "scripts/build_feedback_receipt.py"
KEYGEN = "/usr/bin/ssh-keygen"
PINS = {
    "R10.49.16": "8fb881b6ca4a9609e0d163aea6dfa507e7b5c7a80c0b24493ed4232115852cdc",
    "R10.49.17": "a83593ee01466bee399967ddb76f5166a867634d3511fca91e120b9c3115a210",
}
ROLES = {"student": ("Student", 1), "instructor": ("Instructor-Only", 4), "institution": ("Institution-Only", 6)}


def check(artifacts, release="R10.49.16"):
    if not __debug__ or not artifacts.is_absolute():
        raise ValueError("Use an absolute artifacts path and Python without optimization.")
    with TemporaryDirectory(prefix="feedback-packets-") as private:
        work = Path(private).resolve(strict=True)
        receipt = work / "receipt"
        env = {"HOME": str(work), "TMPDIR": str(work), "LC_ALL": "C"}

        def call(*args, data=b"", reject=False):
            result = run(args, cwd=work, env=env, input=data, capture_output=True, timeout=90)
            assert result.returncode == int(reject), (Path(args[0]).name, result.stderr[:300])
            return result.stderr if reject else result.stdout

        def build(action, output, *args, reject=False):
            raw = call(sys.executable, "-ISB", TOOL, action, "--release", release, "--artifacts", artifacts,
                       "--output", output, *args, reject=reject)
            if reject:
                assert "묶음과 다릅니다".encode() in raw
                return
            result = json.loads(raw)
            assert result["ok"] and result["action"] == action and result["production_approved"] is False
            assert result["release"] == release
            return result

        prepared = build("prepare", receipt)
        manifest = (receipt / "delivery.json").read_bytes()
        assert prepared["signed"] is False and sha256(manifest).hexdigest() == PINS[release]
        records = json.loads(manifest)
        assert records["production_approved"] is False and len(records["artifacts"]) == 11
        assert all(item["release"] == release for item in records["artifacts"])
        chunks = {item["name"] for item in records["artifacts"] if "chunks" in item}
        large = {f"Autograde-Python-Institution-{release}.zip"}
        if release == "R10.49.17":
            large.add(f"Autograde-Python-Demo-{release}-Instructor-Only.zip")
        assert chunks == large
        call(KEYGEN, "-q", "-t", "ed25519", "-C", "private-test-comment", "-N", "", "-f", "fixture")
        key = work / "fixture.pub"
        fingerprint = call(KEYGEN, "-lf", key, "-E", "sha256").split()[1].decode()
        signed = call(KEYGEN, "-Y", "sign", "-f", "fixture", "-n",
                      "autograde-evaluation-v1@simultech-kr", data=manifest)
        (work / "fixture").unlink()
        (work / "delivery.json.sig").write_bytes(signed)
        public, comment = key.read_bytes().rstrip().rsplit(b" ", 1)
        assert comment == b"private-test-comment"
        verified, corrupted = {}, set()
        for role, (label, count) in ROLES.items():
            target = work / f"Autograde-{release}-{label}.zip"
            options = ("--audience", role, "--receipt", receipt, "--signature", work / "delivery.json.sig",
                       "--public-key", key, "--fingerprint", fingerprint)
            expected = {item["name"]: item["sha256"] for item in records["artifacts"] if item["audience"] == role}
            assert len(expected) == count
            for action in ("pack", "check-pack"):
                result = build(action, target, *options)
                assert result["audience"] == role and result["signed"] is True
                assert result["signature_scope"] == "delivery.json" and result["artifacts"] == list(expected)
                with target.open("rb") as src:
                    assert result["archive_sha256"] == file_digest(src, "sha256").hexdigest()
            folder = work / role
            folder.mkdir()
            with ZipFile(target) as packet:
                files = ["files/" + name for name in expected]
                assert packet.namelist() == ["delivery.json", "delivery.json.sig", "signer.pub", *files]
                assert packet.read("delivery.json") == manifest
                assert packet.read("signer.pub") == public + b"\n"
                assert packet.read("delivery.json.sig") == signed
                for name in ("signer.pub", "delivery.json.sig"):
                    (folder / name).write_bytes(packet.read(name))
                for name, pin in expected.items():
                    dest = folder / name
                    with packet.open("files/" + name) as src, dest.open("xb") as out:
                        copyfileobj(src, out)
                    with dest.open("rb") as src:
                        assert file_digest(src, "sha256").hexdigest() == pin
                    cmd = (sys.executable, "-ISB", receipt / "Autograde-Verify.pyz",
                           "--public-key", folder / "signer.pub", "--signature", folder / "delivery.json.sig",
                           "--fingerprint", fingerprint, "--artifact", dest, "--audience")
                    output = call(*cmd, role)
                    assert name.encode() in output and release.encode() in output
                    other = "instructor" if role == "student" else "student"
                    assert "수령 대상".encode() in call(*cmd, other, reject=True)
                    if name in chunks:
                        # Flip the first byte of the second chunk on the extracted
                        # copy. Neither the file size nor the final chunk changes.
                        with dest.open("r+b") as changed:
                            changed.seek(8 << 20)
                            byte = changed.read(1)
                            changed.seek(8 << 20)
                            changed.write(bytes([byte[0] ^ 1]))
                        assert b"SHA-256" in call(*cmd, role, reject=True)
                        corrupted.add(name)
                    dest.unlink()
            with target.open("ab") as stream:
                stream.write(b"changed")
            build("check-pack", target, *options, reject=True)
            verified[role] = count
    assert not work.exists() and corrupted == large
    return dict(passed=True, release=release, ephemeral_test_key=True, production_approved=False, verified=verified,
                cross_role_denials=sum(verified.values()), modified_packet_rejected=True,
                modified_packets_rejected=len(verified), changed_second_chunks_rejected=len(corrupted),
                retained_packets=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=tuple(PINS), default="R10.49.16")
    parser.add_argument("--artifacts", type=Path, required=True)
    print(json.dumps(check(**vars(parser.parse_args())), sort_keys=True))
