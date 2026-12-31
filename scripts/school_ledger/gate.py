"""School-side receipt with a signed snapshot for a locally retained request."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __package__:
    from scripts.school_dispatch import receipt
    from scripts.school_ledger import status
else:
    import dispatch as receipt
    import status

ADVICE = {
    **receipt.ADVICE, **status.ADVICE,
    "cancelled": "공급사가 이 발급 건을 취소했습니다. 설치를 중단하고 담당자에게 확인하세요.",
    "replaced": "새 발급 건으로 교체됐습니다. 새 자료와 발급 번호로 다시 확인하세요.",
    "path": "수령 폴더 밖의 실제 경로를 지정하세요. 새로 만들 파일과 폴더는 기존 경로를 사용할 수 없습니다.",
    "evidence": "학교가 보관한 요청과 공급사가 보낸 응답·서명 파일을 확인하세요.",
}


def publish(path, data):
    receipt.need(path.is_absolute() and path.resolve() == path and not os.path.lexists(path)
                 and path.parent.is_dir(), ADVICE["path"])
    with TemporaryDirectory(dir=path.parent, prefix=".status-") as tmp:
        stage = Path(tmp) / "item"
        receipt.io._write(stage, data)
        receipt.need(receipt.read(stage, len(data)) == data, ADVICE["changed"])
        receipt.io._publish(stage, path)


def evidence(request, response, signature, public_key):
    try:
        return dict(request_raw=receipt.read(request, 1024), response_raw=receipt.read(response, 1024),
                    signature=receipt.read(signature, 4096), public_key=receipt.read(public_key, 4096))
    except (OSError, ValueError, RuntimeError):
        raise ValueError(ADVICE["evidence"]) from None


def run(inputs, *, action, request, response=None, signature=None, output=None, **options):
    shipment = options["shipment"]
    receipt.need(shipment.is_absolute() and shipment.resolve() == shipment, ADVICE["path"])
    for path in (request, response, signature, output):
        if path:
            receipt.need(path.is_absolute() and path.resolve() == path and not path.is_relative_to(shipment)
                         and not shipment.is_relative_to(path), ADVICE["path"])
    if action == "request":
        receipt.need(request.suffix == ".json" and not os.path.lexists(request)
                     and not any(p.samefile(shipment) for p in request.parents), ADVICE["path"])
        report = receipt.receive(*inputs, **options)
        publish(request, status.request(report["dispatch_sha256"]))
        return dict(report, action=action, message="요청 원본은 보관하고 복사본만 공급사에 보내세요. 24시간 안에 확인하세요.")

    receipt.need(action in ("check", "prepare") and bool(output) == (action == "prepare"), ADVICE["path"])
    proof = (request, response, signature, shipment / "order/portal/publisher.pub")
    original = evidence(*proof)
    digest = status.read_request(original["request_raw"])["dispatch_sha256"]

    def verify():
        current = evidence(*proof)
        receipt.need(current == original, ADVICE["changed"])
        return status.verify(**current, fingerprint=options["fingerprint"], dispatch_sha256=digest)

    snapshot = verify()
    active = snapshot["state"] == "active"
    with receipt.io.destination(output if active else None, shipment) as stage:
        report = receipt.receive(*inputs, **options, expected_dispatch=digest,
                                 output=stage / "classroom" if stage else None)
        receipt.need(verify() == snapshot, ADVICE["changed"])
        if not active:
            raise ValueError(ADVICE[snapshot["state"]])
        if stage:
            receipt.io._write(stage / "status.json", receipt.encode(snapshot))
        note = "classroom/START.html을 여세요. 아직 설치하지 않았습니다." if stage else "준비할 장비에서 prepare를 실행하세요."
        return dict(report, verified_signatures=4, state="active", status_at=snapshot["issued_at"],
                    message=snapshot["issued_at"] + " 기준 유효합니다. " + note)


def failure(exc, action, messages=ADVICE, fallback="path"):
    key = next((k for k, v in messages.items() if v == str(exc)), fallback)
    return dict(ok=False, action=action, stage=key, message=messages[key], **receipt.FLAGS)


def main(*inputs):
    os.umask(0o077)
    parser = receipt.trust._Parser(prog="School-Status.pyz", allow_abbrev=False, description="학교 설치 전 발급 상태 확인")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("request", "check", "prepare"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        receipt.parser_arguments(cmd)
        names = ["request"]
        if action != "request":
            names += ["response", "signature"]
        if action == "prepare":
            names.append("output")
        for name in names:
            cmd.add_argument("--" + name, type=Path, action="append", required=True)
        cmd.add_argument("--json", action="store_true")
    values = vars(parser.parse_args())
    action, machine = values.pop("action"), values.pop("json")
    options = receipt.single(values, parser)
    try:
        receipt.offline.intake.environment()
        tool = Path(sys.argv[0]).absolute()
        receipt.need(not tool.resolve().is_relative_to(options["shipment"]), ADVICE["path"])
        digest = sha256(receipt.read(tool, 1 << 20)).hexdigest()
        result = run(inputs, action=action, **options)
        result.update(status_tool_sha256=digest)
    except (OSError, RuntimeError, ValueError, TarError, BadZipFile, EOFError) as exc:
        result = failure(exc, action)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True) if machine else result["message"])
    return int(not result["ok"])
