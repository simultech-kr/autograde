"""Small installation desk for a new host. No signatures, keys, school state or course data."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_service_order as order
from scripts.build_readiness_update import _archive
from scripts.institution_receiving.receive import _publish, _write
from scripts.qa_files import _cli_path, _read, _require

ZIP = "Autograde-First-Install-" + order.intake.RELEASE + ".zip"
HERE = ROOT / "scripts/service_first"
ERROR = "수령 도구와 두 목록의 지문, 안내서, 새 출력 위치를 확인하세요."
TOOL_PIN = "97ee20c875076308a5444a001829745c3dc54be82fb9bcb20f94d1407c545656"
LIMIT = 256 << 10


def contents(media):
    desk = media / order.FOLDER
    verified = order.publish(media, desk, verify=True)
    _require(verified["tool_sha256"] == TOOL_PIN and verified["orders_created"] == 0, ERROR)
    items = {name: _read(HERE / name, 32 << 10).replace(b"\r\n", b"\n") for name in ("receive.py", "START.html")}
    receiver = items["receive.py"]
    compile(receiver, "receive.py", "exec", dont_inherit=True)
    _require(receiver.count(TOOL_PIN.encode()) == 1 and
             all(order.intake.RELEASE.encode() in text for text in items.values()), ERROR)
    items[order.TOOL] = _read(desk / order.TOOL, LIMIT)
    _require(order.digest(items[order.TOOL]) == TOOL_PIN, ERROR)
    items["SHA256SUMS"] = "".join(f"{order.digest(raw)}  {name}\n" for name, raw in sorted(items.items())).encode()
    return items


def build(media, output, *, check=False):
    _require(output.is_absolute() and output.parent.resolve(strict=True) == output.parent
             and output.name == ZIP and (check or not os.path.lexists(output)), ERROR)
    items = contents(media)
    raw = _archive(items)
    _require(0 < len(raw) <= LIMIT, ERROR)
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".first-") as folder:
            selected = Path(folder) / ZIP
            _write(selected, raw)
            _require(_read(selected, LIMIT) == raw, ERROR)
            _publish(selected, output)
    _require(_read(output, LIMIT) == raw, ERROR)
    return dict(verified=True, release=order.intake.RELEASE, zip_sha256=order.digest(raw), zip_bytes=len(raw),
                entries={k: order.digest(v) for k, v in items.items()}, orders_created=0,
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.media, args.output or args.media / ZIP, check=args.check), sort_keys=True))
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, BadZipFile):
        cli.error(ERROR)
