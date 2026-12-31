"""Ephemeral supplier for the offline school matrix. Never accepts a key or a live order."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_classroom55_receipt_cli import launch
from scripts import build_school_dispatch as kit
from scripts.qa_files import _read
from scripts.school_ledger import main, status

order, receipt = kit.order, kit.receipt
SSH = "/usr/bin/ssh-keygen"


def _denied(action, code, **args):
    try:
        main.operate(action, **args)
    except ValueError as exc:
        assert str(exc) == main.ADVICE[code]
    else:
        raise AssertionError("Inconsistent ledger state accepted")


class _Supplier:
    institution = "ORG-TEST00000001"
    order_id = "ORD-TEST00000001"

    def __init__(self, root, media, edition, target):
        assert order.io.NAMESPACE == "autograde-evaluation-v1@simultech-kr"
        assert receipt.NAMESPACE == "autograde-dispatch-v1@simultech-kr"
        assert status.NAMESPACE == "autograde-dispatch-status-v1@simultech-kr"
        self._root = root
        self._db = {s: root / (s + ".db") for s in ("active", "cancelled", "replaced")}
        launch(root, SSH, "-q", "-t", "ed25519", "-N", "", "-C", "synthetic-only", "-f", "issuer")
        self.fingerprint = launch(root, SSH, "-lf", "issuer.pub", "-E", "sha256").decode().split()[1]
        for name, path, pin in (("server", media / order.original.FOLDER / "delivery.json", order.original.CATALOG),
                                ("offline", media / order.FOLDER / "offline.json", order.CATALOG)):
            raw = _read(path, 1 << 20)
            assert sha256(raw).hexdigest() == pin
            order.io._write(root / name, self._sign(raw, order.io.NAMESPACE))
        shipment = root / "shipment"
        shipment.mkdir(mode=0o700)
        profile = dict(expect=edition, target=target, fingerprint=self.fingerprint)
        result = order.issue(media, media / order.FOLDER, **profile, signature=root / "server",
                             offline_signature=root / "offline", public_key=root / "issuer.pub",
                             output=shipment / "order")
        assert result["signature_verified"] and result["offline_signature_verified"] and result["orders_created"] == 1
        identity = dict(institution=self.institution, order_id=self.order_id, actor="OP-TEST")
        original = dict(media=media, shipment=shipment, **identity)
        main.operate("init", db=self._db["active"])
        self.digest = self._activate(self._db["active"], original, profile)
        release = main.operate("release", db=self._db["active"], **original)
        assert release["release_checked"] and release["dispatch_sha256"] == self.digest

        # Test-only alternate outcomes at the same point in the synthetic history.
        # These private copies must never be used to operate parallel real ledgers.
        copy = root / "snapshot.db"
        saved = main.operate("backup", db=self._db["active"], output=copy)
        for state in ("cancelled", "replaced"):
            restored = main.operate("restore", db=copy, output=self._db[state], sha256=saved["sha256"])
            assert restored["records"] == 1
        cancelled = main.operate("cancel", db=self._db["cancelled"], reason="lost", **identity)
        assert cancelled["state"] == "cancelled" and cancelled["dispatch_sha256"] == self.digest

        # Reuse the original catalog pair without copying any server archive.
        support = shipment / "support"
        support.rename(root / "first")
        successor = dict(original, order_id="ORD-TEST00000002")
        new = self._activate(self._db["replaced"], successor, profile, replaces=self.order_id)
        assert new != self.digest
        support.rename(root / "second")
        (root / "first").rename(support)
        assert sha256(_read(support / receipt.NOTE, 16384)).hexdigest() == self.digest
        for state in ("cancelled", "replaced"):
            _denied("release", "transition", db=self._db[state], **original)
        # Confirm a pre-change answer against both later states before any school handoff.
        self.proof(status.request(self.digest), "active")

    def _sign(self, raw, scope):
        return launch(self._root, SSH, "-Y", "sign", "-n", scope, "-f", "issuer", "-O", "hashalg=sha512", data=raw)

    def _activate(self, db, order_args, profile, **change):
        draft = main.operate("draft", db=db, **order_args, **profile, **change)
        support = order_args["shipment"] / "support"
        raw = _read(support / receipt.NOTE, 16384)
        digest = sha256(raw).hexdigest()
        assert draft["state"] == "draft" and draft["dispatch_sha256"] == digest
        order.io._write(support / receipt.SIGNATURE, self._sign(raw, receipt.NAMESPACE))
        active = main.operate("activate", db=db, **order_args)
        assert active["state"] == "active" and active["dispatch_sha256"] == digest
        return digest

    def proof(self, request: bytes, state: str) -> tuple[bytes, bytes]:
        assert status.read_request(request)["dispatch_sha256"] == self.digest
        db = self._db[state]
        with TemporaryDirectory(dir=self._root) as directory:
            folder = Path(directory)
            query, response, signature = (folder / name for name in ("request.json", "reply.json", "reply.json.sig"))
            order.io._write(query, request)
            result = main.operate("respond", db=db, request=query, output=response)
            raw = _read(response, 1024)
            assert result["signing_required"] and result["state"] == state
            assert result["response_sha256"] == sha256(raw).hexdigest()
            body = json.loads(raw)
            assert body["state"] == state and body["dispatch_sha256"] == self.digest
            assert body["request_sha256"] == sha256(request).hexdigest()
            order.io._write(signature, self._sign(raw, status.NAMESPACE))
            args = dict(request=query, response=response, signature=signature, public_key=self._root / "issuer.pub")
            check = main.operate("confirm", db=db, **args)
            assert check["reconciled"] and check["state"] == state and check["response_sha256"] == result["response_sha256"]
            if state == "active":
                for other in ("cancelled", "replaced"):
                    _denied("confirm", "outdated", db=self._db[other], **args)
            return raw, _read(signature, 4096)


@contextmanager
def issue(media: Path, school: Path, edition: str, target: str):
    """The caller owns the disposable school folder. Publish only its verified shipment."""
    kit.offline.intake.environment()
    assert school.resolve(strict=True) == school and school.is_dir() and not (school / "shipment").exists()
    assert not school.is_relative_to(media) and not media.is_relative_to(school)
    with TemporaryDirectory(dir=school.parent, prefix="ledger-issuer-") as tmp:
        private = Path(tmp)
        assert not private.is_relative_to(school)
        supplier = _Supplier(private, media, edition, target)
        order.io._publish(private / "shipment", school / "shipment")
        yield supplier
    assert not private.exists()
