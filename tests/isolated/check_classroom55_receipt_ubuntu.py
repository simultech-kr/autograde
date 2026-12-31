"""Test one Ubuntu 24.04 CPU's receipt tools and both prior compact rebuilds.

Use Python 3.12 -ISB and an already cached Ubuntu base. Only the blank OS
preparation step uses APT networking. The unprivileged trial gets a fixed set
of files via stdin, no host mounts, no signing key and no network.
"""

import json
import os
import re
import secrets
import signal
import subprocess
import sys
import tarfile
from inspect import getsource
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_classroom55_receipt_cli as mac
from check_portal_intake_ubuntu import APT, BASE, MACHINE, SETUP, Engine, require, save
from issued_compact import issued

from scripts.delivery_signature import verify
from scripts.portal_intake import catalog
from scripts.portal_update import account_release as release
from scripts.qa_files import _cli_path, _read

TOOL = f"Autograde-Receipt-{release.VERSION}.zip"
CLI_PIN = "793cd471c9c6bad77f5fd4bf3a16a1625aa68f75da30c4e600888f5f3c188763"
CLI_PINS = {
    55: CLI_PIN,
    56: "5c603ff2f47ee03c15b6ad7487c63c84a4a1faa61f0afa6c32c51c5603ed9620",
    57: "4628fb171f360cad0d9f0ea648856246a0419b885ba5550605f329634e27fa25",
    58: "6d5a51a96ebc7a1e6d91c3f44dc9985b51994c4876999f6bb4f66f0676a4a0bb",
    59: "661a8d6a1b77fad4a9a0c8c95b221cf4619684ded838e611f31fdfa6b160ad26",
}
REBUILD = "Autograde-Rebuild.pyz"
EDITIONS = ("standard", "google")


def compare_bytes(rebuilt, server, classroom):
    """Read three independent streams in lockstep, including their final EOF."""
    from zipfile import ZipFile

    with (
        ZipFile(server) as first,
        ZipFile(classroom) as second,
        rebuilt.open("rb") as actual,
        first.open(rebuilt.name) as expected,
        second.open("server/" + rebuilt.name) as packaged,
    ):
        while True:
            block = actual.read(1 << 20)
            assert block == expected.read(1 << 20) == packaged.read(1 << 20)
            if not block:
                return


