"""Build an offline .63 recovery companion from the .62 classroom media and issued .63 update."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom62 as prior, build_receipt_replacement as base
from scripts import build_compact_portal as compact
from scripts.check_ide_update import _archives
from scripts.portal_compact import rebuild
from scripts.portal_update import lookup_install as current
from scripts.qa_files import _cli_path, _require

TOOL = base.TOOL
NAME = f"Autograde-Replacement-{current.VERSION}.zip"
GUIDE = "docs/operations/lookup-replacement-63.md"
PAGE = "scripts/portal_compact/lookup-replacement.html"
ENTRY = "8715226925a9488e60f1e5033471b6b14941b555a1c98fc811b21e76c1366e55"


def entry(template):
    """Retain the issued verifier and publisher. Classroom ZIPs contain server/Compact, not a root member."""
    _require(sha256(template).hexdigest() == ENTRY, "교체 설치 프로그램의 기준 소스를 확인하세요.")
    source = template.decode().replace(".62", ".63").replace(".61", ".62")
    for anchor, value in (
        ('row["outer_pin"], 160 << 20, ".62 서버 설치 파일"', 'row["outer_pin"], 200 << 20, ".62 통합 설치 파일"'),
        ('data = outer.read(name)', 'data = outer.read("server/" + name)'),
        ('.62 서버 ZIP 또는 그 안의 Autograde-Compact ZIP', '.62 통합 설치 ZIP 또는 그 안의 server/Autograde-Compact ZIP'),
    ):
        _require(source.count(anchor) == 1, "통합 설치 경로를 확인하세요.")
        source = source.replace(anchor, value)
    return source.encode()


def parts(media):
    before, after = rebuild._pins(current.previous), rebuild._pins(current)
    _require(before.keys() == after.keys() and len(after) == 6, "두 버전의 설치 조합이 다릅니다.")
    listing = prior.common.checked(prior.DELIVERY, prior.DELIVERY_PIN, 16 << 10)
    reference = compact.profile.previous(media)
    servers = {ed: compact.profile.server_bytes(raw, ed, release=current) for ed, raw in _archives(media, current)}
    for key, _, deps in compact.medium.packages(media, compact.baseline.VERSION):
        ed, target = key.split("/")
        name = f"Autograde-Compact-{ed}-{target}.zip"
        inner, _ = compact.package(reference, key, deps, servers[ed], release=current)
        _require(sha256(inner).hexdigest() == after[name], "다시 만든 설치본이 .63 지문과 다릅니다.")
        with ZipFile(BytesIO(inner)) as built:
            a, b = rebuild._range(inner, built.getinfo("packages.zip"))
            c, d = rebuild._range(inner, built.getinfo("server.tar.gz"))
        _require(b <= c and sha256(inner[c:d]).hexdigest() == current.ARCHIVES[ed],
                 "서버와 의존성 범위를 확인하세요.")
        outer = prior.filename(target, ed)
        original = prior.base.delivery._select(listing, outer, "institution")
        _require(original["release"] == current.previous.VERSION and original["size"] <= 200 << 20,
                 "교체 전 설치 ZIP의 판과 크기를 확인하세요.")
        existing = prior.server_files(media, target, ed)[name]
        _require(sha256(existing).hexdigest() == before[name], ".62 내부 설치 파일을 확인하세요.")
        with ZipFile(BytesIO(existing)) as previous:
            _require(previous.read("packages.zip") == inner[a:b], "의존성이 변경되어 재조합할 수 없습니다.")
        row = dict(edition=ed, target=target, input=before[name], output=after[name],
                   outer=outer, outer_pin=original["sha256"])
        yield name, row, (inner[:a], inner[b:c], inner[d:])
        del inner, existing


def tool(media):
    return base.package_tool(current, parts(media), prepare_entry=entry)


def build(media, output, *, check=False):
    return base.publish(tool(media), output, current, GUIDE, PAGE, check=check)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(cli.parse_args())), sort_keys=True))
    except (OSError, ValueError, KeyError, BadZipFile, RuntimeError) as exc:
        cli.exit(1, f"교체 설치 도구 검증 중단 · {exc}\n")
