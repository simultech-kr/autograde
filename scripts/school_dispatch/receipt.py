"""School-side dispatch receipt. Runs with the two reviewed catalogs embedded in the receiver."""
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import sys
from tarfile import TarError
from zipfile import BadZipFile, ZipFile

if __package__:
    from scripts.assisted_delivery import offline
else:
    import offline

io, trust, need = offline.io, offline.trust, offline.need
VERSION = offline.intake.RELEASE
NAMESPACE = "autograde-dispatch-v1@simultech-kr"
DESK = "Autograde-School-" + VERSION
NOTE = "dispatch.json"
SIGNATURE = NOTE + ".sig"
COMPONENTS = "components.html"
NOTICES = "grader-notices.txt"
FLAGS = dict(installed=False, service_started=False, production_approved=False, redistribution_approved=False)
ADVICE = {
    **offline.ADVICE,
    "shipment": "수령 폴더에 order와 support 두 폴더만 두세요. 확인 도구는 밖에서 실행하세요.",
    "recipient": "별도 경로로 확인한 기관 코드와 발급 번호를 입력하세요. 학번·이름·이메일은 사용하지 않습니다.",
    "support": "support 폴더의 기관 명세와 서명, 도우미 ZIP, 구성 안내, 채점기와 고지 파일을 확인하세요.",
    "signature": "기관 명세의 서명과 승인된 공급사 지문을 확인하세요. 도구나 전달 자료가 바뀌면 새 명세가 필요합니다.",
    "match": "기관 코드·발급 번호, 신청한 설치판과 기종, 별도로 받은 확인 도구가 이번 발급 명세와 일치해야 합니다.",
    "grader": "신청 기종용 Python 채점기와 고지 파일의 내용이 다릅니다. 실행하지 말고 원본을 다시 받으세요.",
    "components": "서버 구성 안내가 해당 설치판의 원본과 다릅니다. 원본을 다시 받으세요.",
    "school": "기관 설치 도우미가 확인한 판과 다릅니다. 원본 ZIP을 다시 받으세요.",
}


@contextmanager
def phase(code):
    try:
        yield
    except (ValueError, OSError, RuntimeError, EOFError, TarError, BadZipFile) as exc:
        raise ValueError(ADVICE[code]) from exc


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def item(raw):
    return dict(size=len(raw), sha256=sha256(raw).hexdigest())


def read(path, limit):
    with trust._regular(path) as (stream, size):
        need(0 < size <= limit, ADVICE["changed"])
        body = stream.read(size + 1)
        need(len(body) == size, ADVICE["changed"])
        return body


def identity(institution, order_id):
    for prefix, code in (("ORG", institution), ("ORD", order_id)):
        need(isinstance(code, str) and re.fullmatch(prefix + r"-[A-Z0-9]{12,24}", code), ADVICE["recipient"])


def grader(target):
    need(target in offline.TARGETS, ADVICE["target"])
    return "Autograde-Python-Grader-linux-" + target.split("-")[1] + ".pyz"


def profiles(config, edition, target):
    offline.names(edition, target)
    arch = target.split("-")[1]
    return {DESK + ".zip": config["school"], COMPONENTS: config["pages"][edition + "-" + target],
            **config["graders"][arch]}


def order_files(base, supplement, order, edition, target):
    # Four payload digests come from the authenticated catalogs. Bind all three
    # remaining public key/signature files to their actual delivered bytes.
    rows = {"order/portal/" + r["name"]: dict(size=r["size"], sha256=r["sha256"])
            for r in offline.intake.rows(base, edition)}
    for name in offline.names(edition, target):
        ref = trust._select(supplement, name, "institution")
        rows["order/offline/" + name] = dict(size=ref["size"], sha256=ref["sha256"])
    for rel in ("portal/publisher.pub", "portal/delivery.json.sig", "offline/offline.json.sig"):
        rows["order/" + rel] = item(trust._read(order / rel))
    return rows


def manifest(base, supplement, config, order, *, institution, order_id, expect, target, fingerprint, issued, tool):
    identity(institution, order_id)
    extras = profiles(config, expect, target)
    entries = order_files(base, supplement, order, expect, target)
    entries.update({"support/" + name: row for name, row in extras.items()})
    return encode(dict(schema="autograde.school-dispatch.v1", release=VERSION, institution=institution,
                       order_id=order_id, edition=expect, target=target, issued_at=issued,
                       publisher_fingerprint=fingerprint, receiver_sha256=tool,
                       catalogs={"delivery.json": item(base), "offline.json": item(supplement)},
                       files=entries, runner_image=config["images"][target.split("-")[1]],
                       production_approved=False, redistribution_approved=False))


