"""Build one disposable signed order at a time. No input path for a publisher key or real recipient."""
from argparse import ArgumentParser
from contextlib import nullcontext
from hashlib import file_digest
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import launch
from scripts import build_school_dispatch as kit
from scripts.qa_files import _read, _cli_path

order, receipt = kit.order, kit.receipt
RUN = [sys.executable, "-ISB"]
ORG, NUMBER = "ORG-TEST00000001", "ORD-TEST00000001"


def issue(media, receiver, folder, edition, target):
    shipment = folder / "shipment"
    shipment.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="dispatch-synthetic-") as tmp:
        secret = Path(tmp).resolve()
        ssh = "/usr/bin/ssh-keygen"
        launch(secret, ssh, "-q", "-t", "ed25519", "-N", "", "-C", "isolated-test", "-f", "issuer")
        pin = launch(secret, ssh, "-lf", "issuer.pub", "-E", "sha256").decode().split()[1]

        def sign(raw, scope):
            return launch(secret, ssh, "-Y", "sign", "-n", scope, "-f", "issuer", "-O", "hashalg=sha512", data=raw)
        for key, path in (("server", media / order.original.FOLDER / "delivery.json"),
                          ("offline", media / order.FOLDER / "offline.json")):
            (secret / key).write_bytes(sign(_read(path, 1 << 20), order.io.NAMESPACE))
        delivery = shipment / "order"
        signed = order.issue(media, media / order.FOLDER, expect=edition, target=target, signature=secret / "server",
                             offline_signature=secret / "offline", public_key=secret / "issuer.pub", fingerprint=pin,
                             output=delivery)
        assert signed["offline_signature_verified"] and signed["signature_verified"]
        args = ["--shipment", shipment, "--expect", edition, "--target", target, "--institution", ORG,
                "--order-id", NUMBER, "--fingerprint", pin]
        proc = subprocess.run([*RUN, ROOT / "scripts/build_school_dispatch.py", "draft", "--media", media,
                               "--receiver-path", receiver / kit.TOOL, *args], capture_output=True, timeout=240)
        report = json.loads(proc.stdout)
        assert proc.returncode == 0 and report["ok"] and not proc.stderr, report.get("stage")
        assert report["signing_required"] and report["verified_signatures"] == 2
        assert pin.encode() not in proc.stdout and NUMBER.encode() not in proc.stdout
        manifest = _read(shipment / "support/dispatch.json", 16384)
        assert report["dispatch_sha256"] == order.digest(manifest)
        contents = json.loads(manifest)
        assert contents["institution"] == ORG and contents["order_id"] == NUMBER
        assert contents["target"] == target and contents["edition"] == edition
        assert contents["receiver_sha256"] == report["receiver_sha256"]
        assert len(contents["files"]) == 11
        for name, expected in contents["files"].items():
            with order.trust._regular(shipment / name) as (f, size):
                assert expected == dict(size=size, sha256=file_digest(f, "sha256").hexdigest())
        tool = folder / "tool"
        tool.mkdir(mode=0o700)
        for name in (kit.TOOL, "README.md"):
            (tool / name).write_bytes(_read(receiver / name, 512 << 10))
        call = [*RUN, tool / kit.TOOL, "check", "--json", *args]
        missing = subprocess.run(call, capture_output=True, timeout=120)
        assert missing.returncode == 1 and json.loads(missing.stdout)["stage"] == "support"
        (shipment / "support/dispatch.json.sig").write_bytes(sign(manifest, receipt.NAMESPACE))
    assert not secret.exists()
    checked = json.loads(subprocess.check_output(call, timeout=120))
    assert checked["ok"] and checked["verified_signatures"] == 3
    (folder / "test.pin").write_text(pin)
    (folder / "trial.py").write_bytes(_read(HERE / "school_dispatch_guest.py", 64 << 10))


