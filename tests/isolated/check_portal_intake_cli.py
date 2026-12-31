"""Exercise the packaged receiver on actual trial ZIPs without issuing publisher signatures."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_portal_intake as builder
from scripts.portal_intake import intake, catalog


def run(*command, cwd, data=None, status=0):
    reply = subprocess.run(command, env={"HOME": str(cwd), "LC_ALL": "C", "PATH": "/usr/bin:/bin",
                                        "SSH_ASKPASS_REQUIRE": "never"}, cwd=cwd, input=data,
                           capture_output=True, timeout=45)
    assert reply.returncode == status, (Path(command[0]).name, reply.returncode, reply.stderr.decode()[-270:])
    return reply.stdout


def disposable(work, raw, previous):
    with TemporaryDirectory(dir=work) as temporary:
        root = Path(temporary)
        command = "/usr/bin/ssh-keygen"
        run(command, "-q", "-t", "ed25519", "-N", "", "-C", "trial-only", "-f", "test", cwd=root)
        pin = run(command, "-lf", "test.pub", "-E", "sha256", cwd=root).decode().split()[1]
        sign = (command, "-Y", "sign", "-n", "autograde-evaluation-v1@simultech-kr", "-f", "test",
                "-O", "hashalg=sha512")
        proof = run(*sign, cwd=root, data=raw)
        if raw != previous:
            (work / "previous.sig").write_bytes(run(*sign, cwd=root, data=previous))
        public = (root / "test.pub").read_bytes()
    assert not root.exists()
    (work / "trial.sig").write_bytes(proof)
    (work / "trial.pub").write_bytes(public)
    return pin


def rebuild_all(work, media, update, release):
    def digest(path):
        with path.open("rb") as source:
            return file_digest(source, "sha256").hexdigest()

    listing = catalog.reference(f"compact{release}/SHA256SUMS").decode("ascii").splitlines()
    expected = {n: h for h, n in (line.split("  ") for line in listing) if n.endswith(".zip")}
    rebuilt = {}
    assert len(expected) == 6
    for name, pin in sorted(expected.items()):
        previous = media / f"Autograde-Compact-R10.49.{release-1}" / name
        with TemporaryDirectory(dir=work) as folder:
            if release >= 55:
                from issued_compact import issued
                previous = Path(folder) / name
                previous.write_bytes(issued(media, release-1, name))
            before = digest(previous)
            target = Path(folder) / "new-directory"
            command = (sys.executable, "-ISB", work / builder.REBUILD, "--previous", previous,
                       "--update", update, "--output", target)
            reply = json.loads(run(*command, cwd=work))
            assert reply == dict(ok=True, release=catalog.version(release), file=name, sha256=pin,
                                 installation_changed=False, production_approved=False)
            run(*command, cwd=work, status=1)
            result, = target.iterdir()
            assert result.name == name and not result.is_symlink()
            wrapper = name.replace("Compact-", f"Server-{catalog.version(release)}-")
            with ZipFile(catalog.source(media, wrapper, release)) as installer:
                assert digest(result) == pin == sha256(installer.read(name)).hexdigest()
            assert before == digest(previous) != pin
            rebuilt[name] = pin
    assert digest(update) == catalog.expected(release)[catalog.update(release)]
    return rebuilt


def exercise(args, work):
    # Compare against the independently supplied checker ZIP pin before extracting the CLI.
    contents = args.kit.read_bytes()
    assert sha256(contents).hexdigest() == args.sha256
    with ZipFile(BytesIO(contents)) as kit:
        sums = {f: h for h, f in (line.split("  ") for line in kit.read("SHA256SUMS").decode().splitlines())}
        assert set(kit.namelist()) == set(sums) | {"SHA256SUMS"}
        expected_files = 6 if args.release == 52 else 8
        if args.release == 61:
            name = builder.setup_name(args.release)
            assert name.encode() not in kit.read("delivery.json")
            assert sums[name] == catalog.SERIES[61].SETUP_ZIP_PIN
            assert kit.read(name) == builder.replacement_zip(args.release)
            expected_files += 1
        assert len(kit.namelist()) == expected_files
        assert all(sha256(kit.read(f)).hexdigest() == h for f, h in sums.items())
        raw = kit.read("delivery.json")
        assert raw == builder.manifest(args.release)
        if args.release in catalog.SERIES:
            for name, pin in builder.operator_files(args.release).items():
                assert sums[name] == pin and name.encode() not in raw
            assert kit.read(builder.operator_name(args.release)) == builder.operator_zip(args.release)
            (work / builder.REBUILD).write_bytes(kit.read(builder.REBUILD))
        (work / builder.CLI).write_bytes(kit.read(builder.CLI))
    previous = builder.manifest(max(52, args.release - 1))
    pin = disposable(work, raw, previous)
    launcher = (sys.executable, "-ISB", work / builder.CLI)
    update = catalog.update(args.release)
    options = [(catalog.install(ed, target, args.release), ("--install", ed, target)) for ed in intake.EDITIONS
               for target in intake.TARGETS] + [(update, ("--update",))]
    version, manifest_pin = catalog.version(args.release), catalog.manifest_pin(args.release)
    result, checks = {}, {}
    for name, flags in options:
        with TemporaryDirectory(dir=work) as folder:
            folder = Path(folder)
            sent, copy = folder / "sent", folder / "copy"
            stage = (sys.executable, "-ISB", ROOT / "scripts/build_portal_intake.py", "stage",
                     "--media", args.media, "--output", sent, "--public-key", work / "trial.pub",
                     "--fingerprint", pin, *flags)
            if args.release in catalog.SERIES:
                stage += ("--release", str(args.release))
                if name == update:
                    run(*stage, "--signature", work / "previous.sig", cwd=work, status=1)
                    assert not sent.exists() and not list(folder.glob(".ag-receive-*"))
                    checks["stage_previous_signature_refused"] = True
            staged = run(*stage, "--signature", work / "trial.sig", cwd=work)
            item = json.loads(staged)
            assert item["artifact"] == name and item["signature_verified"] and item["production_approved"] is False
            assert item["release"] == version and item["manifest_sha256"] == manifest_pin
            assert set((sent / "artifacts").iterdir()) == {sent / "artifacts" / name}
            if args.release in catalog.SERIES and name == update:
                # Same signer, previously approved manifest. Reject both the proof and the pair.
                (sent / "delivery.json.sig").write_bytes((work / "previous.sig").read_bytes())
                for label, body in (("signature", raw), ("pair", previous)):
                    (sent / "delivery.json").write_bytes(body)
                    run(*launcher, *flags, "--received", sent, "--fingerprint", pin,
                        "--output", copy, cwd=work, status=1)
                    assert not copy.exists() and not list(folder.glob(".ag-receive-*"))
                    checks[f"receiver_previous_{label}_refused"] = True
                (sent / "delivery.json").write_bytes(raw)
                (sent / "delivery.json.sig").write_bytes((work / "trial.sig").read_bytes())
                checks["operator_zip_sha256"] = sums[builder.operator_name(args.release)]
            run(*launcher, *flags, "--received", sent, "--fingerprint", pin, "--output", copy, cwd=work)
            record = json.loads((copy / "receipt.json").read_bytes())
            assert record["receipt_signed"] is False and record["signature_verified"] is True
            assert record["production_approved"] is False and record["signer_fingerprint"] == pin
            assert record["manifest_sha256"] == manifest_pin and record["release"] == version
            single, = record["artifacts"]
            path = copy / "verified/artifacts" / name
            with path.open("rb") as saved:
                digest = file_digest(saved, "sha256").hexdigest()
            assert digest == single["sha256"] == catalog.expected(args.release)[name]
            assert single["name"] == name and single["size"] == path.stat().st_size
            assert not path.stat().st_mode & 0o077
            run(*launcher, *flags, "--received", copy / "verified", "--fingerprint", pin, "--check", cwd=work)
            if args.release in catalog.SERIES and name == update:
                checks["rebuilt_sha256"] = rebuild_all(work, args.media, path, args.release)
                checks["rebuild_tool_sha256"] = sums[builder.REBUILD]
            # Modify only our disposable copy. Neither a matching name nor an old receipt is sufficient.
            with path.open("r+b") as fp:
                fp.seek(-1, 2)
                last = fp.read(1)[0]
                fp.seek(-1, 2)
                fp.write(bytes([last ^ 1]))
            refused = folder / "refused"
            run(*launcher, *flags, "--received", copy / "verified", "--fingerprint", pin,
                "--output", refused, cwd=work, status=1)
            assert not refused.exists() and not list(folder.glob(".ag-receive-*"))
            result[name] = dict(sha256=digest, bytes=single["size"], staged=True, verified_copy=True,
                                verified_again=True, same_size_change_refused=True)
    return dict(release=version, platform=sys.platform, python=sys.version.split()[0],
                receiver_sha256=sums[builder.CLI], tool_sha256=args.sha256, manifest_sha256=manifest_pin,
                synthetic_signer=True, publisher_verified=False, production_approved=False, results=result, **checks)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = ArgumentParser(allow_abbrev=False)
    for name in ("kit", "media", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--release", type=int, choices=catalog.RELEASES, default=52)
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Use a non-root test account with assertions enabled")
    os.umask(0o077)
    with TemporaryDirectory(prefix="intake-") as work:
        record = exercise(args, Path(work).resolve())
    with args.output.open("x", encoding="utf-8") as dest:
        json.dump(record, dest, indent=2, sort_keys=True)
        dest.write("\n")
