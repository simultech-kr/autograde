"""Check four signed Ubuntu orders from a Mac. Never run the Ubuntu kit or prepare an install."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_classroom55_receipt_cli import private, sign, snapshot
from scripts import build_service_order as order
from scripts.delivery_signature.verify import _regular, _unique
from scripts.qa_files import _cli_path, _read

PROOF = order.ROOT / "docs/testing/assets/grade228/receiving.json"
TARGETS = ("ubuntu-arm64", "ubuntu-amd64")
EDITIONS = ("standard", "google")


def retained(media):
    """Include both versions' supplier desks. Do not open a live installation or a student record."""
    return {path.name: snapshot(path) for path in
            (media / ("Autograde-" + kind + "-Intake-" + release)
             for release in (order.intake.RELEASE, order.cache.release.COMMITS[1][:12])
             for kind in ("Portal", "Offline")) if path.is_dir()}


def selected(catalogs, edition, target):
    filenames = (f"Autograde-Portal-{edition}.zip", f"Autograde-Portal-Maintenance-{order.intake.RELEASE}.zip",
                 f"Portal-Offline-{edition}-{target}.pyz", f"Guide-{edition}-{target}.html")
    rows = {}
    for kind, names in (("server", filenames[:2]), ("offline", filenames[2:])):
        catalog = json.loads(catalogs[kind], object_pairs_hook=_unique)
        assert catalog["production_approved"] is False
        for name in names:
            item, = [r for r in catalog["artifacts"] if r["name"] == name]
            assert item["release"] == order.intake.RELEASE and item["audience"] == "institution"
            rows[("portal" if kind == "server" else "offline") + "/" + name] = item
    expected = order.profiles()[edition + "-" + target]
    assert rows["portal/" + filenames[0]]["sha256"] == expected["installer_sha256"]
    assert rows["offline/" + filenames[2]]["sha256"] == expected["sha256"]
    assert rows["offline/" + filenames[2]]["size"] == expected["bytes"]
    assert rows["offline/" + filenames[3]]["sha256"] == order.digest(order.guide(edition, target))
    return rows


def invoke(work, tool, *args, refusal=None):
    child = subprocess.run([sys.executable, "-ISB", tool, *args], cwd=work, capture_output=True,
                           timeout=180, stdin=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin",
                           "HOME": str(work), "TMPDIR": str(work), "SSH_ASKPASS_REQUIRE": "never"})
    assert not child.stderr and str(work).encode() not in child.stdout
    result = json.loads(child.stdout, object_pairs_hook=_unique)
    assert result["action"] == args[0] and result["production_approved"] is False
    assert child.returncode == int(bool(refusal)) and result["ok"] is (not refusal), (args[0], result.get("stage"))
    if refusal:
        assert b"SHA256:" not in child.stdout
        if args[0] != "issue":
            assert result["stage"] == refusal, (refusal, result["stage"])
    return result


def exercise(media, work, catalogs, pin, header, edition, target):
    receiver = media / order.FOLDER / order.TOOL
    rows = selected(catalogs, edition, target)
    delivery, ready = work / "order", work / "prepared"
    options = ["--expect", edition, "--target", target, "--fingerprint", pin]
    supplier = ["issue", "--media", media, "--desk", receiver.parent, "--public-key", work.parent / "trial.pub",
                "--output", delivery, *options]
    signatures = ["--signature", work.parent / "server.sig", "--offline-signature", work.parent / "offline.sig"]
    issued = invoke(work, order.__file__, *supplier, *signatures)
    assert issued["orders_created"] == 1 and set(work.iterdir()) == {delivery}
    private(delivery)
    before = snapshot(delivery)
    expected = {"portal/publisher.pub": header["server"]["publisher.pub"],
                "portal/delivery.json.sig": header["server"]["delivery.json.sig"],
                "offline/offline.json.sig": header["offline"]["delivery.json.sig"]}
    assert {p.as_posix() for p in before} == {*rows, *expected, "portal", "offline"}
    for path, data in expected.items():
        assert _read(delivery / path, 4096) == data
    for path, row in rows.items():
        with _regular(delivery / path) as (stream, size):
            assert row["size"] == size and row["sha256"] == file_digest(stream, "sha256").hexdigest()
    args = ["--delivery", delivery, "--json", *options]
    checked = invoke(work, receiver, "check", *args)
    assert issued == dict(checked, action="issue", orders_created=1)
    assert checked["signature_verified"] and checked["offline_signature_verified"]
    assert checked["edition"] == edition and checked["target"] == target and checked["publisher_fingerprint"] == pin
    assert checked["manifest_sha256"] == order.original.CATALOG and checked["offline_manifest_sha256"] == order.CATALOG
    assert checked["server_files"] == checked["prepared_files"] == 0
    assert checked["installed"] is checked["service_started"] is checked["redistribution_approved"] is False
    assert checked["artifacts"] == {row["name"]: row["sha256"] for row in rows.values()}
    invoke(work, receiver, "prepare", *args, "--output", ready, refusal="target")
    assert not os.path.lexists(ready)
    invoke(work, order.__file__, *supplier, *signatures, refusal="existing")
    assert before == snapshot(delivery) and set(work.iterdir()) == {delivery}
    return dict(edition=edition, target=target, artifacts=checked["artifacts"], signatures=2,
                artifact_bytes=sum(r["size"] for r in rows.values()), header_bytes=sum(map(len, expected.values())),
                files=7, order_unchanged=True, duplicate_refused=True, prepare_refused="target", prepared_files=0)


