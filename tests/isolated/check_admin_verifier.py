"""Check the .62 verifier against actual admin bytes and a disposable test signer.

The only online phase prepares a blank Ubuntu image with Python and OpenSSH.
No publisher key, live classroom, host mount or production service is used.
"""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
from check_classroom55_receipt_cli import sign
from check_portal_intake_ubuntu import APT, BASE, Engine, MACHINE, SETUP
from scripts import build_admin_verifier as kit
from scripts.institution_receiving import receive
from scripts.qa_files import _read, _require, _cli_path


def guest():
    """Run identically from a scratch folder on macOS and in Ubuntu."""
    from hashlib import file_digest
    import json
    import os
    from pathlib import Path
    import platform
    import stat
    import subprocess
    import sys

    arch, version = sys.argv[1:]
    assert __debug__ and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
    if arch == "macos":
        assert sys.platform == "darwin"
        system = "macOS " + platform.mac_ver()[0]
    else:
        assert os.getuid() == os.getgid() == 1000 and sys.platform == "linux"
        assert len(Path("/proc/net/route").read_text().splitlines()) == 1 and not Path("/var/run/docker.sock").exists()
        osinfo = platform.freedesktop_os_release()
        assert osinfo["ID"] == "ubuntu" and osinfo["VERSION_ID"] == "24.04"
        system = osinfo["PRETTY_NAME"]
    def digest(p):
        with p.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()

    source = Path("admin")
    expected = {f.name: digest(f) for f in source.iterdir()}
    assert len(expected) == 6
    pin = Path("test.pin").read_text()
    other = "SHA256:" + ("B" if pin[7] == "A" else "A") + pin[8:]
    attempts = []
    output = Path("보관 사본")
    signed = ["--signature", "test.sig", "--public-key", "test.pub", "--fingerprint", pin]

    def run(args, *, error=None, folder=source):
        command = [sys.executable, "-ISB", "Autograde-Receive.pyz", "--folder", folder, "--json", *args]
        proc = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
        assert not list(Path.cwd().glob(".ag-receive-*"))
        if error:
            assert proc.returncode == 1 and not proc.stdout and "확인 중단" in proc.stderr.decode(), error
            assert not Path("rejected").exists()
            attempts.append(error)
            return
        assert not proc.stderr and proc.returncode == 0, proc.stderr.decode()[:180]
        record = json.loads(proc.stdout)
        assert record["release"] == version and record["files_matched"] and record["files"] == 6
        assert not record["receipt_signed"] and not record["production_approved"] and not record["redistribution_approved"]
        assert record["includes_server_source"] and record["includes_private_grading_material"]
        assert record["manifest_sha256"] == digest(Path("delivery.json"))
        return record

    first = run(["--files-only"])
    assert not first["signature_verified"] and not first["copied"]
    run(["--files-only", "--output", "rejected"], error="unsigned_copy")
    run(signed[:-2], error="fingerprint_missing")
    run([*signed[:-1], other, "--output", "rejected"], error="fingerprint_changed")
    run([signed[0], "other.sig", *signed[2:], "--output", "rejected"], error="other_manifest")
    signed_check = run(signed)
    assert signed_check["signature_verified"] and not signed_check["copied"]
    run([*signed, "--output", "admin/nested"], error="nested_destination")
    assert not (source / "nested").exists()
    confirm = run([*signed, "--output", output])
    assert confirm["copied"] and confirm["signature_verified"] and confirm["signer_fingerprint"] == pin
    assert json.loads((output / "receipt.json").read_bytes()) == confirm
    assert {x.name for x in output.iterdir()} == {"receipt.json", "delivery.json", "delivery.json.sig", "publisher.pub", "artifacts"}
    assert digest(output / "delivery.json") == confirm["manifest_sha256"]
    assert digest(output / "delivery.json.sig") == confirm["signature_sha256"]
    assert digest(Path("test.sig")) == confirm["received_signature_sha256"]
    copy = output / "artifacts"
    assert {f.name: digest(f) for f in copy.iterdir()} == expected
    assert all(not f.samefile(source / f.name) for f in copy.iterdir())
    assert all(not stat.S_IMODE(f.lstat().st_mode) & 0o077 for f in (output, *output.rglob("*")))
    again = run(["--signature", output / "delivery.json.sig", "--public-key", output / "publisher.pub",
                 "--fingerprint", pin], folder=copy)
    assert again["signature_verified"]
    run([*signed, "--output", output], error="existing_output")
    assert json.loads((output / "receipt.json").read_bytes()) == confirm
    for path in sorted(copy.iterdir()):
        with path.open("r+b") as stream:
            # Include a change beyond the first two blocks of the larger ZIP.
            offset = path.stat().st_size - 1
            stream.seek(offset)
            old = stream.read(1)
            stream.seek(offset)
            stream.write(bytes([old[0] ^ 1]))
            stream.flush()
            run([*signed, "--output", "rejected"], folder=copy, error="changed_" + path.name)
            stream.seek(offset)
            stream.write(old)
        assert digest(path) == expected[path.name]
    assert {f.name: digest(f) for f in source.iterdir()} == expected
    print(json.dumps(dict(system=system, cpu=platform.machine(), python=platform.python_version(),
                          handout=expected, copied_and_rechecked=True, private_modes=True,
                          rejected=attempts, unsigned_distinguished=True, original_unchanged=True,
                          test_signature_verified=True, tool_sha256=digest(Path("Autograde-Receive.pyz")),
                          manifest_sha256=confirm["manifest_sha256"], passed=True), sort_keys=True))


