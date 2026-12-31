"""Build the .62 offline replacement tool for an institution retaining the .61 originals."""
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

from scripts import build_cohort_receiving as bundle, build_compact_portal as compact
from scripts import build_server_operations, build_server_setup
from scripts.check_ide_update import _archives
from scripts.portal_compact import rebuild
from scripts.portal_update import receipt_install as current
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Replacement.pyz"
NAME = f"Autograde-Replacement-{current.VERSION}.zip"
SOURCES = {"__main__.py": "portal_compact/replacement.py", "receive.py": "institution_receiving/receive.py",
           "reassemble.py": "portal_compact/reassemble.py", "verifier.py": "delivery_signature/verify.py"}


def parts(media):
    """Keep only the ZIP headers, validation data and operator tools, one profile at a time."""
    new, old = rebuild._pins(current), rebuild._pins(current.previous)
    _require(new.keys() == old.keys() and len(new) == 6, "설치본 6개의 원본 지문이 필요합니다.")
    reference = compact.profile.previous(media)
    servers = {ed: compact.profile.server_bytes(raw, ed, release=current) for ed, raw in _archives(media, current)}
    for key, _, deps in compact.medium.packages(media, compact.baseline.VERSION):
        edition, target = key.split("/")
        name = f"Autograde-Compact-{edition}-{target}.zip"
        inner, _ = compact.package(reference, key, deps, servers[edition], release=current)
        _require(sha256(inner).hexdigest() == new[name], "원본에서 다시 만든 설치본이 대조 목록과 다릅니다.")
        with ZipFile(BytesIO(inner)) as archive:
            a, b = rebuild._range(inner, archive.getinfo("packages.zip"))
            c, d = rebuild._range(inner, archive.getinfo("server.tar.gz"))
        _require(b <= c and sha256(inner[c:d]).hexdigest() == current.ARCHIVES[edition],
                 "새 설치본의 서버가 갱신본과 다릅니다.")
        outer = name.replace("Compact-", f"Server-{current.previous.VERSION}-")
        row = dict(edition=edition, target=target, input=old[name], output=new[name], outer=outer,
                   outer_pin=current.previous.DELIVERIES[outer])
        # Compare the replaced range against the *actual* prior installation media.
        raw = _read(media / f"Autograde-Server-{current.previous.VERSION}" / outer, 160 << 20)
        _require(sha256(raw).hexdigest() == row["outer_pin"], "이전 서버 설치본을 확인하세요.")
        with ZipFile(BytesIO(raw)) as archive:
            prior = archive.read(name)
        _require(sha256(prior).hexdigest() == old[name], "기존 내부 설치본이 다릅니다.")
        with ZipFile(BytesIO(prior)) as check:
            _require(check.read("packages.zip") == inner[a:b], "의존성이 바뀌면 재조합할 수 없습니다.")
        yield name, row, (inner[:a], inner[b:c], inner[d:])
        del inner, raw, prior


def tool(media):
    return package_tool(current, parts(media))


def package_tool(release, profiles, *, prepare_entry=None):
    """Build only the companion for a reviewed source/target pair."""
    files = {k: _read(ROOT / "scripts" / path, 128 << 10) for k, path in SOURCES.items()}
    if prepare_entry is not None:
        files["__main__.py"] = prepare_entry(files["__main__.py"])
    for name, data in files.items():
        compile(data, name, "exec")
    tools = {build_server_setup.TOOL: release.SETUP_PIN, build_server_operations.TOOL: release.OPERATIONS_PIN}
    for builder in (build_server_setup, build_server_operations):
        blob = builder.tool(int(release.VERSION.split(".")[-1]))
        _require(sha256(blob).hexdigest() == tools[builder.TOOL], "교체 설치 도구의 지문이 다릅니다.")
        files[builder.TOOL] = blob
    records = {}
    for name, row, chunks in profiles:
        _require(name not in records, "중복된 설치 대상입니다.")
        records[name] = row
        for index, chunk in enumerate(chunks):
            files[f"{name}.{index}"] = chunk
    _require(set(records) == set(rebuild._pins(release)), "설치 대상 누락")
    files["index.json"] = compact.encode(dict(kits=records, update=release.UPDATE, tools=tools,
                                              release=release.VERSION, update_pin=release.DELIVERIES[release.UPDATE]))
    return compact.archive(files)


def build(media, output, *, check=False):
    return publish(tool(media), output, current, "docs/operations/receipt-replacement-62.md",
                   "scripts/portal_compact/replacement.html", check=check)


def contents(program, guide, page):
    files = {TOOL: program, "README.md": _read(ROOT / guide, 48 << 10), "START.html": _read(ROOT / page, 48 << 10)}
    files["SHA256SUMS"] = compact.sums({name: sha256(raw).hexdigest() for name, raw in files.items()})
    return files


def publish(program, output, release, guide, page, *, check):
    _require(sha256(program).hexdigest() == release.REPLACEMENT_PIN, "교체 설치 프로그램의 지문을 확인하세요.")
    archive = f"Autograde-Replacement-{release.VERSION}.zip"
    files = contents(program, guide, page)
    files[archive] = bundle.packages._archive(files)
    result = {name: sha256(raw).hexdigest() for name, raw in files.items()}
    _require(result[archive] == release.REPLACEMENT_ZIP_PIN, "교체 설치 ZIP 원본과 안내서의 지문을 확인하세요.")
    bundle._write(output, files, check=check)
    return dict(release=release.VERSION, sha256=result, checked=check, signed=False, production_approved=False)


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