def stream_shipment(folder, target, edition, stream):
    # Reuse the isolated Ubuntu user space, replacing only the original seven-file input list.
    files = {"test.pin": 1024, "trial.py": 64 << 10, "tool/" + kit.TOOL: 512 << 10, "tool/README.md": 32 << 10}
    for name in (order.intake.server(edition), order.intake.ARCHIVE, "delivery.json.sig", "publisher.pub"):
        files["shipment/order/portal/" + name] = 16 << 20
    for name in (*kit.offline.names(edition, target), kit.offline.SIGNATURE):
        files["shipment/order/offline/" + name] = 128 << 20
    for name in (receipt.NOTE, receipt.SIGNATURE, receipt.COMPONENTS, receipt.NOTICES,
                 receipt.DESK + ".zip", receipt.grader(target)):
        files["shipment/support/" + name] = 64 << 20
    assert {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()} == files.keys()
    sums = []
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        def add(path, source, size):
            member = tarfile.TarInfo(path)
            member.mode, member.size = 0o600, size
            archive.addfile(member, source)
        for name, limit in files.items():
            with order.trust._regular(folder / name) as (src, size):
                assert 0 < size <= limit
                sums.append(f"{file_digest(src, 'sha256').hexdigest()}  {name}\n")
                src.seek(0)
                add(name, src, size)
        raw = "".join(sums).encode("ascii")
        add("INPUTS", BytesIO(raw), len(raw))
    stream.seek(0)


def mac(folder, edition):
    res = subprocess.check_output([*RUN, "trial.py", "macos-arm64", edition], cwd=folder, timeout=300)
    return json.loads(res)


def trial(media, tool, target, result, browser):
    order.intake.environment()
    assert not os.path.lexists(result) and result.parent.is_dir() and not result.resolve().is_relative_to(media)
    assert not result.resolve().is_relative_to(tool)
    original = kit.tool(media, tool, check=True)
    assert target in kit.offline.TARGETS
    rows = {}
    ubuntu = target.startswith("ubuntu-")
    if ubuntu:
        import check_offline_order_ubuntu as fixture
        host = fixture.prepared(target.split("-")[1])
        adapter = patch.object(fixture, "_stream", stream_shipment)
    else:
        assert kit.offline.local_target() == target
        host, adapter = nullcontext(mac), nullcontext()
    with adapter, host as run:
        for edition in kit.offline.LABELS:
            with TemporaryDirectory(prefix="school-intake-") as tmp:
                folder = Path(tmp).resolve()
                issue(media, tool, folder, edition, target)
                print(edition, "external signatures verified", flush=True)
                row = run(folder, edition)
                assert row["passed"] and row["target"] == target and row["edition"] == edition
                assert row["tool_sha256"] == original["tool_sha256"] and row["desk_hash"] == original["desk_sha256"]
                assert not row["installed"] and not row["production_approved"]
                if browser and not ubuntu:
                    screen = result.with_name("start-" + edition + ".png")
                    command = ("import sys;sys.path[:0]=[sys.argv[1]];from check_dispatch_start import check;"
                               "from pathlib import Path;import json;print(json.dumps(check(Path(sys.argv[2]),Path(sys.argv[3]))))")
                    row["browser"] = json.loads(subprocess.check_output(
                        [browser, "-IB", "-c", command, HERE, folder / "classroom", screen], timeout=90))
                rows[edition] = row
            assert not folder.exists()
            print(edition, "temporary files removed", flush=True)
    assert original == kit.tool(media, tool, check=True)
    with result.open("x") as f:
        f.write(json.dumps(dict(profiles=rows, temporary_removed=True, synthetic_signatures=True, institution_orders=0,
                                ubuntu_container=ubuntu, production_approved=False, target=target,
                                release=receipt.VERSION), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    cmd = ArgumentParser(allow_abbrev=False)
    for name in ("media", "tool", "result"):
        cmd.add_argument("--" + name, type=_cli_path, required=True)
    cmd.add_argument("--target", choices=kit.offline.TARGETS, required=True)
    cmd.add_argument("--browser", type=_cli_path)
    os.umask(0o077)
    trial(**vars(cmd.parse_args()))
