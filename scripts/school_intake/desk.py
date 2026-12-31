"""Guided offline school intake. Keep the request in a local private folder across restarts."""
from contextlib import contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
from tarfile import TarError
from zipfile import BadZipFile

if __package__:
    from scripts.school_dispatch import receipt
    from scripts.school_ledger import gate, status
else:
    import dispatch as receipt
    import gate
    import status

RENEW = "새 요청은 같은 명령 끝에 --new를 붙여 만드세요. 이전 요청은 그대로 남습니다."
ERROR = {
    **gate.ADVICE,
    "workspace": "개인 계정이 소유한 로컬 작업 폴더에서 실행하세요. tool과 shipment는 나란히 두고 링크를 사용하지 마세요.",
    "locked": "같은 작업 폴더에서 다른 확인 작업이 진행 중입니다. 완료 후 다시 실행하세요.",
    "entry": "설치판에 standard 또는 google을 입력하고 신청 내용을 확인하세요.",
    "record": "현재 요청의 원본과 진행 기록이 일치하지 않습니다. 이전 응답은 사용하지 마세요. " + RENEW,
    "different": "요청 당시의 발급 명세나 장비와 다릅니다. 새 발급 건은 별도 작업 폴더에 두세요.",
    "existing": "이번 요청의 준비 폴더가 이미 있습니다. 기존 폴더를 보존합니다. 다시 준비하려면 새 요청을 만드세요.",
    "abort": "작업을 중단했습니다. 같은 명령을 다시 실행하면 현재 요청을 확인합니다.",
    "partial": "응답 파일이 한 개만 있습니다. 이번 요청 폴더에 response.json과 response.json.sig를 모두 넣으세요.",
    "files": "요청 폴더와 두 응답 파일의 위치와 읽기 권한을 확인하세요. 링크나 공유 쓰기 경로는 사용할 수 없습니다.",
}
STATE = "autograde.school-request.v1"
NAME = re.compile(r"(?:request-([0-9]{6})|issued-([0-9]{6})\.json)\Z")


def require(ok, code):
    if not ok:
        raise ValueError(ERROR[code])


def _directory(path, *, private=True):
    info = path.lstat()
    require(path.is_absolute() and path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid() and not info.st_mode & (0o077 if private else 0o022), "workspace")
    return info


@contextmanager
def _locked(root):
    import fcntl
    before = _directory(root, private=False)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require(os.path.samestat(before, os.fstat(fd)), "workspace")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(ERROR["locked"]) from None
        yield
    finally:
        os.close(fd)


def _series(checks):
    # Either half of a newly issued pair advances the sequence. A missing
    # folder, unfinished write or missing receipt must never select an older active reply.
    last = 0
    for name in os.listdir(checks):
        if name.startswith(("request-", "issued-")):
            match = NAME.fullmatch(name)
            require(match is not None, "record")
            number = int(match[1] or match[2])
            require(number > 0, "record")
            last = max(last, number)
    return last


def _read_record(path):
    try:
        info = path.lstat()
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "record")
        raw = receipt.read(path, 2048)
        data = json.loads(raw, object_pairs_hook=receipt.trust._unique)
        require(isinstance(data, dict) and set(data) == {
            "schema", "dispatch_sha256", "request_sha256", "number", "fingerprint"
        } and data["schema"] == STATE and all(isinstance(v, str) for v in data.values())
            and raw == receipt.encode(data), "record")
        return data
    except (OSError, ValueError, TypeError, RecursionError):
        raise ValueError(ERROR["record"]) from None


def _profile(shipment, fingerprint, digest, target):
    # The local record carries only the operator-confirmed key fingerprint and
    # digests. Recover institution, number and edition from the authenticated original.
    raw, _ = receipt.authenticated(shipment, fingerprint)
    require(sha256(raw).hexdigest() == digest, "different")
    data = json.loads(raw)
    require(data.get("target") == target and data.get("edition") in receipt.offline.LABELS, "different")
    receipt.identity(data.get("institution"), data.get("order_id"))
    return dict(shipment=shipment, target=target, expect=data["edition"], fingerprint=fingerprint,
                institution=data["institution"], order_id=data["order_id"])


