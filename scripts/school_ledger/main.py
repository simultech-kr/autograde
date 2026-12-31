"""Supplier-side ledger commands. No production key, network or dispatch transport."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_school_dispatch as kit
from scripts.school_dispatch import receipt
from scripts.school_ledger import bundle, gate, report, status, store

ADVICE = {**gate.ADVICE, **store.ADVICE, "source": kit.ERROR,
          "outdated": "응답 작성 후 발급 상태가 바뀌었습니다. 이전 응답은 전달하지 말고 새로 작성하고 서명하세요.",
          "file": "파일과 폴더의 위치·권한을 확인하세요. 대장과 출력은 전용 비공개 폴더에 두세요.",
          "arguments": "명령과 필수 항목을 확인하고 각각 한 번씩 지정하세요."}


class Parser(receipt.trust._Parser):
    def error(self, message):
        print(json.dumps(dict(ok=False, stage="arguments", message=ADVICE["arguments"]), ensure_ascii=False))
        self.exit(2)


def options():
    parser = Parser(allow_abbrev=False, description="공급사 발급 대장 및 학교의 확인 요청 처리")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "show", "report", "draft", "adopt", "activate", "release", "cancel",
                   "respond", "confirm", "backup", "restore"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        paths, texts = ["db"], []
        if action in ("report", "backup", "restore", "respond"):
            paths.append("output")
        if action == "restore":
            texts.append("sha256")
        if action in ("draft", "adopt", "activate", "release", "cancel"):
            texts.append("actor")
            if action in ("draft", "adopt"):
                receipt.parser_arguments(cmd)
                cmd.add_argument("--replaces", action="append")
            else:
                texts.extend(["institution", "order-id"])
                if action == "cancel":
                    cmd.add_argument("--reason", choices=store.REASONS, required=True, action="append")
                else:
                    paths.append("shipment")
            if action != "cancel":
                paths.append("media")
        if action in ("respond", "confirm"):
            paths.append("request")
        if action == "confirm":
            paths.extend(["response", "signature", "public-key"])
        for name in paths:
            cmd.add_argument("--" + name, type=Path, action="append", required=True)
        for name in texts:
            cmd.add_argument("--" + name, action="append", required=True)
    fields = vars(parser.parse_args())
    action = fields.pop("action")
    return action, receipt.single({k: v for k, v in fields.items() if v is not None}, parser)


def decision(action, db, request, output=None, **files):
    raw = receipt.read(request, 1024)
    digest = status.read_request(raw)["dispatch_sha256"]
    with store.status_for(db, digest) as row:
        if action == "respond":
            receipt.need(output.suffix == ".json", ADVICE["file"])
            store._private(output, new=True)
            body = status.response(raw, row["state"])
            gate.publish(output, body)
            return dict(state=row["state"], signing_required=True, response_sha256=kit.order.digest(body))
        proof = gate.evidence(request, **files)
        receipt.need(proof["request_raw"] == raw, ADVICE["changed"])
        result = status.verify(**proof, fingerprint=row["fingerprint"], dispatch_sha256=digest)
        receipt.need(result["state"] == row["state"], ADVICE["outdated"])
        return dict(state=result["state"], issued_at=result["issued_at"], reconciled=True,
                    response_sha256=kit.order.digest(proof["response_raw"]))


def operate(action, *, db, **args):
    for name, path in [("db", db), *args.items()]:
        if isinstance(path, Path):
            receipt.need(path.is_absolute() and path.resolve() == path, ADVICE["file"])
            if name == "output":
                receipt.need(path != db and not path.name.endswith(("-journal", "-shm", "-wal")), ADVICE["file"])
    if action == "init":
        store.init(db)
        return dict(records=0)
    if action in ("show", "report"):
        rows = store.listing(db)
        if action == "show":
            return dict(records=len(rows), rows=[{k: v for k, v in row.items() if k != "fingerprint"} for row in rows])
        path = args["output"]
        receipt.need(path.suffix == ".html", ADVICE["file"])
        store._private(path, new=True)
        data = report.render(rows, generated_at=store.utc())
        gate.publish(path, data)
        return dict(records=len(rows), sha256=kit.order.digest(data))
    if action in ("backup", "restore"):
        return store.snapshot(db, args["output"], expected=args.get("sha256"))
    if action in ("respond", "confirm"):
        return decision(action, db, **args)
    if action == "cancel":
        row = store.transition(db, event=action, **args)
    else:
        shipment, media = args.pop("shipment"), args.pop("media")
        receipt.need(not shipment.is_relative_to(media) and not media.is_relative_to(shipment)
                     and not db.is_relative_to(media) and not db.is_relative_to(shipment), ADVICE["path"])

        def verify(r):
            result = receipt.receive(*bundle.inputs(media), shipment=shipment, expect=r["edition"],
                                     target=r["target"], institution=r["institution"], order_id=r["order_id"],
                                     fingerprint=r["fingerprint"], expected_dispatch=r.get("dispatch_sha256"))
            return result["dispatch_sha256"]

        if action in ("draft", "adopt"):
            args["edition"] = args.pop("expect")

            def bind():
                if action == "adopt":
                    return verify(args)
                receiver = receipt.read(media / kit.FOLDER / kit.TOOL, 512 << 10)
                receipt.need(kit.order.digest(receiver) == bundle.PIN, kit.ERROR)
                result = kit.draft(media, shipment=shipment, expect=args["edition"], target=args["target"],
                                   institution=args["institution"], order_id=args["order_id"],
                                   fingerprint=args["fingerprint"])
                receipt.need(result["receiver_sha256"] == bundle.PIN, kit.ERROR)
                return result["dispatch_sha256"]

            row = store.register(db, bind=bind, **args)
        else:
            row = store.transition(db, event=action, verify=verify, **args)
    return dict(state=row["state"], event=row["history"][-1]["event"], dispatch_sha256=row["dispatch_sha256"],
                updated_at=row["updated_at"], release_checked=action == "release")


def main():
    os.umask(0o077)
    action, args = options()
    try:
        kit.offline.intake.environment()
        result = dict(ok=True, action=action, **operate(action, **args), **receipt.FLAGS)
    except (OSError, RuntimeError, ValueError, KeyError, kit.TarError, kit.BadZipFile, EOFError) as exc:
        result = gate.failure(exc, action, ADVICE, "file")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
