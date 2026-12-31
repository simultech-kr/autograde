"""Rehearse the .52 through .54 intake CLI in a disposable Ubuntu 24.04 container.

Requires a locally cached Ubuntu image and Python 3.12 -ISB. Only the blank
OS preparation container uses networking. All material enters the offline
container on stdin, without any host mount or signing key.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare_installed_ubuntu50 import APT, BASE, Engine, read, require, save


ROOT = HERE.parents[1]
MACHINE = {"arm64": "aarch64", "amd64": "x86_64"}
KITS = {
    52: "1797ab5ead7614afab92b9149d995d4e62a4bc35d9dbf0dfdf6052e5c742991b",
    53: "578d612a6623b0218ce25b48cd095ce296f59ef376d2c66d73049ebc0dc46d3f",
    54: "11412a00a9093e6a76d43811582a5ecb3c03250bd646b0085424e3ebf88dbc9a",
}
COMPACT_INDICES = {
    52: "b003104b471fef41c6074349523a494c598c9917babb4c8ecd428ab709f79480",
    53: "dd89e61879cc1c468b903261f41bc4f1f550cc67bae68164d24b9ed5b1562a44",
    54: "53c20f1b138c4218482dc95241495f5f4fdd8cc92061d00511a197a9a8ee97de",
}
PINS = {
    52: {
        "delivery.json": "34172d7afbdcfbf1a7a04d01e04542705a413b95b15a026a31a9ce639a5b068d",
        "Autograde-Receive.pyz": "fca2f49c5547f7d4d50979d0c74ab7d9d6bddead9c3080c9ea6537e829dd2c37",
    },
    53: {
        "delivery.json": "2e0bb89a5cb0c592405d2bdfcadc3fce9f32ec0fcae6220bd7ac266a22a33cf2",
        "Autograde-Receive.pyz": "7a58c7aae6012de791219e181b9e6a5e1748292e64ae59b60f05a7e399b340ce",
        "Autograde-Rebuild.pyz": "292f657ac2423ad061af68c81d124c150ffd30ff0192e2a94b61bb12da563a7c",
    },
    54: {
        "delivery.json": "b5727e57e590384d8971572a7b28717eb77aebfcb2388e18c7fe309dc4042895",
        "Autograde-Receive.pyz": "c04e48e20c69e6f071582b1eb51c1e5a19578aeb7715f3950837aa65b7e15ba7",
        "Autograde-Rebuild.pyz": "e4848a416c892ad78f00d512e50bb20b94c90de37bbcdceeaa4b2707d441b4d6",
    },
}
SETUP = r"""
umask 077
test "$(id -u)" = 1000
test "$(wc -l </proc/net/route)" = 1
tar --no-same-owner --no-same-permissions -xf -
sha256sum --quiet -c INPUTS
exec /usr/bin/python3.12 -ISB trial.py "$1" "$2"
"""
GUEST = r"""
from hashlib import file_digest
import json, os, platform, subprocess, sys
from pathlib import Path
from zipfile import ZipFile

assert __debug__ and sys.version_info[:2] == (3, 12)
assert os.getuid() == os.geteuid() == 1000
assert len(Path('/proc/net/route').read_text().splitlines()) == 1
assert not Path('/var/run/docker.sock').exists()
arch, release = sys.argv[1:]
rebuild = release in ('R10.49.53', 'R10.49.54')
pin = Path('test.pin').read_text()
invalid = 'SHA256:' + ('A' if pin[7] != 'A' else 'B') + pin[8:]
summary = dict(ubuntu=platform.freedesktop_os_release()['VERSION_ID'], machine=platform.machine(),
               python=sys.version.split()[0], cases={})

def digest(path):
    with path.open('rb') as source:
        return file_digest(source, 'sha256').hexdigest()

def invoke(root, args, dest=None, *, fingerprint=pin, reject=False):
    cmd = [sys.executable, '-ISB', 'Autograde-Receive.pyz', '--received', root,
           '--fingerprint', fingerprint, *args]
    cmd.extend(['--check'] if dest is None else ['--output', dest])
    run = subprocess.run(cmd, capture_output=True, timeout=120)
    assert run.returncode == int(reject), ('unexpected CLI status', run.returncode, reject)
    if reject:
        assert not run.stdout and '수령 확인 중단' in run.stderr.decode()
        assert not list(Path.cwd().glob('.ag-receive-*'))
    else:
        assert '발행자 서명과 선택한 파일 일치' in run.stdout.decode()