def report(tool, profiles):
    assert profiles.keys() == {f"{e}-{t}" for e in EDITIONS for t in TARGETS}
    sizes = [p["artifact_bytes"] + p["header_bytes"] for p in profiles.values()]
    return dict(release=order.intake.RELEASE, checked_on="macos-arm64", manifest_sha256=order.original.CATALOG,
                offline_manifest_sha256=order.CATALOG, tool_sha256=tool, profiles=profiles, passed=True,
                signed_test_orders=4, total_order_bytes=sum(sizes), largest_order_bytes=max(sizes),
                synthetic_signer=True, temporary_removed=True, retained_media_unchanged=True,
                installed=False, ubuntu_execution=False, service_started=False, production_approved=False,
                redistribution_approved=False)


def run(media, verify):
    before = retained(media)
    desk = media / order.FOLDER
    tool = order.publish(media, desk, verify=True)["tool_sha256"]
    catalogs = {"server": _read(media / order.original.FOLDER / "delivery.json", 32 << 10),
                "offline": _read(desk / "offline.json", 32 << 10)}
    assert order.digest(catalogs["server"]) == order.original.CATALOG
    assert order.digest(catalogs["offline"]) == order.CATALOG
    profiles = {}
    if verify:
        saved = json.loads(_read(PROOF, 32 << 10), object_pairs_hook=_unique)
        for key, row in saved["profiles"].items():
            assert key == row["edition"] + "-" + row["target"]
            rows = selected(catalogs, row["edition"], row["target"])
            assert row["artifacts"] == {r["name"]: r["sha256"] for r in rows.values()}
            assert row["artifact_bytes"] == sum(r["size"] for r in rows.values()) and 0 < row["header_bytes"] < 4096
            assert row["files"] == 7 and row["signatures"] == 2 and row["prepared_files"] == 0
            assert row["order_unchanged"] and row["duplicate_refused"] and row["prepare_refused"] == "target"
            profiles[key] = row
        assert saved == report(tool, profiles)
    else:
        assert order.offline.local_target() == "macos-arm64"
        with TemporaryDirectory(prefix="ag-receiving-") as temp:
            work = Path(temp).resolve(strict=True)
            pin, headers = sign(work, catalogs)
            assert {p.name for p in work.iterdir()} == {"trial.pub", "server.sig", "offline.sig"}
            for edition in EDITIONS:
                for target in TARGETS:
                    with TemporaryDirectory(dir=work) as temp_order:
                        key = edition + "-" + target
                        profiles[key] = exercise(media, Path(temp_order), catalogs, pin, headers, edition, target)
                    assert not os.path.lexists(temp_order)
        assert not os.path.lexists(work)
    assert before == retained(media)
    return report(tool, profiles)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true", help="Read saved evidence without issuing any orders")
    mode.add_argument("--test", action="store_true", help="Create only synthetic temporary orders on Apple Silicon")
    args = cli.parse_args()
    os.umask(0o077)
    order.intake.environment()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(run(args.media, args.verify), sort_keys=True, indent=2))
