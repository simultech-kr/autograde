"""Verify signed evaluation intake with ephemeral signers or compare retained evidence read-only."""
from argparse import ArgumentParser
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import sign
from scripts import build_offline_order as supplier
from scripts.qa_files import _cli_path

PYTHON = [sys.executable, "-ISB"]
OFFLINE = supplier.offline
LABELS = OFFLINE.LABELS
REFUSED = ["target", "delivery", "publisher", "offline_signature", "kit", "guide", "location"]
PROOF = ROOT / "docs/testing/assets/grade198"


def mac(folder, edition):
    data = subprocess.check_output([*PYTHON, "trial.py", "macos-arm64", edition], cwd=folder, timeout=300)
    return json.loads(data)


def compare(result, edition, target, handout, base):
    assert result["edition"] == edition and result["target"] == target and result["ok"] is True
    assert result["prepared_files"] == supplier.intake.COUNTS[edition] + 2
    assert result["refused"] == REFUSED and result["verified_signatures"] == 2
    assert result["tool_sha256"] == supplier.digest(handout[supplier.TOOL])
    assert result["manifest_sha256"] == supplier.original.CATALOG
    assert result["offline_manifest_sha256"] == supplier.CATALOG
    assert result["sums_sha256"] == supplier.profiles()[edition + "-" + target]["sums_sha256"]
    expected = {row["name"]: row["sha256"] for row in supplier.intake.rows(base, edition)}
    for name in OFFLINE.names(edition, target):
        expected[name] = supplier.trust._select(handout["offline.json"], name, "institution")["sha256"]
    assert result["artifacts"] == expected
    assert result["cpu"] == {"macos-arm64": "arm64", "ubuntu-arm64": "aarch64", "ubuntu-amd64": "x86_64"}[target]
    assert result["python"].startswith("3.12.")
    for key in ("kit_verified", "order_unchanged", "private_permissions", "existing_result_preserved"):
        assert result[key] is True
    for key in ("installed", "service_started", "production_approved", "redistribution_approved"):
        assert result[key] is False


def trial(media, target, handout, base):
    ubuntu = target.startswith("ubuntu-")
    if ubuntu:
        from check_offline_order_ubuntu import prepared
        host = prepared(target.split("-")[1])
    else:
        assert OFFLINE.local_target() == target
        host = nullcontext(mac)
    results = {}
    with TemporaryDirectory(prefix="ag-intake-test-") as tmp:
        work = Path(tmp).resolve()
        desk = work / supplier.FOLDER
        def cli(action, *args):
            data = subprocess.check_output([*PYTHON, ROOT / "scripts/build_offline_order.py",
                                            action, "--media", media, "--desk", desk, *args], timeout=180)
            info = json.loads(data)
            assert info["ok"] and info["action"] == action and not info["production_approved"]
            return info
        assert cli("catalog")["tool_sha256"] == cli("verify")["tool_sha256"] == supplier.digest(handout[supplier.TOOL])
        supplier.original.compare(desk, handout)
        pin, _ = sign(work, {"server": base, "offline": handout["offline.json"]})
        with host as run:
            for edition in LABELS:
                with TemporaryDirectory(dir=work) as session:
                    folder = Path(session)
                    (folder / "tool").mkdir(mode=0o700)
                    (folder / "tool" / supplier.TOOL).write_bytes((desk / supplier.TOOL).read_bytes())
                    (folder / "trial.py").write_bytes((HERE / "offline_order_guest.py").read_bytes())
                    (folder / "test.pin").write_text(pin)
                    issued = cli("issue", "--signature", work / "server.sig", "--offline-signature", work / "offline.sig",
                                 "--public-key", work / "trial.pub", "--fingerprint", pin, "--target", target,
                                 "--expect", edition, "--output", folder / "order")
                    assert issued["orders_created"] == 1 and issued["offline_signature_verified"]
                    result = run(folder, edition)
                    compare(result, edition, target, handout, base)
                    assert issued["artifacts"] == result["artifacts"]
                    results[edition] = result
                assert not folder.exists()
    assert not work.exists()
    return dict(release=supplier.intake.RELEASE, target=target, profiles=results, temporary_removed=True,
                synthetic_signer=True, production_approved=False, container_trial=ubuntu,
                isolated_guest=ubuntu, temporary_image_removed=True if ubuntu else None)


def verify(media, handout, base):
    desk = media / supplier.FOLDER
    supplier.original.compare(desk, handout)
    catalog = json.loads((PROOF / "catalog.json").read_bytes())
    assert supplier.publish(media, desk, verify=True) == dict(catalog, action="verify")
    commands = json.loads((PROOF / "instructions.json").read_bytes())
    assert commands["passed"] and commands["temporary_removed"] and not commands["production_approved"]
    assert commands["doc_sha256"] == supplier.digest((ROOT / "docs/operations/offline-order.md").read_bytes())
    tests = json.loads((PROOF / "tests.json").read_bytes())
    assert tests["passed"] == 233 and not tests["skipped"] and tests["temporary_removed"] and not tests["production_approved"]
    assert all(supplier.digest((ROOT / path).read_bytes()) == pin for path, pin in tests["tests"].items())
    browser = json.loads((PROOF / "browser.json").read_bytes())
    assert browser["screenshot_sha256"] == supplier.digest((PROOF / "guide.png").read_bytes())
    assert browser["passed"] and browser["layouts"] == 240 and browser["controls_locked"] and not browser["external_requests"]
    assert browser["profiles"] == 6 and browser["temporary_removed"] and browser["installer_invocations"] == 0
    for target in OFFLINE.TARGETS:
        data = json.loads((PROOF / (target + ".json")).read_bytes())
        ubuntu = target.startswith("ubuntu-")
        assert data["target"] == target and data["release"] == supplier.intake.RELEASE
        assert data["synthetic_signer"] and data["temporary_removed"] and not data["production_approved"]
        assert data["container_trial"] == data["isolated_guest"] == ubuntu
        assert data["temporary_image_removed"] is (True if ubuntu else None)
        assert data["profiles"].keys() == LABELS.keys()
        for edition in LABELS:
            compare(data["profiles"][edition], edition, target, handout, base)
            assert browser["guide_sha256"][edition + "-" + target] == supplier.digest(supplier.guide(edition, target))
    return dict(ok=True, profiles=6, refusals=6 * len(REFUSED), release=supplier.intake.RELEASE,
                orders_created=0, installed=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    supplier.intake.environment()
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--target", choices=OFFLINE.TARGETS)
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    handout = supplier.handout(args.media)
    base = (args.media / supplier.original.FOLDER / "delivery.json").read_bytes()
    report = verify(args.media, handout, base) if args.verify else trial(args.media, args.target, handout, base)
    print(json.dumps(report, sort_keys=True, indent=2))
