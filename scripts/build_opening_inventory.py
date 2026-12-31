"""Offline institution review of a R10.49.21–23 ZIP and its transfer sets.

No installation, execution of inputs, signing, or release approval. Use Python
3.12 -ISB from a trusted checkout. Every archive has an independent pin.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parent.parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_institution_handoff as handoff, build_institution_review as review
from scripts import build_institution_lineage as lineage, build_python_acceptance as qa
from scripts import inspect_portal_runtime as browser, institution_babel_addendum as babel
from scripts import institution_next_sources as next_sources, institution_npm_origins as npm
from scripts import institution_inventory as inventory, institution_packages as packages
from scripts import institution_semver_inventory as semver, prepare_offline_classroom as offline
from scripts import prepare_python_feedback_update as update
from scripts.prepare_python_readiness_update import DELIVERY, READINESS
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require

EDITION = handoff.OPENING_RELEASE
EARLIER_EVIDENCE = "9da8eda6b71c0f9a307057b5d5b5495282a5d1d3bff6b44176a11f49dddce157"
TEMPLATE = Path(__file__).with_name("opening_inventory.html")
GUIDE = ROOT / "docs/operations/python-opening-inventory.md"


class Release(NamedTuple):
    version: str
    archive: str
    review: str
    pins: dict[str, tuple[int, str]]
    kits: dict[str, str]


def _release(*, readiness=False, delivery=False):
    require(not (readiness and delivery), "한 번에 한 버전만 검토하세요.")
    if delivery:
        return Release(handoff.DELIVERY_RELEASE, handoff.DELIVERY_KIT, handoff.DELIVERY_REVIEW,
                       handoff.DELIVERY_PINS, DELIVERY)
    if readiness:
        return Release(handoff.READINESS_RELEASE, handoff.READINESS, handoff.READINESS_REVIEW,
                       handoff.READINESS_PINS, READINESS)
    return Release(EDITION, handoff.OPENING, handoff.OPENING_REVIEW, handoff.OPENING_PINS, update.OPENING)


def _opening(path, *, readiness=False, delivery=False):
    release = _release(readiness=readiness, delivery=delivery)
    name = release.archive
    size, pin = release.pins[name]
    raw = offline.local(path, size)
    require(path.name == name and len(raw) == size and digest(raw) == pin,
            f"{name} 설치 ZIP의 원래 이름, 크기와 SHA-256을 확인하세요.")
    with ZipFile(BytesIO(raw)) as archive:
        result = {edition: archive.read(f"{edition}/{offline.KIT}") for edition in packages.EDITIONS}
    require({k: digest(v) for k, v in result.items()} == release.kits, "설치판이 다릅니다.")
    return pin, result


def _locks(data, edition):
    locks = offline._server_locks(data)
    # The opening ZIP is intentionally separate from the test harness.
    # Its QA transfer wheels must still match the same pinned development lock.
    locks["qa-requirements.txt"] = qa._requirements(locks["uv.lock"])
    pins = {**offline.LOCK_PINS, "uv.lock": offline.WEB_UV_LOCK, "package-lock.json": offline.LOCK_4918}
    if edition == "google":
        pins["server-requirements.txt"] = offline.GOOGLE_REQUIREMENTS
    require({k: digest(v) for k, v in locks.items()} == pins and offline.baseline(locks) == "R10.49.18-" + edition,
            "설치판과 Python·웹 의존성 5종의 지문이 다릅니다.")
    return locks


def _transfer(path, kit, edition, target, locks, index, cache, *, spec=None, readiness=False, delivery=False):
    release = spec or _release(readiness=readiness, delivery=delivery)
    baseline = offline.baseline(locks)
    pin = semver.PACKS[f"{baseline}/{target}"]
    scope = f"{edition}/{target}"
    # All readers inspect the same bounded private snapshot. Discard it before
    # opening the next transfer, rather than duplicating all four on disk.
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        pack, server = root / "dependencies.zip", root / offline.KIT
        raw = offline.local(path, 112 << 20)
        require(digest(raw) == pin, f"{scope} 의존성 ZIP의 판과 기종을 확인하세요.")
        pack.write_bytes(raw)
        del raw
        server.write_bytes(kit)
        check = offline.verify(locks, pack)
        require(check["sha256"] == pin and check["target"] == target, "의존성 ZIP의 내용이 다릅니다.")
        for rows, texts in packages._set(locks, target, pack, cache):
            index.add(scope, rows, texts)
        patch = semver.build(pack, ROOT / "scripts/deploy/web_vendor", kit=server)
    with ZipFile(BytesIO(patch)) as archive:
        report = json.loads(archive.read("report.json"))
    require(report["release"] == f"{release.version}-{edition}" and report["target"] == target
            and report["kit"]["kit_sha256"] == release.kits[edition] and report["offline_zip_sha256"] == pin,
            "교체 후 구성과 설치판·장비가 다릅니다.")
    check.update(dependency_baseline=baseline, inventory_sha256=digest(patch))
    return check, patch


def _browser(data, edition):
    page, source = browser.server_sources(data)
    result, base, assets = browser.read_runtime(page, "server", edition, browser.kit.LAB)
    items = base + browser.NOTICES["extra_notices"]()
    require(browser.canonical(items) == browser.FULL_DIGEST, "브라우저 고지 14개의 원본이 다릅니다.")
    source["page_sha256"] = result["page_sha256"]
    return source, items, assets


def _supplement(rows, previous, texts):
    # Reuse only a declaration and its linked text for an identical compiled
    # module in a byte-identical Next.js tarball. Never carry release status,
    # grader images, prior server wheels or inferred package versions forward.
    raw = offline.local(previous / "evidence.json", 128 << 10)
    require(digest(raw) == EARLIER_EVIDENCE, "보충 근거 목록의 지문이 다릅니다.")
    record, = (item for item in json.loads(raw) if item["name"] == "string-hash")
    row, = (r for r in rows if r["group"] == "npm-nested" and r["name"] == record["name"])
    require(all(row[key] == record[key] for key in ("group", "version", "evidence", "parent_sha256")),
            "같은 버전의 내장 코드에만 고지를 연결할 수 있습니다.")
    paths = ["evidence/small/" + record[key] for key in ("declaration", "reference")]
    extra = {path: offline.local(previous / path, 128 << 10) for path in paths}
    lineage._link_declaration(row, record, extra, texts)
    require(row["notice_sources"] == record["notices"], "저작자 선언과 참조문의 지문이 다릅니다.")
    row["note"] = "내장된 string-hash 1.1.3의 선언과 참조문을 별도 자료에서 연결했습니다."


def _babel(previous, dependencies):
    # The evidence directory also contains an older guide. Rebuild the guide
    # from today's four input pins, never copy it into a new release.
    source = previous / "babel"
    with TemporaryDirectory() as temp:
        folder = Path(temp).resolve()
        raw = offline.local(source / babel.inputs.FILE, 256 << 10)
        require(digest(raw) == babel.inputs.REVIEW, "Babel 입력 근거가 다릅니다.")
        (folder / babel.inputs.FILE).write_bytes(raw)
        for pin in {p["notice"]["sha256"] for p in json.loads(raw)["packages"]}:
            name = pin + ".txt"
            (folder / name).write_bytes(offline.local(source / name, 128 << 10))
        return babel.collect(folder, dependencies, maintenance=True)


def _milo(rows, dependencies, transfers):
    from scripts import institution_node_lineage as node
    row, = (item for item in rows if item["name"] == "undici/lib/milo")
    parent, = (item for item in rows if item["name"] == "undici")
    require(parent["targets"] == row["targets"] == sorted(transfers), "undici 대조 대상이 다릅니다.")
    key = sorted(transfers)[0]
    data = offline.local(dependencies / (key + ".zip"), 112 << 20)
    require(digest(data) == transfers[key]["sha256"], "undici 검사 중 의존성 ZIP이 변경되었습니다.")
    with ZipFile(BytesIO(data)) as archive:
        tar = archive.read("npm/undici/undici-8.14.1.tgz")
    require(digest(tar) == parent["evidence"], "undici 원본을 확인하세요.")
    pending = {r["name"]: r["evidence"] for r in rows if r["name"].startswith("undici/")}
    # The fetch implementation changed. Its notice alone cannot identify it.
    milo = node._undici(node._tar(tar), pending, parent["evidence"])[0]
    row.update(version=milo["resolved_version"], note=milo["summary"], issues=[milo["remaining"]],
               parent_sha256=parent["evidence"], comparison=milo["comparison"])


def collect(path, dependencies, previous, *, readiness=False, delivery=False):
    options = dict(readiness=readiness, delivery=delivery)
    pin, kits = _opening(path, **options)
    return collect_kits(_release(**options), pin, kits, dependencies, previous)


def collect_kits(spec, pin, kits, dependencies, previous):
    """Read the same transfer inventory from either an opening or operations kit."""
    require({k: digest(v) for k, v in kits.items()} == spec.kits
            and spec.pins[spec.archive][1] == pin, "설치판과 원본 배포 파일을 확인하세요.")
    release = spec.version
    index = inventory.Index(npm=npm.collect(previous / "sources" / npm.NAME),
                            nested=next_sources.collect(previous / "sources" / next_sources.NAME))
    transfers, files, sources, cache = {}, {}, {}, {}
    common = None
    for edition, kit in kits.items():
        locks = _locks(kit, edition)
        wheel = packages._server_wheel(kit)
        source, items, assets = _browser(kit, edition)
        sources[edition] = source
        if common is None:
            notices, raw = browser.notice_files(items)
            review._add_browser(index, dict(python=browser.BROWSER["PYTHON"], notices=notices), raw)
            common = items, assets
        require(common == (items, assets) and source["wheel_sha256"] == wheel[0][0]["evidence"],
                "두 판의 실습 파일, 고지 또는 설치 wheel이 다릅니다.")
        for target in packages.SYSTEMS:
            scope = f"{edition}/{target}"
            index.add(scope, *wheel)
            key = scope + ".zip"
            transfers[scope], files["inventory/" + key] = _transfer(
                dependencies / key, kit, edition, target, locks, index, cache, spec=spec)
    rows = index.components()
    _supplement(rows, previous, index.texts)
    _milo(rows, dependencies, transfers)
    summary, addendum = _babel(previous, dependencies)
    require(summary["dependency_archives"] == {k + ".zip": v["sha256"] for k, v in transfers.items()},
            "Babel 대조 기록과 이번 의존성 파일이 다릅니다.")
    for row in rows:
        if row["group"] == "browser":
            row["targets"] = sorted(transfers)
        if row["name"] == "babel-packages":
            row["note"] = "직접 입력 17개와 전이 입력 112개를 babel/README.md에서 확인하세요."
        if row["name"] == "semver" and row["group"] == "npm-nested":
            row["note"] = "Next.js 공급 원본에 포함됩니다. 교체 후 7.8.6의 근거는 판·기종별 ZIP에 있습니다."
    counts = dict(rows=len(rows), groups=dict(Counter(row["group"] for row in rows)),
                  issues=sum(bool(row["issues"]) for row in rows), missing_version=sum(not r["version"] for r in rows),
                  missing_text=sum(not r["notices"] for r in rows), originals=len(index.texts))
    require(counts["groups"] == {"browser": 13, "npm": 71, "npm-nested": 149, "python": 27, "server": 1}
            and all(row["targets"] and set(row["targets"]) <= transfers.keys() for row in rows),
            "기대 구성 수 또는 대상 기종이 다릅니다.")
    report = dict(schema="autograde.opening-inventory.v1", release=release, opening_sha256=pin, kits=sources,
                  sha256sums=digest(encode(transfers)), transfers=transfers, babel=summary, components=rows,
                  counts=counts, full_sbom=False, production_approved=False, license_review_complete=False,
                  scope="Original transfer sets including QA and browser, before web changes. See inventory/ for deltas.",
                  exclusions=["Grader image", "Host system", "IDE", "Actual installation", "Full dependency graph"])
    return report, index.texts, {**files, **addendum}


def render(report, *, template=None):
    html = TEMPLATE.read_text(encoding="utf-8") if template is None else template
    for tag in ("script", "style"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        marker = f"@{tag.upper()}_HASH@"
        require(html.count(marker) == 1, "검토 화면 정책의 자리를 확인하세요.")
        html = html.replace(marker, b64encode(sha256(source.encode()).digest()).decode())
    require(html.count("@REPORT_JSON@") == 1, "검토 자료의 자리를 확인하세요.")
    escaped = encode(report).decode().replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return html.replace("@REPORT_JSON@", escaped).encode()


def bundle(report, texts, additional):
    targets = {name for row in report["components"] for name in row["notices"]}
    require(targets == texts.keys() and all(inventory._text(data) == name for name, data in texts.items()),
            "고지 원문과 구성 목록을 대조하세요.")
    sbom = inventory.sbom(report)
    sbom["metadata"]["properties"] += inventory._properties(
        opening_sha256=report["opening_sha256"], inventory_scope=report["scope"])
    guide = GUIDE.read_bytes()
    if report["release"] != EDITION:
        release = _release(readiness=report["release"] == handoff.READINESS_RELEASE,
                           delivery=report["release"] == handoff.DELIVERY_RELEASE)
        require(report["release"] == release.version and guide.count(handoff.OPENING.encode()) == 1,
                "검토 문서와 설치 ZIP의 버전을 확인하세요.")
        guide = guide.replace(handoff.OPENING.encode(), release.archive.encode())
        guide = guide.replace(EDITION.encode(), release.version.encode())
    files = {**texts, **additional, "README.md": guide, "START.html": render(report),
             "report.json": encode(report), "software.cdx.json": encode(sbom),
             "issues.csv": inventory.issues_csv(report["components"])}
    files["SHA256SUMS"] = checksums(files)
    return inventory._pack_preview(files)


def publish(payload, dest, *, check, readiness=False, delivery=False):
    release = _release(readiness=readiness, delivery=delivery)
    name = release.review
    require(dest.name == name, f"검토 파일명은 {name}입니다.")
    require((len(payload), digest(payload)) == release.pins[name],
            "검토가 끝난 구성 ZIP과 재생성한 내용이 다릅니다.")
    if check:
        require(offline.local(dest, len(payload)) == payload, "검토 ZIP과 재생성한 내용이 다릅니다.")
    else:
        with offline._new(dest).open("xb") as stream:
            stream.write(payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("opening", "offline", "evidence", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--readiness", action="store_true", help="R10.49.22 수업 준비 평가판 검토")
    versions.add_argument("--delivery", action="store_true", help="R10.49.23 학생용 파일 배포 평가판 검토")
    args = parser.parse_args(argv)
    options = dict(readiness=args.readiness, delivery=args.delivery)
    try:
        report, texts, extra = collect(args.opening, args.offline, args.evidence, **options)
        payload = bundle(report, texts, extra)
        publish(payload, args.output, check=args.check, **options)
    except (OSError, KeyError, ValueError, offline.Stop, BadZipFile, RuntimeError) as exc:
        parser.exit(1, f"기관용 구성 검토 중단 · {exc}\n")
    print(json.dumps(dict(release=report["release"], size=len(payload), sha256=digest(payload),
                          production_approved=False, signed=False, counts=report["counts"]), sort_keys=True))


if __name__ == "__main__":
    main()
