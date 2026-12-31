"""End-to-end checks of the single-ZIP recipient using isolated, ephemeral test signatures."""
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from scripts import build_publication_install as packaging
from scripts import first_class_receiving as intake
from scripts.build_ubuntu_handoff import Fingerprint
from scripts.ubuntu_release import FIRST_CLASS

pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="POSIX installation checker")
HOST = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine())
CHOICES = tuple(f"{ed}-{cpu}" for ed in ("standard", "google") for cpu in ("amd64", "arm64"))
PRIVATE = "private-example-lab"
SITE = Path(".venv/lib/python3.12/site-packages/autograde")
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"


def digest(data):
    return sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)


def install(root):
    # The checker reads the wheel and installed files, never imports them.
    module = b'raise RuntimeError("must never import installed code")'
    wheel = packaging._bundle({"autograde/__init__.py": module})
    files = {WHEEL: wheel, "src/autograde/__init__.py": module, "web/package.json": b"{}"}
    manifest = {key: digest(body) for key, body in files.items()}
    pin = digest(json.dumps(manifest, sort_keys=True).encode())
    for key, body in files.items():
        write(root / "source" / key, body)
    write(root / "source/.autograde-source-manifest.json", json.dumps(manifest).encode())
    write(root / SITE / "__init__.py", module)
    write(root / "installation.json", json.dumps(dict(status="installed", source_manifest=manifest,
                                                        release_id="classroom-" + pin[:16])).encode())
    (root / "run").mkdir(mode=0o700)
    write(root / "pilot.csv", PRIVATE.encode())
    write(root / "data/ignored.txt", PRIVATE.encode())
    return dict(manifest_sha256=pin, source_files=len(files), wheel_sha256=digest(wheel), python_files=1)


def keys(home, manifest, *, namespace="autograde-evaluation-v1@simultech-kr"):
    def ssh(*args, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], input=data, cwd=home,
                              env={"HOME": str(home), "LC_ALL": "C"}, capture_output=True, timeout=15,
                              check=True).stdout

    private = home / "synthetic"
    ssh("-q", "-t", "ed25519", "-N", "", "-C", "qa-only", "-f", private)
    public = private.with_suffix(".pub")
    fingerprint = ssh("-l", "-f", public).decode().split()[1]
    proof = ssh("-Y", "sign", "-n", namespace, "-f", private, data=manifest)
    private.unlink()
    return public.read_bytes(), proof, fingerprint


@pytest.fixture
def desk():
    with TemporaryDirectory(prefix="ag-qa-receive-") as temp:
        yield Path(temp).resolve()


