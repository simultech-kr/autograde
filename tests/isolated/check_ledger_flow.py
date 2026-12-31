"""Exercise the actual supplier CLI, school ZIP and Chrome with one temporary Mac delivery."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import launch
from scripts.qa_files import _read, _cli_path
from scripts.school_ledger import bundle, status
from scripts import build_school_dispatch as kit

order, receipt = kit.order, kit.receipt
ORG, ACTOR = "ORG-TEST00000001", "OP-TEST"
EDITION, TARGET = "standard", "macos-arm64"
RUN = [sys.executable, "-ISB"]
SUPPLIER = ROOT / "scripts/school_ledger/main.py"


def number(n):
    return f"ORD-TEST{n:08d}"


def browser(page, image):
    script = """import sys,json
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from check_ledger_report import check
print(json.dumps(check(Path(sys.argv[2]),Path(sys.argv[3]))))
"""
    return json.loads(subprocess.check_output([ROOT / ".cache/asgi-acceptance/bin/python", "-IB", "-c",
                                               script, HERE, page, image], timeout=90))


def flow(media, root, secret, tool, image):
    ssh = "/usr/bin/ssh-keygen"
    launch(secret, ssh, "-q", "-t", "ed25519", "-N", "", "-C", "isolated-test", "-f", "issuer")
    key = secret / "issuer.pub"
    pin = launch(secret, ssh, "-lf", "issuer.pub", "-E", "sha256").decode().split()[1]

    def sign(data, namespace):
        return launch(secret, ssh, "-Y", "sign", "-n", namespace, "-f", "issuer", "-O", "hashalg=sha512", data=data)

    for name, path in (("server", media / order.original.FOLDER / "delivery.json"),
                       ("offline", media / order.FOLDER / "offline.json")):
        (secret / name).write_bytes(sign(_read(path, 1 << 20), order.io.NAMESPACE))
    shipment = root / "shipment"
    shipment.mkdir(mode=0o700)
    signed = order.issue(media, media / order.FOLDER, expect=EDITION, target=TARGET, signature=secret / "server",
                         offline_signature=secret / "offline", public_key=key, fingerprint=pin, output=shipment / "order")
    assert signed["offline_signature_verified"] and signed["signature_verified"]
    db = root / "orders.sqlite3"
    support = shipment / "support"
    shared = ["--shipment", shipment, "--expect", EDITION, "--target", TARGET, "--fingerprint", pin]
    checks = []

    def call(program, action, *args, fail=None):
        proc = subprocess.run([*RUN, program, action, *args], cwd=root, capture_output=True, timeout=240)
        assert proc.returncode in (0, 1) and not proc.stderr, (action, proc.returncode, proc.stderr[:500])
        result = json.loads(proc.stdout)
        assert not result["production_approved"] and not result["installed"] and not result["service_started"]
        if action != "show":
            assert all(x not in proc.stdout for x in (pin.encode(), b"ORD-TEST", ORG.encode(), str(root).encode()))
        assert proc.returncode == int(bool(fail)) and result["ok"] == (not fail), (action, fail, result.get("stage"))
        if fail:
            assert result["stage"] == fail, (action, fail, result["stage"])
        checks.append(action + ("/" + fail if fail else ""))
        return result

    def supplier(action, *args, database=db, **kw):
        return call(SUPPLIER, action, "--db", database, *args, **kw)

    def identity(n):
        return ["--institution", ORG, "--order-id", number(n)]

    def draft(n, *args, action="draft", **kw):
        return supplier(action, "--media", media, *shared, *identity(n), "--actor", ACTOR, *args, **kw)

    def change(action, n, **kw):
        return supplier(action, "--media", media, "--shipment", shipment, *identity(n), "--actor", ACTOR, **kw)

    def sign_note():
        raw = _read(support / receipt.NOTE, 16384)
        (support / receipt.SIGNATURE).write_bytes(sign(raw, receipt.NAMESPACE))

    def school(action, n, q, *args, **kw):
        return call(tool, action, "--json", *shared, *identity(n), "--request", q, *args, **kw)

    def response(q, filename, state):
        answer = root / (filename + ".json")
        sig = root / (filename + ".json.sig")
        data = supplier("respond", "--request", q, "--output", answer)
        assert data["signing_required"] and data["state"] == state
        assert data["response_sha256"] == sha256(answer.read_bytes()).hexdigest()
        sig.write_bytes(sign(answer.read_bytes(), status.NAMESPACE))
        proof = ["--response", answer, "--signature", sig]
        assert confirm(q, proof)["state"] == state
        return proof

    def confirm(q, proof, **kw):
        return supplier("confirm", "--request", q, *proof, "--public-key", key, **kw)

    assert supplier("init")["records"] == 0
    original = draft(1)
    assert original["state"] == "draft"
    draft(1, fail="duplicate")
    change("activate", 1, fail="support")
    sign_note()
    assert change("activate", 1)["state"] == "active"
    assert change("release", 1)["release_checked"]
    q, q2 = root / "first.json", root / "second.json"
    assert school("request", 1, q)["dispatch_sha256"] == original["dispatch_sha256"]
    school("request", 1, q, fail="path")
    school("request", 1, q2)
    assert status.read_request(q.read_bytes())["nonce"] != status.read_request(q2.read_bytes())["nonce"]
    proof = response(q, "reply1", "active")
    assert school("check", 1, q, *proof)["verified_signatures"] == 4
    denied = root / "denied"
    school("prepare", 1, q2, *proof, "--output", denied, fail="status_mismatch")
    school("prepare", 1, q, *proof[:2], "--signature", support / receipt.SIGNATURE,
           "--output", denied, fail="path")
    unrelated = root / "different-signature.sig"
    unrelated.write_bytes((support / receipt.SIGNATURE).read_bytes())
    school("prepare", 1, q, *proof[:2], "--signature", unrelated,
           "--output", denied, fail="status_signature")
    assert not denied.exists()
    with TemporaryDirectory(dir=root, prefix="prepared-") as tmp:
        prepared = Path(tmp) / "verified"
        result = school("prepare", 1, q, *proof, "--output", prepared)
        assert result["prepared_server_files"] == 503 and result["verified_signatures"] == 4
        assert json.loads((prepared / "status.json").read_bytes()) == json.loads(proof[1].read_bytes())
        folder = prepared / "classroom"
        assert result["dispatch_sha256"] in (folder / "START.html").read_text()
        assert result["dispatch_sha256"] == json.loads((folder / "receipt.json").read_bytes())["dispatch_sha256"]
        assert len([p for p in folder.rglob("*") if p.is_file()]) == 520
        assert all(not p.is_symlink() and p.stat().st_mode & 0o077 == 0 for p in prepared.rglob("*"))
        print("Verified active receipt and 520 files", file=sys.stderr, flush=True)
    assert not prepared.exists()

    # Reuse one signed pair of catalogs. Never duplicate the server archives.
    support.rename(root / "first")
    draft(2, "--replaces", number(1))
    change("activate", 2, fail="support")
    assert confirm(q, proof)["state"] == "active"
    sign_note()
    assert change("activate", 2)["state"] == "active"
    confirm(q, proof, fail="outdated")
    support.rename(root / "second")
    (root / "first").rename(support)
    change("release", 1, fail="transition")
    replaced = response(q2, "reply2", "replaced")
    school("prepare", 1, q2, *replaced, "--output", denied, fail="replaced")
    assert not denied.exists()
    support.rename(root / "first")
    (root / "second").rename(support)
    q3 = root / "third.json"
    school("request", 2, q3)
    assert supplier("cancel", *identity(2), "--actor", ACTOR, "--reason", "lost")["state"] == "cancelled"
    cancelled = response(q3, "reply3", "cancelled")
    school("prepare", 2, q3, *cancelled, "--output", denied, fail="cancelled")
    change("release", 2, fail="transition")
    assert not denied.exists()
    print("Verified replacement, stale response and cancellation", file=sys.stderr, flush=True)

    support.rename(root / "second")
    draft(3)
    support.rename(root / "third")
    # Recover an already signed legacy shipment, still requiring explicit activation.
    legacy = kit.draft(media, shipment=shipment, expect=EDITION, target=TARGET, fingerprint=pin,
                       institution=ORG, order_id=number(4))
    sign_note()
    adopted = draft(4, action="adopt")
    assert adopted["dispatch_sha256"] == legacy["dispatch_sha256"] and adopted["state"] == "draft"
    assert change("activate", 4)["state"] == "active"
    assert change("release", 4)["release_checked"]
    backup, restored = root / "copy.db", root / "restored.db"
    summary = supplier("backup", "--output", backup)
    supplier("restore", "--output", restored, "--sha256", "0"*64, database=backup, fail="backup")
    assert not restored.exists()
    supplier("restore", "--output", restored, "--sha256", summary["sha256"], database=backup)
    rows = supplier("show")["rows"]
    assert supplier("show", database=restored)["rows"] == rows
    assert sorted(r["state"] for r in rows) == ["active", "cancelled", "draft", "replaced"]
    page = root / "report.html"
    assert supplier("report", "--output", page)["records"] == 4
    assert pin.encode() not in page.read_bytes()
    ui = browser(page, image)
    return dict(ok=True, steps=checks, target=TARGET, edition=EDITION, verified_signatures=4,
                classroom_files=520, prepared_server_files=503, negative_no_output=True, synthetic_orders=4,
                audit_events=sum(len(r["history"]) for r in rows), restoration_matched=True, browser=ui,
                institution_orders=0, **receipt.FLAGS)


def run(media, archive, screenshot):
    kit.offline.intake.environment()
    assert kit.offline.local_target() == TARGET and not screenshot.exists()
    verified = bundle.build(media, archive, check=True)
    with TemporaryDirectory(prefix="status-flow-") as folder, TemporaryDirectory(prefix="status-synthetic-") as keys:
        root, secret = Path(folder).resolve(), Path(keys).resolve()
        with ZipFile(BytesIO(_read(archive, 1 << 20))) as z:
            tool = root / bundle.NAME
            tool.write_bytes(z.read("tool/" + bundle.NAME))
        assert sha256(tool.read_bytes()).hexdigest() == verified["tool_sha256"]
        result = flow(media, root, secret, tool, screenshot)
        temporary_bytes = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    assert not root.exists() and not secret.exists()
    return dict(result, temporary_removed=True, temporary_file_bytes_before_cleanup=temporary_bytes,
                test_key_removed=True, archive=verified)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(allow_abbrev=False)
    for arg in ("media", "archive", "screenshot"):
        parser.add_argument("--" + arg, type=_cli_path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, sort_keys=True))