for mode, options in [('install', ['--install','standard','ubuntu-' + arch]), ('update', ['--update'])]:
    root, output, rejected = Path(mode), Path('copy-' + mode), Path('refused-' + mode)
    original, = (root / 'artifacts').iterdir()
    before = digest(original)
    invoke(root, options)
    invoke(root, options, output)
    verified = output / 'verified'
    copied = verified / 'artifacts' / original.name
    assert not original.samefile(copied) and digest(copied) == before
    assert all(not p.stat().st_mode & 0o077 for p in [output, *output.rglob('*')])
    record = json.loads((output / 'receipt.json').read_bytes())
    assert record['schema'] == 'autograde.institution-receipt.v1'
    assert record['release'] == release
    assert record['signature_verified'] is True and record['receipt_signed'] is False
    assert record['production_approved'] is False and record['signer_fingerprint'] == pin
    assert record['manifest_sha256'] == digest(root / 'delivery.json')
    assert record['signature_sha256'] == digest(root / 'delivery.json.sig')
    assert record['artifacts'] == [dict(name=original.name, sha256=before, size=original.stat().st_size,
                                        release=release, audience='institution')]
    invoke(verified, options)
    invoke(root, options, output, reject=True)
    assert digest(copied) == before
    invoke(root, options, rejected, fingerprint=invalid, reject=True)
    wrong = ['--update'] if mode == 'install' else ['--install','standard','ubuntu-' + arch]
    invoke(root, wrong, rejected, reject=True)
    proof = root / 'delivery.json.sig'
    proof_bytes = proof.read_bytes()
    if rebuild:
        proof.write_bytes(Path('previous.sig').read_bytes())
        invoke(root, options, rejected, reject=True)
        assert not rejected.exists()
    proof.write_bytes(proof_bytes[:-10])
    invoke(root, options, rejected, reject=True)
    proof.write_bytes(proof_bytes)
    with original.open('r+b') as stream:
        stream.seek(-1, 2)
        value = stream.read(1)[0]
        stream.seek(-1, 2)
        stream.write(bytes([value ^ 1]))
    assert digest(original) != before
    invoke(root, options, rejected, reject=True)
    assert not rejected.exists() and digest(copied) == before
    invoke(verified, options)
    summary['cases'][mode] = dict(archive=original.name, sha256=before, copy_reverified=True,
        private_permissions=True, wrong_fingerprint_refused=True, wrong_task_refused=True,
        invalid_signature_refused=True, same_size_change_refused=True, overwrite_refused=True)
    if rebuild:
        summary['cases'][mode]['previous_release_signature_refused'] = True
if rebuild:
    # Rebuild from only the old compact file and the verified update. Independently
    # compare with the matching inner file in the verified installation package.
    previous = Path.cwd() / f'Autograde-Compact-standard-ubuntu-{arch}.zip'
    old_pin = digest(previous)
    update, = (Path.cwd() / 'copy-update/verified/artifacts').iterdir()
    new_dir = Path.cwd() / 'new-directory'
    cmd = [sys.executable, '-ISB', 'Autograde-Rebuild.pyz', '--previous', previous,
           '--update', update, '--output', new_dir]
    reply = json.loads(subprocess.check_output(cmd, timeout=120))
    assert subprocess.run(cmd, capture_output=True, timeout=30).returncode == 1
    new_file, = new_dir.iterdir()
    outer, = Path('copy-install/verified/artifacts').iterdir()
    with ZipFile(outer) as kit, kit.open(previous.name) as inner:
        expected = file_digest(inner, 'sha256').hexdigest()
    assert reply == dict(ok=True, release=release, file=previous.name, sha256=expected,
                         installation_changed=False, production_approved=False)
    assert new_file.name == previous.name and not new_file.is_symlink() and digest(new_file) == expected
    assert old_pin == digest(previous) != expected and digest(update) == summary['cases']['update']['sha256']
    summary['reconstruction'] = dict(tool_sha256=digest(Path('Autograde-Rebuild.pyz')), input_sha256=old_pin,
        output_sha256=expected, original_inputs_unchanged=True, overwrite_refused=True, install_zip_matched=True)