def issue(desk, selected, *, defect=None):
    # Only these tiny synthetic assets are ever signed. No publisher media or key is read.
    root = desk / PRIVATE
    installed = install(root)
    rows, profiles, delivery = [], {}, desk / "delivery"
    for choice in CHOICES:
        ed, cpu = choice.split("-")
        files = {
            "START.html": choice.encode(),
            "Autograde-Install.pyz": b"synthetic installer",
            f"Autograde-Portal-{ed}.zip": ed.encode(),
            f"Autograde-Runtime-{cpu}.zip": cpu.encode(),
            f"Autograde-Ubuntu-Operations-{FIRST_CLASS}.zip": b"synthetic operations",
        }
        files["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
        profiles[choice] = dict(members={k: digest(v) for k, v in files.items()}, installed=installed.copy())
        if selected == choice:
            if defect == "member":
                files["START.html"] = b"wrong guide"
            elif defect == "extra_member":
                files["nested/extra"] = b"unexpected member"
            elif defect in ("manifest_sha256", "wheel_sha256"):
                profiles[choice]["installed"][defect] = digest(b"different installation")
            chosen = files
        name = f"Autograde-Classroom-{FIRST_CLASS}-{choice}.zip"
        body = packaging._bundle(files)
        fp = Fingerprint()
        fp.write(body)
        rows.append(dict(fp.item(name), release=FIRST_CLASS))
        if selected == choice:
            archive = delivery / name
            write(archive, body)
    raw = json.dumps(dict(artifacts=rows, schema="autograde.delivery.v1", production_approved=False),
                     sort_keys=True, indent=2).encode() + b"\n"
    namespace = "autograde-practice-v1@simultech-kr" if defect == "practice" else "autograde-evaluation-v1@simultech-kr"
    public, signature, pin = keys(desk, raw + b" " if defect == "other_list" else raw, namespace=namespace)
    write(delivery / "publisher.pub", public)
    write(delivery / "delivery.json.sig", signature)
    app = desk / "Classroom.pyz"
    write(app, intake.app(raw, profiles))
    return SimpleNamespace(app=app, home=desk, choice=selected, delivery=delivery, installed=installed, root=root,
                           archive=archive, members=chosen, pin=pin, manifest=digest(raw), output=desk / "prepared")


def execute(kit, action, *, success=True, duplicate=None, omit=False):
    args = {"--delivery": kit.delivery, "--fingerprint": kit.pin}
    if not omit:
        args["--expect"] = kit.choice
    if action == "prepare":
        args["--output"] = kit.output
    if action == "installed":
        args["--directory"] = kit.root
    cmd = [sys.executable, "-ISB", kit.app, action, "--json", *(part for pair in args.items() for part in pair)]
    if duplicate:
        cmd.extend([duplicate, args[duplicate]])
    result = subprocess.run(cmd, cwd=kit.home, capture_output=True, timeout=20,
                            env={"LC_ALL": "C", "HOME": str(kit.home), "PATH": "/usr/bin:/bin"})
    for hidden in (b"Traceback", str(kit.home).encode(), PRIVATE.encode(), b"BEGIN SSH SIGNATURE"):
        assert hidden not in result.stdout + result.stderr
    assert not list(kit.home.glob(".ag-receive-*"))
    if not success:
        assert result.returncode != 0
        if result.stdout:
            denial = json.loads(result.stdout)
            assert denial["ok"] is False and not denial.get("signature_verified")
        return
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["schema"] == "autograde.guided-receipt.v1"
    assert receipt["action"] == action and receipt["ok"] is True and receipt["signature_verified"] is True
    assert receipt["receipt_signed"] is False and receipt["production_approved"] is False
    assert receipt["release"] == FIRST_CLASS and receipt["manifest_sha256"] == kit.manifest
    assert receipt["publisher_fingerprint"] == kit.pin
    assert receipt["edition"] + "-" + receipt["arch"] == kit.choice
    assert receipt["artifacts"] == {kit.archive.name: digest(kit.archive.read_bytes())}
    assert receipt["installed"] == (kit.installed if action == "installed" else None)


@pytest.mark.parametrize("choice", CHOICES)
def test_signed_single_archive_verifies_and_publishes_exactly_six_members(desk, choice):
    kit = issue(desk, choice)
    original = {p.name: p.read_bytes() for p in kit.delivery.iterdir()}
    execute(kit, "check")
    assert not kit.output.exists()
    execute(kit, "prepare")
    assert {p.name: p.read_bytes() for p in kit.output.iterdir()} == kit.members
    assert {p.name: p.read_bytes() for p in kit.delivery.iterdir()} == original
    write(kit.output / "keep", b"retained")
    execute(kit, "prepare", success=False)
    assert {p.name: p.read_bytes() for p in kit.output.iterdir()} == {**kit.members, "keep": b"retained"}


@pytest.mark.parametrize("defect", ["practice", "other_list", "member", "extra_member", "pin", "zip",
                                    "missing_signature", "extra_zip", "wrong_choice", "link", "omit"])
def test_denial_never_publishes_or_discloses_the_delivery(desk, defect):
    kit = issue(desk, "standard-amd64", defect=defect)
    if defect == "pin":
        kit.pin = "SHA256:" + "A" * 43
    elif defect == "zip":
        buf = bytearray(kit.archive.read_bytes())
        buf[len(buf) // 2] ^= 1
        write(kit.archive, buf)
    elif defect == "missing_signature":
        (kit.delivery / "delivery.json.sig").unlink()
    elif defect == "extra_zip":
        write(kit.delivery / f"Autograde-Tools-{FIRST_CLASS}.zip", b"stale")
    elif defect == "wrong_choice":
        kit.choice = "google-amd64"
    elif defect == "link":
        kit.archive.rename(desk / PRIVATE / "borrowed.zip")
        kit.archive.symlink_to(desk / PRIVATE / "borrowed.zip")
    execute(kit, "prepare", success=False, omit=defect == "omit")
    assert not kit.output.exists()


@pytest.mark.parametrize("arg", ["--delivery", "--fingerprint", "--expect", "--output"])
def test_no_duplicate_options(desk, arg):
    kit = issue(desk, "google-arm64")
    execute(kit, "prepare", success=False, duplicate=arg)
    assert not kit.output.exists()


@pytest.mark.skipif(HOST is None, reason="Unsupported recipient architecture")
@pytest.mark.parametrize("defect", ["other_cpu", "manifest_sha256", "wheel_sha256"])
def test_valid_signature_does_not_authorize_an_unrelated_installation(desk, defect):
    cpu = ("arm64" if HOST == "amd64" else "amd64") if defect == "other_cpu" else HOST
    kit = issue(desk, "google-" + cpu, defect=defect)
    execute(kit, "check")
    execute(kit, "installed", success=False)


@pytest.mark.skipif(HOST is None, reason="Unsupported recipient architecture")
@pytest.mark.parametrize("defect", ["package", "source", "metadata", "signature"])
def test_native_installed_check_revalidates_signatures_and_live_files(desk, defect):
    kit = issue(desk, "standard-" + HOST)
    execute(kit, "installed")
    if defect == "package":
        write(kit.root / SITE / "__init__.py", b"changed")
    elif defect == "source":
        write(kit.root / "source/web/package.json", b"changed")
    elif defect == "metadata":
        write(kit.root / "run/upgrade.json", PRIVATE.encode())
    else:
        (kit.delivery / "delivery.json.sig").unlink()
    execute(kit, "installed", success=False)