def root_stamp(folder, names):
    meta = folder.lstat()
    need(folder.is_absolute() and stat.S_ISDIR(meta.st_mode) and folder.resolve(strict=True) == folder
         and set(os.listdir(folder)) == names and all(stat.S_ISDIR((folder / n).lstat().st_mode) for n in names),
         ADVICE["shipment"])
    return trust._stamp(meta)


def snapshot(shipment, expect, target, refs):
    with phase("shipment"):
        parent = root_stamp(shipment, {"order", "support"})
    before = offline._snapshot(shipment / "order", expect, target)
    with phase("support"):
        support = shipment / "support"
        names = set(refs) | {NOTE, SIGNATURE}
        need(set(os.listdir(support)) == names, ADVICE["support"])
        return parent, before, io._directory(support, names)


def authenticated(folder, fingerprint):
    with phase("signature"):
        raw = read(folder / "support" / NOTE, 16384)
        key = trust._public_key(trust._read(folder / "order/portal/publisher.pub"), fingerprint)
        sig = trust._signature(trust._read(folder / "support" / SIGNATURE), key, NAMESPACE)
        trust._authenticate(raw, sig, key, NAMESPACE)
        # issued_at is descriptive. Offline receipt also works during later
        # restoration. Never infer entitlement or current approval from it.
        try:
            issued = json.loads(raw.decode("utf-8"), object_pairs_hook=trust._unique)["issued_at"]
            moment = datetime.strptime(issued, "%Y-%m-%dT%H:%M:%SZ")
            need(moment.strftime("%Y-%m-%dT%H:%M:%SZ") == issued, ADVICE["signature"])
        except (KeyError, TypeError, RecursionError):
            raise ValueError(ADVICE["signature"]) from None
        return raw, issued


def school(source, config, stage):
    with phase("school"):
        raw = read(source, 512 << 10)
        need(item(raw) == config["school"], ADVICE["school"])
        if stage is None:
            return
        folder = stage / "school"
        folder.mkdir(mode=0o700)
        with ZipFile(BytesIO(raw)) as archive:
            # Names are from the independently pinned tool, never from the ZIP.
            need(sorted(archive.namelist()) == sorted(DESK + "/" + n for n in config["entries"]), ADVICE["school"])
            for name, pin in config["entries"].items():
                body = archive.read(DESK + "/" + name)
                need(sha256(body).hexdigest() == pin, ADVICE["school"])
                dest = folder / name
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                io._write(dest, body)
                trust._check_content(dest, item(body))


def landing(template, result):
    fields = dict(edition=offline.LABELS[result["edition"]], target=offline.TARGETS[result["target"]],
                  arch=result["target"].split("-")[1], image=result["runner_image"], proof=result["dispatch_sha256"])
    for k, v in fields.items():
        token = "{{" + k + "}}"
        need(token in template, ADVICE["school"])
        template = template.replace(token, v)
    need("{{" not in template, ADVICE["school"])
    return template.encode()


def receive(base, supplement, config, template, tool, *, shipment, expect, target, institution, order_id,
            fingerprint, output=None, expected_dispatch=None):
    identity(institution, order_id)
    if output is not None:
        need(target == offline.local_target(), ADVICE["target"])
        need(output.is_absolute() and output.resolve() == output and not os.path.lexists(output)
             and output.parent.is_dir() and not output.is_relative_to(shipment), ADVICE["location"])
    refs = profiles(config, expect, target)
    before = snapshot(shipment, expect, target, refs)
    order, support = shipment / "order", shipment / "support"
    raw, issued = authenticated(shipment, fingerprint)
    expected = manifest(base, supplement, config, order, institution=institution, order_id=order_id, expect=expect,
                        target=target, fingerprint=fingerprint, issued=issued, tool=tool)
    need(raw == expected, ADVICE["match"])
    need(expected_dispatch is None or sha256(raw).hexdigest() == expected_dispatch, ADVICE["changed"])
    with io.destination(output, shipment) as stage:
        result = offline.receive(base, supplement, delivery=order, expect=expect, target=target,
                                 fingerprint=fingerprint, output=stage / "ready" if stage else None)
        school(support / (DESK + ".zip"), config, stage)
        for name in (grader(target), NOTICES, COMPONENTS):
            with phase("components" if name == COMPONENTS else "grader"):
                offline._copy(support / name, refs[name], stage / name if stage else None)
        report = dict(schema="autograde.school-receipt.v1", ok=True, release=VERSION, target=target, edition=expect,
                      action="prepare" if stage else "check", verified_signatures=3, recipient_matched=True,
                      dispatch_sha256=sha256(raw).hexdigest(), receiver_sha256=tool, issued_at=issued,
                      runner_image=config["images"][target.split("-")[1]], verified_files=11,
                      prepared_server_files=result["prepared_files"], **FLAGS)
        if stage:
            for name, body in (("receipt.json", encode(report)), ("START.html", landing(template, report))):
                io._write(stage / name, body)
                trust._check_content(stage / name, item(body))
        with offline.phase("changed"):
            need(snapshot(shipment, expect, target, refs) == before, ADVICE["changed"])
    return report