print(json.dumps(summary, sort_keys=True))
"""


def receiver(kit_dir, number):
    # The CLI and manifest must also be the files inside the independent ZIP.
    archive = read(kit_dir / f"Autograde-Intake-R10.49.{number}.zip", 8 << 20)
    require(sha256(archive).hexdigest() == KITS[number], "Independent intake ZIP does not match this release.")
    checked = {}
    with ZipFile(BytesIO(archive)) as kit:
        for name, pin in PINS[number].items():
            content = read(kit_dir / name, (6 << 20) if name == "Autograde-Rebuild.pyz" else (128 << 10))
            require(kit.read(name) == content and sha256(content).hexdigest() == pin,
                    "Independent intake kit and reviewed CLI do not match.")
            checked[name] = content
    return checked


def compact_archive(folder, number, arch):
    index = read(ROOT / f"docs/testing/assets/compact{number}/SHA256SUMS", 4096)
    require(sha256(index).hexdigest() == COMPACT_INDICES[number], f"Unexpected compact .{number} kit list.")
    name = f"Autograde-Compact-standard-ubuntu-{arch}.zip"
    data = read(folder / name, 160 << 20)
    require(f"{sha256(data).hexdigest()}  {name}" in index.decode("ascii").splitlines(),
            f"Unexpected .{number} inspection kit.")
    return name, data


def prepare_payload(options, stream):
    release = f"R10.49.{options.release}"
    checked = receiver(options.kit, options.release)
    manifest = checked["delivery.json"]
    rows = {row["name"]: row["sha256"] for row in json.loads(manifest)["artifacts"]}
    sums = {}
    with TemporaryDirectory() as temp, tarfile.open(fileobj=stream, mode="w") as packed:
        work = Path(temp).resolve()

        def add(name, data):
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o600, len(data)
            packed.addfile(info, BytesIO(data))
            sums[name] = sha256(data).hexdigest()

        def ssh(*args, data=b""):
            return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=work, input=data, capture_output=True,
                                  check=True, timeout=20, env={"PATH": "/usr/bin:/bin", "HOME": str(work),
                                  "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}).stdout

        ssh("-q", "-t", "ed25519", "-N", "", "-C", "temporary-test", "-f", "key")
        fp = ssh("-lf", "key.pub", "-E", "sha256").decode().split()[1]
        signature = work / "delivery.json.sig"
        sign = ("-Y", "sign", "-f", "key", "-n", "autograde-evaluation-v1@simultech-kr", "-O", "hashalg=sha512")
        signature.write_bytes(ssh(*sign, data=manifest))
        if options.release >= 53:
            old = options.release - 1
            file = "delivery.json" if old == 52 else f"delivery{old}.json"
            previous = read(ROOT / "scripts/portal_intake" / file, 16 << 10)
            require(sha256(previous).hexdigest() == PINS[old]["delivery.json"], f"Unexpected .{old} manifest.")
            add("previous.sig", ssh(*sign, data=previous))
            add("Autograde-Rebuild.pyz", checked["Autograde-Rebuild.pyz"])
            add(*compact_archive(options.media / f"Autograde-Compact-R10.49.{old}", old, options.arch))
        (work / "key").unlink()
        add("trial.py", GUEST.encode())
        add("test.pin", fp.encode("ascii"))
        add("Autograde-Receive.pyz", checked["Autograde-Receive.pyz"])
        cases = {"install": (f"Autograde-Server-{release}-standard-ubuntu-{options.arch}.zip",
                             ["--install", "standard", "ubuntu-" + options.arch]),
                 "update": (f"Autograde-Portal-Update-{release}.zip", ["--update"])}
        for mode, (name, args) in cases.items():
            target = work / mode
            cmd = [sys.executable, "-ISB", ROOT / "scripts/build_portal_intake.py", "stage",
                   "--release", str(options.release), "--media", options.media.absolute(),
                   "--output", target, "--signature", signature,
                   "--public-key", work / "key.pub", "--fingerprint", fp, *args]
            trial = subprocess.run(cmd, cwd=work, capture_output=True, timeout=90)
            require(trial.returncode == 0, "Could not stage the temporary " + mode + " handoff.")
            reply = json.loads(trial.stdout)
            require(reply["release"] == release and reply["signature_verified"] is True and reply["artifact"] == name
                    and reply["sha256"] == rows[name], "Unexpected synthetic handoff.")
            for field in ("delivery.json", "publisher.pub", "delivery.json.sig", "artifacts/" + name):
                add(f"{mode}/{field}", read(target / field, 160 << 20))
            require(sums[f"{mode}/artifacts/{name}"] == rows[name], "Staged file mismatch.")
        add("INPUTS", "".join(f"{digest}  {name}\n" for name, digest in sorted(sums.items())).encode())
    stream.seek(0)
    return {case: (name, rows[name]) for case, (name, _) in cases.items()}


def rehearse(options):
    release = f"R10.49.{options.release}"
    pins = PINS[options.release]
    if options.release == 54:
        # Keep this independent build outside the guest. The guest must reconstruct
        # the ZIP solely from the previous kit and the received update.
        folder = options.compact or options.media / f"Autograde-Compact-{release}"
        expected_compact = sha256(compact_archive(folder, options.release, options.arch)[1]).hexdigest()
    engine = Engine(secrets.token_hex(16), options.arch)
    require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                          "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing local Ubuntu base.")
    packages = APT.replace("python3.12-venv git libatomic1", "python3.12 openssh-client").replace(
        "dpkg-query -W python3.12 python3.12-venv", "dpkg-query -W python3.12 openssh-client")
    if options.arch == "amd64":
        packages = packages.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images = []
    try:
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        with TemporaryFile(dir=options.output.parent) as stream:
            expected = prepare_payload(options, stream)
            with engine.container(images[0], "bash", "-ec", SETUP, "rehearsal", options.arch, release) as job:
                trial = json.loads(engine.docker("start", "-ai", job, stdin=stream))
        require(trial["ubuntu"] == "24.04" and trial["machine"] == MACHINE[options.arch]
                and trial["cases"].keys() == expected.keys(), "Unexpected Ubuntu guest.")
        for mode, item in trial["cases"].items():
            require((item["archive"], item["sha256"]) == expected[mode], "Unexpected archive receipt.")
        if options.release == 54:
            result = trial["reconstruction"]
            require(result["tool_sha256"] == pins["Autograde-Rebuild.pyz"]
                    and result["output_sha256"] == expected_compact and result["install_zip_matched"] is True,
                    "Rebuilt Compact archive differs from the independent build.")
            result["independent_build_matched"] = True
    finally:
        engine.clean(images)
    return dict(ok=True, release=release, architecture=options.arch, ubuntu_image=BASE, apt_network=True,
                intake_network=False, host_mounts=False, unprivileged=True, synthetic_signer=True,
                publisher_verified=False, production_approved=False, redistribution_approved=False,
                cli_sha256=pins["Autograde-Receive.pyz"], manifest_sha256=pins["delivery.json"], **trial)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=tuple(KITS), default=52)
    parser.add_argument("--arch", required=True, choices=tuple(MACHINE))
    parser.add_argument("--compact", type=Path, help="Directory of the independently built .54 Compact ZIPs")
    for key in ("--kit", "--media", "--output"):
        parser.add_argument(key, required=True, type=Path)
    opts = parser.parse_args()
    require(not opts.compact or opts.release == 54, "--compact requires --release 54.")
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__ and os.getuid() == os.geteuid() != 0,
            "Use python3.12 -ISB without sudo.")
    os.umask(0o077)
    opts.output = opts.output.absolute()
    require(not os.path.lexists(opts.output) and opts.output.parent.resolve(strict=True) == opts.output.parent,
            "Specify an unused report path without links.")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    save(opts.output, rehearse(opts))
    print(f"Ubuntu 24.04 {opts.arch}: installation and upgrade ZIP intake passed.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error) if isinstance(error, ValueError) else "Ubuntu receipt rehearsal stopped.", file=sys.stderr)
        sys.exit(2)