def guest():
    """This function and compare_bytes are the complete test program sent to Ubuntu."""
    import json
    import os
    import platform
    import subprocess
    import sys
    from hashlib import file_digest
    from pathlib import Path

    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1000
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert not Path("/var/run/docker.sock").exists()
    arch, version = sys.argv[1:]
    assert platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
    assert platform.machine() == {"arm64": "aarch64", "amd64": "x86_64"}[arch]
    pin = Path("test.pin").read_text()
    invalid = "SHA256:" + ("A" if pin[7] != "A" else "B") + pin[8:]

    def digest(path):
        with path.open("rb") as f:
            return file_digest(f, "sha256").hexdigest()

    def call(root, flags, output=None, fingerprint=pin, reject=False):
        mode = ["--check"] if output is None else ["--output", output]
        reply = subprocess.run(
            [
                sys.executable,
                "-ISB",
                "Autograde-Receive.pyz",
                "--received",
                root,
                "--fingerprint",
                fingerprint,
                *flags,
                *mode,
            ],
            check=False,
            capture_output=True,
            timeout=180,
            stdin=subprocess.DEVNULL,
        )
        assert reply.returncode == int(reject)
        assert not list(Path.cwd().glob(".ag-receive-*"))
        if reject:
            assert not reply.stdout and "수령 확인 중단" in reply.stderr.decode()
        else:
            assert (
                not reply.stderr
                and "발행자 서명과 선택한 파일 일치" in reply.stdout.decode()
            )

    cases, copies, rebuilt = {}, {}, {}
    actions = [
        (scope + "-" + ed, ["--" + scope, ed, "ubuntu-" + arch])
        for scope in ("classroom", "server")
        for ed in ("standard", "google")
    ]
    for label, flags in [*actions, ("update", ["--update"])]:
        root, out, refused = Path(label), Path("copy-" + label), Path("refused")
        (source,) = (root / "artifacts").iterdir()
        before = digest(source)
        call(root, flags)
        call(root, flags, out)
        verified = out / "verified"
        (copied,) = (verified / "artifacts").iterdir()
        assert (
            source.name == copied.name
            and not copied.samefile(source)
            and digest(copied) == before
        )
        assert all(
            not p.is_symlink() and not p.stat().st_mode & 0o077
            for p in [out, *out.rglob("*")]
        )
        record = json.loads((out / "receipt.json").read_bytes())
        assert (
            record["schema"] == "autograde.institution-receipt.v1"
            and record["release"] == version
        )
        assert (
            record["signature_verified"] is True and record["receipt_signed"] is False
        )
        assert (
            record["production_approved"] is False
            and record["signer_fingerprint"] == pin
        )
        assert record["manifest_sha256"] == digest(root / "delivery.json")
        assert record["signature_sha256"] == digest(root / "delivery.json.sig")
        assert record["artifacts"] == [
            {
                "name": source.name,
                "sha256": before,
                "size": source.stat().st_size,
                "audience": "institution",
                "release": version,
            }
        ]
        call(verified, flags)
        call(root, flags, out, reject=True)
        call(root, flags, refused, invalid, reject=True)
        foreign = (
            "server-standard" if label.startswith("classroom") else "classroom-standard"
        )
        wrong = [
            "--server" if foreign.startswith("server") else "--classroom",
            "standard",
            "ubuntu-" + arch,
        ]
        call(root, wrong, refused, reject=True)
        proof = root / "delivery.json.sig"
        original = proof.read_bytes()
        proof.write_bytes((Path(foreign) / proof.name).read_bytes())
        call(root, flags, refused, reject=True)
        proof.write_bytes(original)
        with source.open("r+b") as f:
            f.seek(-1, 2)
            last = f.read(1)
            f.seek(-1, 2)
            f.write(bytes([last[0] ^ 1]))
        call(root, flags, refused, reject=True)
        assert not os.path.lexists(refused) and digest(copied) == before
        with source.open("r+b") as f:
            f.seek(-1, 2)
            f.write(last)
        assert digest(source) == before
        copies[label] = copied.absolute()
        cases[label] = {
            "archive": source.name,
            "sha256": before,
            "copy_reverified": True,
            "private_permissions": True,
            "wrong_fingerprint_refused": True,
            "wrong_task_refused": True,
            "cross_signature_refused": True,
            "same_size_change_refused": True,
            "overwrite_refused": True,
        }
    for ed in ("standard", "google"):
        previous = Path.cwd() / f"Autograde-Compact-{ed}-ubuntu-{arch}.zip"
        old = digest(previous)
        dest = Path.cwd() / ("rebuilt-" + ed)
        cmd = [
            sys.executable,
            "-ISB",
            "Autograde-Rebuild.pyz",
            "--previous",
            previous,
            "--update",
            copies["update"],
            "--output",
            dest,
        ]
        reply = json.loads(
            subprocess.check_output(cmd, timeout=240, stderr=subprocess.PIPE)
        )
        assert (
            subprocess.run(cmd, timeout=30, capture_output=True, check=False).returncode
            == 1
        )
        (result,) = dest.iterdir()
        assert (
            result.name == previous.name
            and not result.is_symlink()
            and not result.stat().st_mode & 0o077
        )
        compare_bytes(result, copies["server-" + ed], copies["classroom-" + ed])
        new = digest(result)
        assert reply == {
            "ok": True,
            "release": version,
            "file": result.name,
            "sha256": new,
            "installation_changed": False,
            "production_approved": False,
        }
        assert (
            digest(previous) == old != new
            and digest(copies["update"]) == cases["update"]["sha256"]
        )
        rebuilt[ed] = {
            "input_sha256": old,
            "output_sha256": new,
            "server_bytes_matched": True,
            "classroom_bytes_matched": True,
            "original_inputs_unchanged": True,
            "overwrite_refused": True,
        }
    print(
        json.dumps(
            {
                "ubuntu": "24.04",
                "machine": platform.machine(),
                "python": sys.version.split()[0],
                "cases": cases,
                "reconstruction": rebuilt,
            },
            sort_keys=True,
        )
    )