def parser_arguments(cmd):
    cmd.add_argument("--shipment", type=Path, action="append", required=True)
    cmd.add_argument("--expect", choices=offline.LABELS, action="append", required=True)
    cmd.add_argument("--target", choices=offline.TARGETS, action="append", required=True)
    for name in ("institution", "order-id", "fingerprint"):
        cmd.add_argument("--" + name, action="append", required=True)


def single(options, parser):
    if any(len(group) != 1 for group in options.values()):
        parser.error("repeated option")
    return {name: group[0] for name, group in options.items()}


def failure(exc, action):
    code = next((k for k, message in ADVICE.items() if message == str(exc)), "prepare")
    return dict(ok=False, stage=code, action=action, message=ADVICE[code], **FLAGS)


def guided(base, supplement, config, template, digest):
    target = offline.local_target()
    print("수업 서버용 설치 자료 확인 · " + offline.TARGETS[target])
    print("담당자에게 별도 경로로 받은 값을 입력하세요. 이 도구는 설치하거나 서버를 시작하지 않습니다.")
    opts = dict(shipment=Path.cwd() / "shipment", target=target,
                expect=input("설치판 (표준판 standard / Google 연동판 google) > ").strip(),
                institution=input("기관 코드 (ORG- 포함) > ").strip(),
                order_id=input("발급 번호 (ORD- 포함) > ").strip(),
                fingerprint=input("공급사 공개키 지문 (SHA256: 포함) > ").strip())
    current = receive(base, supplement, config, template, digest, **opts)
    print(offline.LABELS[opts["expect"]] + " · 기관과 발급 번호, 서명 3개 및 파일 11개 확인 완료.")
    print("기관 명세 SHA-256 · " + current["dispatch_sha256"])
    if input("classroom 폴더에 준비하려면 yes, 확인만 하려면 Enter > ").strip() != "yes":
        print("확인만 마쳤습니다. 준비 폴더는 만들지 않았습니다.")
        return
    receive(base, supplement, config, template, digest, output=Path.cwd() / "classroom",
            expected_dispatch=current["dispatch_sha256"], **opts)
    print("classroom/START.html을 여세요. 아직 설치하거나 기동하지 않았습니다.")


def main(base, supplement, config, template):
    os.umask(0o077)
    parser = trust._Parser(prog="School-Receive.pyz", allow_abbrev=False, description="기관별 오프라인 자료 인수")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "prepare"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        parser_arguments(cmd)
        if action == "prepare":
            cmd.add_argument("--output", type=Path, action="append", required=True)
        cmd.add_argument("--json", action="store_true")
    commands.add_parser("guided", allow_abbrev=False, help="현재 폴더의 shipment를 확인하고 준비합니다.")
    values = vars(parser.parse_args())
    action, machine = values.pop("action"), values.pop("json", False)
    options = single(values, parser)
    try:
        offline.intake.environment()
        tool = Path(sys.argv[0]).absolute()
        for arg in ("shipment", "output"):
            if arg in options:
                p = options[arg].resolve()
                need(not tool.is_relative_to(p) and not p.is_relative_to(tool), ADVICE["location"])
        digest = sha256(read(tool, 512 << 10)).hexdigest()
        if action == "guided":
            guided(base, supplement, config, template, digest)
            return 0
        report = receive(base, supplement, config, template, digest, **options)
        text = (f'{offline.LABELS[report["edition"]]} · {offline.TARGETS[report["target"]]} · '
                '기관과 발급 번호, 서명 3개 및 파일 11개 확인 완료. ')
        text += "새 폴더의 START.html을 여세요. 아직 설치하지 않았습니다." if action == "prepare" else "대상 장비에서 prepare를 실행하세요."
    except (KeyboardInterrupt, EOFError):
        print("입력이 중단됐습니다. 기존 준비 폴더가 있는지 확인하고 다시 진행하세요.", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, TarError, BadZipFile) as exc:
        report = failure(exc, action)
        text = report["message"]
    print(json.dumps(report, ensure_ascii=False, sort_keys=True) if machine else text)
    return int(not report["ok"])
