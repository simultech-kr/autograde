"""Exercise the public supplier CLI on a disposable version-1 SQLite register."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import launch
from scripts.deadlines_school import distribution as school
from scripts.qa_files import _cli_path, _read
from scripts.school_ledger import store as old, status

ORG, ACTOR = "ORG-TEST00000001", "OP-TEST"
PRIOR, SUCCESSOR = "ORD-TEST00000001", "ORD-TEST00000002"
SSH = "/usr/bin/ssh-keygen"
SUPPLIER = ROOT / "scripts/deadlines_ledger.py"


def trial(media, root):
    db, backup, restored = (root / (s + ".sqlite3") for s in ("supplier", "backup", "restored"))
    launch(root, SSH, "-q", "-t", "ed25519", "-N", "", "-C", "test-only", "-f", "sample")
    public = root / "sample.pub"
    fingerprint = launch(root, SSH, "-lf", public, "-E", "sha256").decode().split()[1]
    order = school.order
    calls = []

    def sign(body, namespace):
        return launch(root, SSH, "-Y", "sign", "-n", namespace, "-f", "sample",
                      "-O", "hashalg=sha512", data=body)

    def command(action, *args, database=db, refuse=None):
        proc = subprocess.run([sys.executable, "-ISB", SUPPLIER, action, "--db", database, *args],
                              capture_output=True, timeout=180, cwd=root)
        result = json.loads(proc.stdout)
        assert not proc.stderr and proc.returncode == int(bool(refuse)) and result["ok"] == (not refuse), (
            action, result.get("stage"))
        assert fingerprint.encode() not in proc.stdout and str(root).encode() not in proc.stdout
        if refuse:
            assert result["stage"] == refuse, (action, result["stage"])
        calls.append(action + ("/" + refuse if refuse else ""))
        return result

    def rows(database=db):
        return {r["order_id"]: r for r in command("show", database=database)["rows"]}

    # Model an already-issued old record. No real shipment, key or customer DB is consumed.
    old.init(db)
    prior_digest = sha256(b"previous-synthetic-dispatch").hexdigest()
    identity = dict(actor=ACTOR, institution=ORG, order_id=PRIOR)
    old.register(db, **identity, bind=lambda: prior_digest, edition="standard", target="macos-arm64",
                 fingerprint=fingerprint)
    old.transition(db, event="activate", verify=lambda _: prior_digest, **identity)
    assert rows()[PRIOR]["release"] == school.PREVIOUS
    request = root / "request.json"
    request.write_bytes(status.request(prior_digest))

    def answer(stem, state):
        reply = root / (stem + ".json")
        signature = root / (stem + ".json.sig")
        assert command("respond", "--request", request, "--output", reply)["state"] == state
        signature.write_bytes(sign(reply.read_bytes(), status.NAMESPACE))
        opts = ["--request", request, "--response", reply, "--signature", signature, "--public-key", public]
        assert command("confirm", *opts)["state"] == state
        return opts

    old_proof = answer("before", "active")
    delivery = root / "shipment"
    delivery.mkdir(mode=0o700)
    for folder, file, pin in ((order.original.FOLDER, "delivery.json", order.original.CATALOG),
                              (order.FOLDER, "offline.json", order.CATALOG)):
        data = _read(media / folder / file, 1 << 20)
        assert sha256(data).hexdigest() == pin
        (root / (file + ".sig")).write_bytes(sign(data, order.io.NAMESPACE))
    profile = ["--expect", "standard", "--target", "macos-arm64", "--fingerprint", fingerprint]
    result = subprocess.check_output([
        sys.executable, "-ISB", ROOT / "scripts/build_deadlines_order.py", "issue",
        "--media", media, "--desk", media / order.FOLDER, "--signature", root / "delivery.json.sig",
        "--offline-signature", root / "offline.json.sig", "--public-key", public,
        "--output", delivery / "order", *profile], cwd=root, timeout=180)
    assert json.loads(result)["offline_signature_verified"]
    options = ["--institution", ORG, "--actor", ACTOR, "--shipment", delivery, "--media", media, "--order-id"]
    command("release", *options, PRIOR, refuse="previous")
    args = [*options, SUCCESSOR]
    draft = command("draft", *args, *profile, "--replaces", PRIOR)
    assert draft["state"] == "draft"
    before = rows()
    assert before[PRIOR]["state"] == "active" and before[SUCCESSOR]["release"] == school.VERSION
    command("activate", *args, refuse="support")
    assert before == rows()
    support = delivery / "support"
    note = _read(support / school.receipt.NOTE, 16384)
    assert sha256(note).hexdigest() == draft["dispatch_sha256"]
    assert json.loads(note)["receiver_sha256"] == school.PIN
    (support / school.receipt.SIGNATURE).write_bytes(sign(note, school.receipt.NAMESPACE))
    assert command("activate", *args)["state"] == "active"
    assert command("release", *args)["release_checked"]
    command("confirm", *old_proof, refuse="outdated")
    answer("after", "replaced")
    saved = command("backup", "--output", backup)
    assert saved["records"] == 2
    command("restore", "--sha256", saved["sha256"], "--output", restored, database=backup)
    final = rows(restored)
    assert rows() == final and final[PRIOR]["state"] == "replaced" and final[PRIOR]["replaced_by"] == SUCCESSOR
    assert final[SUCCESSOR]["state"] == "active" and final[SUCCESSOR]["replaces"] == PRIOR
    assert final[PRIOR]["history"][-1]["at"] == final[SUCCESSOR]["history"][1]["at"]
    report = root / "review.html"
    assert command("report", "--output", report, database=restored)["records"] == 2
    assert fingerprint not in report.read_text()
    return dict(actions=calls, active_until_verified=True, linked_in_transaction=True, stale_answer_refused=True,
                restore_matches=True, temporary_keys=True, original_release=school.PREVIOUS, release=school.VERSION,
                records=2, institutional_orders=0, synthetic=True, installed=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    school.order.intake.environment()
    assert not os.path.lexists(args.output) and not args.output.resolve().is_relative_to(args.media)
    with TemporaryDirectory(prefix="ag-evaluation-registry-") as tmp:
        result = trial(args.media, Path(tmp).resolve())
    assert not os.path.lexists(tmp)
    with args.output.open("xb") as output:
        output.write(school.receipt.encode(dict(result, temporary_removed=True, passed=True)))