def receiver(tool, pin, number=55):
    """Only execute the pinned programs inside the independently verified receipt ZIP."""
    filename = f"Autograde-Receipt-{catalog.version(number)}.zip"
    path = tool / filename if tool.is_dir() else tool
    raw = _read(path, 10 << 20)
    require(
        path.name == filename and verify._digest(pin) and mac.digest(raw) == pin,
        "receipt ZIP",
    )
    expected = {
        mac.CLI: CLI_PINS[number],
        REBUILD: catalog.SERIES[number].REBUILD_PIN,
        **{f"manifests/{k}/delivery.json": v for k, v in mac.INVENTORIES[number].items()},
    }
    files = {}
    with ZipFile(BytesIO(raw)) as archive:
        for name, expected_pin in expected.items():
            require(
                archive.namelist().count(name) == 1
                and archive.getinfo(name).file_size < 6 << 20,
                "receipt entry",
            )
            data = archive.read(name)
            require(mac.digest(data) == expected_pin, "receiver component")
            if tool.is_dir():
                require(data == _read(tool / name, 6 << 20), "unpacked tool")
            files[name] = data
    return files


def compact_pins(number):
    raw = catalog.reference(f"compact{number}/SHA256SUMS").decode("ascii")
    return {
        name: pin
        for pin, name in (s.split("  ") for s in raw.splitlines())
        if name.endswith(".zip")
    }


def prepare_payload(args, stream):
    number = getattr(args, 'release', 55)
    tools = receiver(args.tool, args.sha256, number)
    manifests = {k: tools[f"manifests/{k}/delivery.json"] for k in mac.INVENTORIES[number]}
    rows, notes = {}, {}
    with TemporaryDirectory() as tmp, tarfile.open(fileobj=stream, mode="w") as archive:
        work = Path(tmp).resolve()
        fp, headers = mac.sign(work, manifests)

        def add(name, data):
            require(
                name not in notes
                and not name.startswith("/")
                and ".." not in name.split("/"),
                "tar",
            )
            item = tarfile.TarInfo(name)
            item.mode, item.size = 0o600, len(data)
            archive.addfile(item, BytesIO(data))
            notes[name] = mac.digest(data)

        add(
            "trial.py",
            (
                getsource(compare_bytes) + "\n" + getsource(guest) + "\nguest()\n"
            ).encode(),
        )
        add("test.pin", fp.encode("ascii"))
        for name in (mac.CLI, REBUILD):
            add(name, tools[name])
        for edition in EDITIONS:
            name = f"Autograde-Compact-{edition}-ubuntu-{args.arch}.zip"
            # Only the previous verified server ZIP may supply the compact baseline.
            add(name, issued(args.media, number - 1, name))
            require(notes[name] == compact_pins(number - 1)[name], "previous Compact")
        for scope, flags, path in mac.selections(args.media, number):
            if flags != ("--update",) and flags[-1] != "ubuntu-" + args.arch:
                continue
            mode = "update" if flags == ("--update",) else scope + "-" + flags[1]
            row = verify._select(manifests[scope], path.name, "institution")
            with TemporaryDirectory(dir=work) as parent:
                folder = Path(parent) / mode
                report = json.loads(
                    mac.launch(
                        work,
                        *mac.PYTHON,
                        mac.STAGE,
                        "stage",
                        "--release",
                        str(number),
                        "--media",
                        args.media,
                        *flags,
                        "--output",
                        folder,
                        "--signature",
                        work / (scope + ".sig"),
                        "--public-key",
                        work / "trial.pub",
                        "--fingerprint",
                        fp,
                    )
                )
                require(
                    report["signature_verified"] is True
                    and report["manifest_sha256"] == mac.INVENTORIES[number][scope]
                    and report["artifact"] == path.name
                    and report["release"] == catalog.version(number),
                    "stage",
                )
                mac.inspect(folder, headers[scope], row)
                for field in sorted(headers[scope]):
                    add(mode + "/" + field, headers[scope][field])
                artifact = "artifacts/" + path.name
                add(mode + "/" + artifact, _read(folder / artifact, 160 << 20))
                require(notes[mode + "/" + artifact] == row["sha256"], "transfer")
                rows[mode] = (path.name, row["sha256"])
        require(len(rows) == 5 and len(notes) == 26, "inputs")
        add(
            "INPUTS",
            "".join(f"{pin}  {name}\n" for name, pin in sorted(notes.items())).encode(),
        )
    stream.seek(0)
    return rows


