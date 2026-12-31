"""End-to-end rehearsal of the independent verifier using ONLY a disposable SSH key."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import build_institution_receiving as app, build_portal_receiving as operator


def run(folder, tools, evidence, linux=None):
    verified = app.prepare(folder, tools, check_only=True)
    raw = app.manifest()
    evidence = evidence.absolute()
    evidence.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="ag-test-") as temp:
        work = Path(temp).resolve()
        target, copy = work / "signed", work / "copy"

        def call(*args, data=b"", fail=False, timeout=60):
            result = subprocess.run(args, cwd=work, input=data, capture_output=True,
                                    env={"PATH": "/usr/bin:/bin", "HOME": str(work), "TMPDIR": str(work),
                                         "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}, timeout=timeout)
            if result.returncode != int(fail):
                raise AssertionError(f"{Path(args[0]).name} returned {result.returncode} · {result.stderr.decode()[:280]}")
            return result.stdout

        def ssh(*args, data=b""):
            return call("/usr/bin/ssh-keygen", *args, data=data)

        ssh("-q", "-t", "ed25519", "-N", "", "-C", "disposable-test", "-f", "test")
        pin = ssh("-lf", "test.pub", "-E", "sha256").decode().split()[1]
        namespace = app.check.NAMESPACE

        def sign(message, purpose=namespace):
            return ssh("-Y", "sign", "-f", "test", "-n", purpose, "-O", "hashalg=sha512", data=message)

        proof = sign(raw)
        other = [sign(operator.manifest(operator.UX_RELEASE)), sign(operator.manifest(operator.LAB_RELEASE)),
                 sign(raw, operator.delivery.PRACTICE), sign(raw + b"\n")]
        (work / "test").unlink()
        (work / "test.sig").write_bytes(proof)
        cli = [sys.executable, "-ISB"]
        stage = json.loads(call(*cli, ROOT / "scripts/build_institution_receiving.py", "stage", "--folder", folder,
                                "--output", target, "--signature", work / "test.sig", "--public-key",
                                work / "test.pub", "--fingerprint", pin))
        assert stage["signature_verified"] and not stage["production_approved"] and stage["files"] == 7
        assert b"disposable-test" not in (target / "publisher.pub").read_bytes()
        program = tools / "Autograde-Receive.pyz"
        command = [*cli, program, "--received", target, "--fingerprint", pin]
        for bad in other:
            (target / "delivery.json.sig").write_bytes(bad)
            call(*command, "--output", copy, fail=True)
            assert not copy.exists()
        (target / "delivery.json.sig").write_bytes(proof)
        call(*command, "--check")
        call(*command, "--output", copy)
        call(*command, "--output", copy, fail=True)
        receipt = json.loads((copy / "receipt.json").read_bytes())
        assert receipt["signature_verified"] and not receipt["receipt_signed"] and not receipt["production_approved"]
        assert receipt["signer_fingerprint"] == pin and len(receipt["artifacts"]) == 7
        for item in receipt["artifacts"]:
            dest = copy / "artifacts" / item["name"]
            assert not dest.samefile(target / "artifacts" / item["name"])
            with dest.open("rb") as stream:
                assert file_digest(stream, "sha256").hexdigest() == item["sha256"]
            assert not dest.stat().st_mode & 0o077
        head = target / "artifacts" / "Autograde-Ubuntu-Field-R10.49.50.zip"
        with head.open("r+b") as stream:
            def flip():
                stream.seek(-1, 2)
                byte = stream.read(1)
                stream.seek(-1, 2)
                stream.write(bytes([byte[0] ^ 1]))
                stream.flush()
            flip()
            call(*command, "--output", work / "changed", fail=True)
            assert not (work / "changed").exists() and not list(work.glob(".ag-receive-*"))
            flip()
        subprocess.run(["node", ROOT / "tests/isolated/check_institution_receiving.cjs", tools, target, pin,
                        evidence / "browser"], cwd=ROOT, check=True, timeout=145)
        if linux:
            # Allow a local, isolated Linux runner to copy only the synthetic test set.
            trial = subprocess.run([linux, program, target, pin], cwd=ROOT, check=True, timeout=180,
                                   stdout=subprocess.PIPE)
            summary = json.loads(trial.stdout)
            assert summary["cli_sha256"] == verified["verifiers"][program.name]
            assert summary["manifest_sha256"] == sha256(raw).hexdigest()
            assert summary["signature_verified"] and not summary["production_approved"] and not summary["network"]
            (evidence / "linux.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    result = dict(verified, actual_publisher=False, rehearsal_only=True, copied_files=7,
                  cli_check=True, signed_with_disposable_key=True, actual_key_retained=False,
                  rejected=["operator-only", "earlier-operator", "practice", "changed-manifest", "existing-copy",
                            "last-byte-field-zip"], linux_runner=bool(linux), manifest_sha256=sha256(raw).hexdigest())
    with (evidence / "terminal.json").open("x") as dest:
        json.dump(result, dest, indent=2, sort_keys=True)
        dest.write("\n")
    print("기관 평가 전체 자료 · 임시 키 시험 완료")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False)
    for arg in ("folder", "tools", "evidence", "linux"):
        parser.add_argument("--" + arg, type=lambda s: Path(s).absolute(), required=arg != "linux")
    run(**vars(parser.parse_args()))