def payload(folder, files):
    raw = files["delivery.json"]
    with TemporaryDirectory() as private:
        work = Path(private).resolve()
        # The signing helper destroys its key before it returns. A second,
        # correctly signed but different manifest must never validate here.
        pin, headers = sign(work, {"test": raw, "other": raw + b"\n"})
    data = {"trial.py": (getsource(guest) + "\nguest()\n").encode(),
            "test.pin": pin.encode("ascii"), "test.pub": headers["test"]["publisher.pub"],
            "test.sig": headers["test"]["delivery.json.sig"], "other.sig": headers["other"]["delivery.json.sig"],
            "delivery.json": raw, kit.CLI: files[kit.CLI]}
    for row in kit.recipient.catalog(raw):
        blob = _read(folder / row["name"], row["size"])
        _require(sha256(blob).hexdigest() == row["sha256"], "파일 변경")
        data["admin/" + row["name"]] = blob
    return data


def mac(data, *, version=kit.recipient.VERSION):
    with TemporaryDirectory() as private:
        root = Path(private).resolve()
        (root / "admin").mkdir(mode=0o700)
        for name, blob in data.items():
            receive._write(root / name, blob)
        cmd = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
               sys.executable, "-ISB", "trial.py", "macos", version]
        raw = subprocess.check_output(cmd, timeout=150, cwd=root,
                                      env={"PATH": "/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root)})
    _require(not root.exists(), "임시 시험 폴더 확인")
    return json.loads(raw)


def ubuntu(data, arch, *, version=kit.recipient.VERSION):
    engine = Engine(secrets.token_hex(16), arch)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                          "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Ubuntu 원본과 CPU 확인")
    packages = APT.replace("python3.12-venv git libatomic1", "python3.12 openssh-client").replace(
        "dpkg-query -W python3.12 python3.12-venv", "dpkg-query -W python3.12 openssh-client")
    if arch == "amd64":
        packages = packages.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images = []
    with TemporaryFile() as bundle:
        with tarfile.open(fileobj=bundle, mode="w") as archive:
            contents = dict(data, INPUTS=kit.sums({n: sha256(b).hexdigest() for n, b in data.items()}))
            for name, blob in contents.items():
                _require(not Path(name).is_absolute() and ".." not in Path(name).parts, "경로 확인")
                item = tarfile.TarInfo(name)
                item.size, item.mode = len(blob), 0o600
                archive.addfile(item, BytesIO(blob))
        bundle.seek(0)
        try:
            with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
                engine.docker("start", "-a", apt)
                images.append(engine.commit(apt))
            with engine.container(images[0], "bash", "-ec", SETUP, "trial", arch, version) as task:
                reply = engine.docker("start", "-ai", task, stdin=bundle)
        finally:
            engine.clean(images)
    result = json.loads(reply)
    _require(result["cpu"] == MACHINE[arch], "실행 CPU 불일치")
    return dict(result, ubuntu_image=BASE, host_mounts=False, private_key_in_guest=False, prep_image_removed=True)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    for option in ("tool", "folder", "output"):
        parser.add_argument("--" + option, type=_cli_path, required=True)
    parser.add_argument("--arch", choices=["macos", *MACHINE], required=True)
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "일반 계정에서 Python 3.12 -ISB")
    _require(args.output.parent.resolve(strict=True) == args.output.parent and not os.path.lexists(args.output)
             and not any(args.output.is_relative_to(p) for p in (args.tool, args.folder)), "새 출력 경로가 필요합니다.")
    before = kit.build(args.folder, args.tool, check=True)
    data = payload(args.folder, kit.contents())
    result = mac(data) if args.arch == "macos" else ubuntu(data, args.arch)
    _require(result["passed"] and result["test_signature_verified"] and len(set(result["rejected"])) == 12
             and result["tool_sha256"] == before["sha256"][kit.CLI] and result["manifest_sha256"] == kit.recipient.PIN
             and before == kit.build(args.folder, args.tool, check=True), "검증 결과 불일치")
    result.update(release=kit.recipient.VERSION, synthetic_signer=True, publisher_verified=False,
                  production_approved=False, private_key_removed_before_test=True, trial_network=False,
                  scratch_removed=True)
    receive._write(args.output, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    os.umask(0o077)
    main()
