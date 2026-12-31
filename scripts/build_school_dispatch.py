"""Build an independent school receiver and a per-institution unsigned dispatch for external signing."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_offline_disclosure as disclosure, build_opening_desk as school, school_grader
from scripts.build_publication_install import _bundle
from scripts.school_dispatch import receipt
from scripts.qa_files import _cli_path, _read, _require


order, offline = disclosure.order, receipt.offline
TOOL = "School-Receive.pyz"
FOLDER = "Autograde-Dispatch-" + receipt.VERSION
SOURCES = ROOT / "scripts/school_dispatch"
ERROR = "인수 도구, 기존 서명 주문과 보관한 원본을 대조하세요. 기존 폴더와 겹치는 위치는 사용할 수 없습니다."
PINS = {"grade202/desk": "f55a4b0791c03b2f172b06974dae28ea551dfa48d7725b4eabd0b56443c9eed8",
        "grade199/signed": "9d396bdae6bc3af52d32b2a62834ef717951ebd510ad973c1bdf57dad34983dd"}


def proof(key):
    raw = _read(ROOT / "docs/testing/assets" / (key + ".json"), 128 << 10)
    _require(sha256(raw).hexdigest() == PINS[key], ERROR)
    return json.loads(raw)


def inputs(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media, ERROR)
    desk = proof("grade202/desk")
    _require(desk == school.build(media, media / school.FOLDER, check=True), ERROR)
    raw = _read(media / (school.FOLDER + ".zip"), 512 << 10)
    _require(school.FOLDER == receipt.DESK and desk["zip_sha256"] == order.digest(raw), ERROR)
    files = order.handout(media)
    order.original.compare(media / order.FOLDER, files)
    base = _read(media / order.original.FOLDER / "delivery.json", 1 << 20)
    _require(order.digest(base) == order.original.CATALOG and order.digest(files["offline.json"]) == order.CATALOG, ERROR)
    pages = {key: dict(size=row["html_bytes"], sha256=row["html_sha256"])
             for key, row in proof("grade199/signed")["profiles"].items()}
    _require(set(pages) == set(order.profiles()), ERROR)
    graders = {}
    for arch in ("arm64", "amd64"):
        data = school_grader.files(media, "ubuntu-" + arch)
        graders[arch] = {name: receipt.item(body) for name, body in data.items()}
        del data
    config = dict(school=receipt.item(raw), entries=desk["entries"], pages=pages,
                  graders=graders, images=school_grader.IMAGES)
    with ZipFile(BytesIO(files[order.TOOL])) as z:
        modules = {n: z.read(n) for n in ("guided_receive.py", "installer_reader.py", "intake.py", "offline.py",
                                          "receipt_io.py", "verifier.py")}
    template = _read(SOURCES / "start.html", 64 << 10).decode()
    modules["dispatch.py"] = _read(SOURCES / "receipt.py", 64 << 10)
    modules["__main__.py"] = (
        "import sys\ntry:\n    from dispatch import main\nexcept ImportError:\n"
        "    sys.exit('Python 3.12 전체 패키지와 기관 인수 도구를 확인하세요.')\n"
        f"raise SystemExit(main({base!r},{files['offline.json']!r},{config!r},{template!r}))\n").encode()
    for name, body in modules.items():
        compile(body, name, "exec", dont_inherit=True)
    return _bundle(modules), config, base, files["offline.json"]


def tool(media, output, *, check=False):
    _require(output.is_absolute() and output.resolve() == output and not media.is_relative_to(output)
             and (not output.is_relative_to(media) or output == media / FOLDER), ERROR)
    receiver, config, _, _ = inputs(media)
    note = _read(SOURCES / "README.md", 32 << 10)
    contents = {TOOL: receiver, "README.md": note}
    contents["SHA256SUMS"] = "".join(f"{order.digest(v)}  {k}\n" for k, v in sorted(contents.items())).encode()
    if not check:
        with order.io.destination(output, media / school.FOLDER) as stage:
            for name, body in contents.items():
                order.io._write(stage / name, body)
            order.original.compare(stage, contents)
    order.original.compare(output, contents)
    return dict(ok=True, release=receipt.VERSION, action="verify" if check else "tool",
                tool_sha256=order.digest(receiver), sums_sha256=order.digest(contents["SHA256SUMS"]),
                graders=config["graders"], desk_sha256=config["school"]["sha256"], orders_created=0, **receipt.FLAGS)


def draft(media, *, shipment, expect, target, fingerprint, institution, order_id, receiver_path=None):
    """Extend an existing signed two-folder order. No private key or service access."""
    receipt.identity(institution, order_id)
    offline.names(expect, target)
    _require(not shipment.is_relative_to(media) and not media.is_relative_to(shipment), ERROR)
    delivery, support = shipment / "order", shipment / "support"
    with receipt.phase("shipment"):
        receipt.root_stamp(shipment, {"order"})
        root_info = shipment.lstat()
    before = offline._snapshot(delivery, expect, target)
    receiver, config, base, supplement = inputs(media)
    trusted = receiver_path or media / FOLDER / TOOL
    _require(_read(trusted, 512 << 10) == receiver, ERROR)
    key = order.digest(receiver)
    refs = receipt.profiles(config, expect, target)
    with order.io.destination(support, delivery) as stage:
        # Regenerate the institution view from source pins and recheck both catalogs.
        view = disclosure.publish(media, delivery=delivery, expect=expect, target=target,
                                  fingerprint=fingerprint, output=stage / receipt.COMPONENTS)
        _require(view["order_signatures_verified"] is True, ERROR)
        copy = school_grader.files(media, target)
        copy[receipt.DESK + ".zip"] = _read(media / (school.FOLDER + ".zip"), 512 << 10)
        for name, raw in copy.items():
            order.io._write(stage / name, raw)
        for name, row in refs.items():
            order.trust._check_content(stage / name, row)
        issued = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        raw = receipt.manifest(base, supplement, config, delivery, institution=institution, order_id=order_id,
                               expect=expect, target=target, fingerprint=fingerprint, issued=issued, tool=key)
        order.io._write(stage / receipt.NOTE, raw)
        _require(_read(stage / receipt.NOTE, 16384) == raw and _read(trusted, 512 << 10) == receiver
                 and set(os.listdir(stage)) == set(refs) | {receipt.NOTE}, ERROR)
        with offline.phase("changed"):
            _require(offline._snapshot(delivery, expect, target) == before
                     and os.path.samestat(root_info, shipment.lstat()), ERROR)
    return dict(ok=True, action="draft", dispatch_sha256=order.digest(raw), receiver_sha256=key,
                edition=expect, target=target, release=receipt.VERSION, issued_at=issued, verified_signatures=2,
                signing_required=True, orders_created=0, **receipt.FLAGS)


def main():
    os.umask(0o077)
    parser = order.trust._Parser(description="기관별 인수 도구와 외부 서명용 명세 준비", allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("tool", "verify", "draft"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--media", type=_cli_path, action="append", required=True)
        if action == "draft":
            receipt.parser_arguments(cmd)
            cmd.add_argument("--receiver-path", action="append", type=_cli_path, default=None)
        else:
            cmd.add_argument("--output", type=_cli_path, action="append", required=True)
    values = vars(parser.parse_args())
    action = values.pop("action")
    options = receipt.single({k: v for k, v in values.items() if v is not None}, parser)
    try:
        order.intake.environment()
        result = draft(**options) if action == "draft" else tool(**options, check=action == "verify")
    except (OSError, ValueError, KeyError, RuntimeError, EOFError, TarError, BadZipFile) as exc:
        result = receipt.failure(exc, action)
        if str(exc) not in receipt.ADVICE.values():
            result.update(stage="source", message=ERROR)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
