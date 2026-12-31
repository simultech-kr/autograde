"""Rehearse the supplier CLI, one transient test order per profile. Never use a publisher key."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import sign, snapshot
from scripts import build_offline_disclosure as review
from scripts.qa_files import _cli_path

order = review.order


def test_orders(media):
    order.intake.environment()
    files = order.handout(media)
    order.original.compare(media / order.FOLDER, files)
    base = (media / order.original.FOLDER / "delivery.json").read_bytes()
    profiles = {}
    with TemporaryDirectory(prefix="ag-disclosure-trial-") as folder:
        work = Path(folder).resolve(strict=True)
        pin, _ = sign(work, {"server": base, "offline": files["offline.json"]})

        def invoke(script, action, *args, fail=False):
            tested = subprocess.run([sys.executable, "-ISB", ROOT / "scripts" / script,
                                     action, "--media", media, "--fingerprint", pin, *args],
                                    capture_output=True, timeout=240)
            assert tested.returncode == int(fail) and not tested.stderr, (action, tested.returncode)
            assert str(work).encode() not in tested.stdout
            if script == "build_offline_disclosure.py":
                assert pin.encode() not in tested.stdout
            result = json.loads(tested.stdout)
            assert result["ok"] is not fail and not result["production_approved"], action
            return result

        for key, kit in sorted(order.profiles().items()):
            target, edition = kit["target"], kit["edition"]
            with TemporaryDirectory(dir=work) as tmp:
                room = Path(tmp)
                delivery, output = room / "order", room / "components.html"
                common = ("--expect", edition, "--target", target)
                issued = invoke("build_offline_order.py", "issue", "--desk", media / order.FOLDER,
                                "--signature", work / "server.sig", "--offline-signature", work / "offline.sig",
                                "--public-key", work / "trial.pub", "--output", delivery, *common)
                assert issued["orders_created"] == 1 and issued["offline_signature_verified"]
                old = snapshot(delivery)
                args = ("--delivery", delivery, "--output", output)
                app = "build_offline_disclosure.py"
                wrong = "ubuntu-arm64" if target != "ubuntu-arm64" else "ubuntu-amd64"
                invoke(app, "prepare", *args, "--target", wrong, "--expect", edition, fail=True)
                invoke(app, "prepare", *args, "--expect", "google" if edition == "standard" else "standard",
                       "--target", target, fail=True)
                assert not output.exists() and set(room.iterdir()) == {delivery}
                result = invoke(app, "prepare", *args, *common)
                assert result["edition"] == edition and result["target"] == target
                assert result["order_signatures_verified"] and not result["document_signed"]
                assert result["orders_created"] == 0 and not result["license_review_complete"]
                body = output.read_bytes()
                assert result["html_sha256"] == review.digest(body) and result["html_bytes"] == len(body)
                assert output.stat().st_mode & 0o077 == 0
                before = snapshot(room)
                invoke(app, "prepare", *args, *common, fail=True)
                assert invoke(app, "check", *args, *common) == dict(result, action="check")
                assert snapshot(room) == before and snapshot(delivery) == old
                profiles[key] = result
            assert not room.exists()
    assert not work.exists()
    return dict(passed=True, release=review.VERSION, profiles=profiles, rejected=len(profiles)*3,
                synthetic_signer=True, temporary_removed=True, institution_orders=0,
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    print(json.dumps(test_orders(cli.parse_args().media), sort_keys=True, indent=2))