def _new(inputs, shipment, target, ask, request, record, number):
    edition = ask("설치판 (standard 표준판 / google Google 연동판) > ").strip().lower()
    require(edition in receipt.offline.LABELS and edition + "-" + target in inputs[2]["pages"], "entry")
    institution = ask("기관 코드 (ORG- 포함) > ").strip()
    order_id = ask("발급 번호 (ORD- 포함) > ").strip()
    receipt.identity(institution, order_id)
    fingerprint = ask("별도 경로로 받은 공급사 공개키 지문 (SHA256: 포함) > ").strip()
    folder = request.parent
    with receipt.io.destination(folder, shipment) as stage:
        staged = stage / request.name
        result = gate.run(inputs, action="request", request=staged, shipment=shipment, target=target,
                          expect=edition, institution=institution, order_id=order_id, fingerprint=fingerprint)
        raw = receipt.read(staged, 1024)
        data = dict(schema=STATE, number=number, fingerprint=fingerprint,
                    request_sha256=sha256(raw).hexdigest(), dispatch_sha256=result["dispatch_sha256"])
        require(status.read_request(raw)["dispatch_sha256"] == data["dispatch_sha256"], "record")
        # Reserve the sequence before making the school request visible to the operator.
        gate.publish(record, receipt.encode(data))
    return data


def _current(request, record, number):
    data = _read_record(record)
    try:
        _directory(request.parent)
        raw = receipt.read(request, 1024)
    except (OSError, ValueError):
        raise ValueError(ERROR["record"]) from None
    require(data["number"] == number and sha256(raw).hexdigest() == data["request_sha256"], "record")
    query = status.read_request(raw)
    require(query["dispatch_sha256"] == data["dispatch_sha256"], "record")
    return data, query