def validate(raw, arch, rows, number=55):
    """Do not copy unknown guest fields, errors or signing information into host evidence."""
    require(len(raw) < 16384, "guest result")
    trial = json.loads(raw, object_pairs_hook=verify._unique)
    require(re.fullmatch(r"3\.12\.[0-9]{1,3}", trial["python"]), "guest Python")
    cases = {
        mode: {
            "archive": name,
            "sha256": pin,
            "copy_reverified": True,
            "private_permissions": True,
            "wrong_fingerprint_refused": True,
            "wrong_task_refused": True,
            "cross_signature_refused": True,
            "same_size_change_refused": True,
            "overwrite_refused": True,
        }
        for mode, (name, pin) in rows.items()
    }
    rebuilt = {}
    for edition in EDITIONS:
        name = f"Autograde-Compact-{edition}-ubuntu-{arch}.zip"
        rebuilt[edition] = {
            "input_sha256": compact_pins(number - 1)[name],
            "output_sha256": compact_pins(number)[name],
            "server_bytes_matched": True,
            "classroom_bytes_matched": True,
            "original_inputs_unchanged": True,
            "overwrite_refused": True,
        }
    expected = {
        "ubuntu": "24.04",
        "machine": MACHINE[arch],
        "python": trial["python"],
        "cases": cases,
        "reconstruction": rebuilt,
    }
    require(
        json.dumps(trial, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "guest evidence",
    )
    return expected


def rehearse(args):
    number = getattr(args, 'release', 55)
    spec = catalog.SERIES[number]
    with TemporaryFile(dir=args.output.parent) as stream:
        rows = prepare_payload(args, stream)
        engine = Engine(secrets.token_hex(16), args.arch)
        require(
            engine.docker(
                "image",
                "inspect",
                "--platform",
                engine.platform,
                "--format",
                "{{.Os}}/{{.Architecture}}",
                BASE,
            )
            == engine.platform,
            "cached Ubuntu base",
        )
        packages = APT.replace(
            "python3.12-venv git libatomic1", "python3.12 openssh-client"
        ).replace(
            "dpkg-query -W python3.12 python3.12-venv",
            "dpkg-query -W python3.12 openssh-client",
        )
        if args.arch == "amd64":
            packages = packages.replace(
                "ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/"
            )
        images = []
        try:
            with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
                engine.docker("start", "-a", apt)
                images.append(engine.commit(apt))
            with engine.container(
                images[0], "bash", "-ec", SETUP, "trial", args.arch, spec.VERSION
            ) as job:
                raw = engine.docker(
                    "start", "-ai", job, stdin=stream, stderr=subprocess.PIPE
                )
            result = validate(raw, args.arch, rows, number)
        finally:
            engine.clean(images)
    return dict(
        ok=True,
        release=spec.VERSION,
        architecture=args.arch,
        ubuntu_image=BASE,
        apt_network=True,
        intake_network=False,
        host_mounts=False,
        user="1000:1000",
        synthetic_signer=True,
        private_key_in_guest=False,
        publisher_verified=False,
        production_approved=False,
        redistribution_approved=False,
        receipt_zip_sha256=args.sha256,
        cli_sha256=CLI_PINS[number],
        rebuild_sha256=spec.REBUILD_PIN,
        manifest_sha256=mac.INVENTORIES[number],
        **result,
    )


def main():
    parser = verify._Parser(description=__doc__, allow_abbrev=False)
    for name in ("tool", "media", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--release", type=int, choices=tuple(CLI_PINS), default=55)
    parser.add_argument("--arch", choices=tuple(MACHINE), required=True)
    args = parser.parse_args()
    require(
        sys.version_info[:2] == (3, 12)
        and sys.flags.isolated
        and sys.flags.no_site
        and __debug__
        and sys.dont_write_bytecode
        and os.getuid() == os.geteuid() != 0,
        "Python 3.12 -ISB",
    )
    require(
        args.output.suffix == ".json"
        and not os.path.lexists(args.output)
        and args.output.parent.resolve(strict=True) == args.output.parent
        and all(
            p.resolve(strict=True) == p and not args.output.is_relative_to(p)
            for p in (args.media, args.tool)
        ),
        "paths",
    )
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    save(args.output, rehearse(args))
    print(f"Ubuntu 24.04 {args.arch} · ZIP 5개 수령과 두 설치판의 내부 파일 대조 통과")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, Exception):  # noqa: BLE001 - keep paths and signatures private
        sys.exit(
            "Ubuntu 수령 시험 중단 · 실행 환경, 원본 지문, 로컬 이미지 및 새 결과 경로를 확인하세요."
        )
