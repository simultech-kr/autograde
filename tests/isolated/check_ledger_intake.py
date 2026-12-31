"""Run the resumable school kit with a real synthetic supplier, one temporary order at a time."""
from argparse import ArgumentParser
from contextlib import nullcontext
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryFile, TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from ledger_supplier import issue, order, receipt
import ledger_ubuntu
from scripts.school_intake import package
from scripts.qa_files import _cli_path, _read


def transfer(folder, stream, edition, target):
    limits = {"intake.zip": 1 << 20, "trial.py": 64 << 10, "test.json": 4096}
    for name in (order.intake.server(edition), order.intake.ARCHIVE, "delivery.json.sig", "publisher.pub"):
        limits["shipment/order/portal/" + name] = 16 << 20
    for name in (*receipt.offline.names(edition, target), receipt.offline.SIGNATURE):
        limits["shipment/order/offline/" + name] = 128 << 20
    for name in (receipt.NOTE, receipt.SIGNATURE, receipt.COMPONENTS, receipt.NOTICES,
                 receipt.DESK + ".zip", receipt.grader(target)):
        limits["shipment/support/" + name] = 64 << 20
    allowed = {"shipment", "shipment/order", "shipment/order/portal", "shipment/order/offline", "shipment/support"}
    assert all(not p.is_symlink() for p in folder.rglob("*"))
    assert {p.relative_to(folder).as_posix() for p in folder.rglob("*")} == set(limits) | allowed
    sums = []
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        def add(name, source, size):
            member = tarfile.TarInfo(name)
            member.size, member.mode = size, 0o600
            tar.addfile(member, source)
        for name, limit in limits.items():
            with order.trust._regular(folder / name) as (source, length):
                assert 0 < length <= limit
                sums.append(f"{file_digest(source, 'sha256').hexdigest()}  {name}\n")
                source.seek(0)
                add(name, source, length)
        body = "".join(sums).encode()
        add("INPUTS", BytesIO(body), len(body))
    stream.seek(0)


def mac(folder, target, edition, answer):
    assert target == receipt.offline.local_target() == "macos-arm64"
    with subprocess.Popen([sys.executable, "-u", "-ISB", "trial.py", target, edition], cwd=folder,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as child:
        return ledger_ubuntu.talk(child, answer)


def run(media, archive, target, output):
    order.intake.environment()
    assert not os.path.lexists(output) and not output.resolve().is_relative_to(media)
    proof = package.build(media, archive, check=True)
    data = _read(archive, 1 << 20)
    assert proof["zip_sha256"] == package.digest(data)
    trial = _read(HERE / "ledger_intake_guest.py", 64 << 10)
    ubuntu = target.startswith("ubuntu-")
    rows = {}
    host = ledger_ubuntu.prepared(target.split("-")[1]) if ubuntu else nullcontext()
    with host as guest:
        for edition in receipt.offline.LABELS:
            print(target, edition, "preparing disposable ledger", flush=True)
            with TemporaryDirectory(prefix="intake-school-") as temp:
                base = Path(temp).resolve()
                folder = base / "school"
                folder.mkdir(mode=0o700)
                with issue(media, folder, edition, target) as supplier:
                    print(target, edition, "testing school restarts", flush=True)
                    (folder / "trial.py").write_bytes(trial)
                    (folder / "intake.zip").write_bytes(data)
                    (folder / "test.json").write_bytes(receipt.encode(dict(
                        **proof, fingerprint=supplier.fingerprint, digest=supplier.digest,
                        order_id=supplier.order_id, institution=supplier.institution)))
                    names = []

                    def answer(request, state):
                        result = supplier.proof(request, state)
                        names.append(state)
                        return result

                    if ubuntu:
                        with TemporaryFile() as stream:
                            transfer(folder, stream, edition, target)
                            actual = guest(stream, target, edition, answer)
                    else:
                        actual = mac(folder, target, edition, answer)
                    assert names == ["active", "cancelled", "replaced"]
                    assert actual["passed"] and actual["target"] == target and actual["edition"] == edition
                    assert actual["digest_zip"] == proof["zip_sha256"] and actual["digest_tool"] == proof["tool_sha256"]
                    assert actual["digest_guide"] == proof["guide_sha256"]
                    assert all(value.encode() not in receipt.encode(actual) for value in (
                        supplier.fingerprint, supplier.order_id, supplier.institution, supplier.digest, str(base)))
                    rows[edition] = actual
                assert list(base.iterdir()) == [folder]
            assert not base.exists()
            print(target, edition, "passed and removed", flush=True)
    assert _read(archive, 1 << 20) == data and _read(HERE / "ledger_intake_guest.py", 64 << 10) == trial
    summary = dict(profiles=rows, target=target, release=package.RELEASE, archive=proof, temporary_removed=True,
                   offline_ubuntu_container=ubuntu, synthetic_only=True, institution_orders=0,
                   guest_sha256=sha256(trial).hexdigest(), **receipt.FLAGS)
    with output.open("xb") as f:
        f.write(receipt.encode(summary))


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False)
    for key in ("media", "archive", "output"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--target", required=True, choices=receipt.offline.TARGETS)
    run(**vars(cli.parse_args()))