def _exchange(inputs, root, renew, ask, say):
    shipment, checks = root / "shipment", root / "checks"
    target = receipt.offline.local_target()
    say("Autograde · 설치 전 확인 · " + receipt.offline.TARGETS[target])
    say("설치와 서버 시작은 별도로 진행합니다. 로그인 정보나 개인키는 입력하지 마세요.")
    require(shipment.is_dir() and not shipment.is_symlink(), "workspace")
    checks.mkdir(mode=0o700, exist_ok=True)
    _directory(checks)
    last = _series(checks)
    if renew:
        # A new request refreshes one dispatch. Another shipment belongs in its own workspace.
        if last:
            try:
                previous = _read_record(checks / f"issued-{last:06d}.json")
            except ValueError:
                previous = None
            if previous is not None and previous["number"] == f"{last:06d}":
                _profile(shipment, previous["fingerprint"], previous["dispatch_sha256"], target)
        require(ask("이전 요청은 보관하고 새 요청만 사용합니다. 계속하려면 yes > ").strip() == "yes", "abort")
    fresh = renew or not last
    index = last + 1 if fresh else last
    require(index <= 999999, "record")
    number = f"{index:06d}"
    folder, record = checks / ("request-" + number), checks / ("issued-" + number + ".json")
    request = folder / "request.json"
    if fresh:
        say("1/3 · 신청 정보와 자료 대조")
        _new(inputs, shipment, target, ask, request, record, number)
    saved, query = _current(request, record, number)
    options = _profile(shipment, saved["fingerprint"], saved["dispatch_sha256"], target)
    label = receipt.offline.LABELS[options["expect"]]
    limit = datetime.fromisoformat(query["requested_at"]) + timedelta(hours=24)
    relative = folder.relative_to(root).as_posix()
    say(f"2/3 · {label} · 현재 요청 폴더 {relative}")
    say("확인 기한 " + limit.astimezone().isoformat(timespec="seconds") + " (장비 시간)")
    response, signature = folder / "response.json", folder / "response.json.sig"
    have = [os.path.lexists(p) for p in (response, signature)]
    require(have[0] == have[1], "partial")
    details = dict(folder=folder, dispatch_sha256=saved["dispatch_sha256"])
    if not have[0]:
        say(f"{relative}/request.json 복사본만 공급사에 보내세요. 원본은 이곳에 보관하세요.")
        say("response.json과 response.json.sig를 같은 요청 폴더에 넣은 뒤 같은 명령을 다시 실행하세요.")
        say("지금 터미널을 닫아도 됩니다.")
        return dict(details, step="requested" if fresh else "waiting")
    proof = dict(request=request, response=response, signature=signature)
    key = shipment / "order/portal/publisher.pub"
    before = gate.evidence(**proof, public_key=key)
    try:
        result = gate.run(inputs, action="check", **options, **proof)
    except ValueError as exc:
        # Only the checker can produce these decisions, after verifying all four signatures.
        for state in ("cancelled", "replaced"):
            refusal = folder / (state + ".txt")
            if str(exc) == ERROR[state] and not os.path.lexists(refusal):
                gate.publish(refusal, (ERROR[state] + "\n").encode())
        raise
    for state in ("cancelled", "replaced"):
        require(not os.path.lexists(folder / (state + ".txt")), state)
    require(result["dispatch_sha256"] == saved["dispatch_sha256"], "different")
    say("3/3 · " + result["status_at"] + " 기준 유효 · 서명 4개와 파일 11개 확인")
    say("응답 이후의 취소는 자동으로 반영되지 않습니다. 변경 통지를 받았다면 중단하세요.")
    output = folder / "verified"
    require(not os.path.lexists(output), "existing")
    if ask("준비하려면 yes, 확인만 마치려면 Enter > ").strip() != "yes":
        say("확인만 마쳤습니다. 준비 폴더를 만들지 않았습니다.")
        return dict(details, step="checked")
    # Input can change or expire while the operator is reading the prompt.
    def consistent():
        require(_series(checks) == index and _current(request, record, number) == (saved, query)
                and before == gate.evidence(**proof, public_key=key), "changed")

    consistent()
    with receipt.io.destination(output, shipment) as stage:
        result = gate.run(inputs, action="prepare", output=stage / "intake", **options, **proof)
        require(result["dispatch_sha256"] == saved["dispatch_sha256"], "different")
        for name in ("classroom", "status.json"):
            receipt.io._publish(stage / "intake" / name, stage / name)
        (stage / "intake").rmdir()
        consistent()
    say("준비를 마쳤습니다. " + relative + "/verified/classroom/START.html을 여세요.")
    return dict(details, step="prepared", prepared_server_files=result["prepared_server_files"])


def run(inputs, root, *, renew=False, ask=input, say=print):
    with _locked(root):
        return _exchange(inputs, root, renew, ask, say)


def main(*inputs):
    os.umask(0o077)
    parser = receipt.trust._Parser(prog="School-Intake.pyz", description="학교 설치 전 확인과 이어서 준비", allow_abbrev=False)
    parser.add_argument("--new", action="store_true", help="현재 요청을 보관하고 새 요청을 만듭니다.")
    args = parser.parse_args()
    try:
        receipt.offline.intake.environment()
        run(inputs, Path.cwd(), renew=args.new)
    except (KeyboardInterrupt, EOFError):
        print(ERROR["abort"], file=sys.stderr)
        return 1
    except (ValueError, OSError, RuntimeError, TarError, BadZipFile, KeyError) as exc:
        error = gate.failure(exc, "intake", ERROR, "files")
        print(error["message"], file=sys.stderr)
        if error["stage"] in ("status_expired", "status_request", "existing"):
            print(RENEW, file=sys.stderr)
        return 1
    return 0
