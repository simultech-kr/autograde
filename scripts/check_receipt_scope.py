"""Reconstruct six .62 Compacts as data and bound the review work to observed evidence."""
from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import check_ide_supply_delta as delta
from scripts import check_receipt_update as changes
from scripts.build_cohort_receiving import _write
from scripts.build_compact_portal import encode, sums
from scripts.institution_packages import digest, require
from scripts.portal_components import cyclonedx as cdx, evidence as ev
from scripts.portal_update import receipt_install as release
from scripts.qa_files import _cli_path

OLD = release.previous
SOURCES = "Autograde-Sources-" + OLD.VERSION
SOURCE_PIN = "f7fada014c3ee57206bbda101064c7f587158d744dc874220e66ce3e7b40f2fc"
INDEX_PIN = "981c4068e963757a1ff46d094be79e73b6cbbeab74967dcc2fff4ae5a72b4ac6"
HELPER = "Autograde-Replacement-" + release.VERSION
TOOLS = {"Autograde-Setup.pyz": release.SETUP_PIN, "Autograde-Operate.pyz": release.OPERATIONS_PIN}


def _inventory(z):
    pins = {name: digest(z.read(name)) for name in z.namelist()}
    require(len(pins) == len(z.namelist()), "중복 파일입니다.")
    return pins


def _expected(index):
    require(index["release"] == OLD.VERSION and len(index["packages"]) == 96, "참조 목록이 다릅니다.")
    cases = {}
    for entry in index["cases"]:
        item = {k: entry[k] for k in ("id", "title", "version", "topic", "archive_scope", "targets",
                                      "archive_sha256", "update", "remaining")}
        prior = entry["sha256"]
        require(prior == entry["basis"]["sha256"], "기준 지문 불일치")
        current = prior
        if item["id"] == ev.SERVER:
            require(prior == OLD.WHEEL and prior != release.WHEEL, "이전 자체 서버가 다릅니다.")
            current = release.WHEEL
        item.update(basis=dict(entry["basis"], sha256=current), previous_sha256=prior,
                    evidence_changed=current != prior)
        cases[item["id"]] = item
    require(len(cases) == len(index["cases"]) == 43 and ev.SERVER in cases, "항목 수가 다릅니다.")
    return cases


def _review(previous, current, items, key):
    expected = {k for k, v in items.items() if key in v["targets"]}
    require(previous["release"] == OLD.VERSION and current["profile"] == key, "잘못된 검토표입니다.")
    rows = {r["id"]: r for r in current["rows"]}
    require(rows.keys() == expected and len(rows) == len(current["rows"]), "대상별 항목이 다릅니다.")
    adjusted = []
    for r in previous["rows"]:
        require(r["sha256"] == items[r["id"]]["previous_sha256"], "이전 근거 지문이 다릅니다.")
        adjusted.append(dict(r, sha256=items[r["id"]]["basis"]["sha256"]))
    require(dict(previous, release=release.VERSION, rows=adjusted) == current, "검토 항목이 변경됐습니다.")
    return rows


def _compact(media, source, index, cases, helper, name, setup, old_pin, new_pin, server, inputs):
    ed, target = setup["edition"], setup["target"]
    key = ed + "/" + target
    folder = "Autograde-Server-" + OLD.VERSION
    outer = f"{folder}-{ed}-{target}.zip"
    require(name == f"Autograde-Compact-{ed}-{target}.zip" and setup["outer"] == outer
            and OLD.DELIVERIES[outer] == setup["outer_pin"] and old_pin == setup["input"]
            and new_pin == setup["output"], "재구성 대상을 확인하세요.")
    with ZipFile(BytesIO(delta._pinned(media / folder / outer, OLD.DELIVERIES[outer], 160 << 20, inputs))) as z:
        raw = z.read(name)
        require(digest(raw) == old_pin, "기준 Compact가 다릅니다.")
    with ZipFile(BytesIO(raw)) as old:
        packages = old.read("packages.zip")
        old_manifest = json.loads(old.read("manifest.json"))
        old_review = json.loads(old.read("review.json"))
        old_text = old.read("NOTICES.txt")
        require(digest(old.read("server.tar.gz")) == OLD.ARCHIVES[ed], "기준 서버가 다릅니다.")
    del raw
    raw = b"".join((helper.read(name + ".0"), packages, helper.read(name + ".1"), server, helper.read(name + ".2")))
    require(digest(raw) == new_pin, "재구성한 Compact 지문이 다릅니다.")
    with ZipFile(BytesIO(raw)) as z:
        manifest = json.loads(z.read("manifest.json"))
        require(manifest["production_approved"] is False and manifest["packages"] == old_manifest["packages"]
                and manifest["files"]["packages.zip"] == dict(size=len(packages), sha256=digest(packages))
                and z.read("packages.zip") == packages and z.read("server.tar.gz") == server,
                "서버 또는 패키지 구성이 다릅니다.")
        expected = {p["sha256"]: p for p in index["packages"] if key in p["targets"]}
        require({p["sha256"] for p in manifest["packages"]} == expected.keys()
                and all(all(expected[p["sha256"]][k] == v for k, v in p.items()) for p in manifest["packages"]),
                "기준 패키지와 다릅니다.")
        inventory = delta._packages(packages, manifest)
        review, text = json.loads(z.read("review.json")), z.read("NOTICES.txt")
        rows = _review(old_review, review, cases, key)
        require(old_text.replace(OLD.VERSION.encode(), release.VERSION.encode(), 1) == text, "고지문 변경")
        files = _inventory(z)
    assembly = cdx.Assembly(source, key, rows)
    assembly.compact(name, raw, ed)
    require(len(assembly.notices) == review["notice_count"], "고지문 수량 불일치")
    for path in assembly.notices:
        body = source.texts[path]
        require(path == f"notices/{digest(body)}.txt" and (path + "\n").encode() + body in text, "고지문 불일치")
    for ident in rows:
        require(assembly.evidence[ident] == cases[ident]["basis"], "검토 근거 불일치")
        pin = cases[ident]["archive_sha256"]
        require(pin is None or pin in expected, "근거를 포함하는 패키지가 다릅니다.")
    return key, dict(file=name, previous_sha256=old_pin, sha256=new_pin, members=files, packages=inventory,
                     cases=sorted(rows), notices=len(assembly.notices), entries=len(assembly.entries)), rows


def _update(media, inputs):
    old, new = OLD.UPDATE, release.UPDATE
    servers, deltas = {}, {}
    with ZipFile(BytesIO(delta._pinned(media / Path(old).stem / old, OLD.DELIVERIES[old], 32 << 20, inputs))) as a, \
            ZipFile(BytesIO(delta._pinned(media / Path(new).stem / new, release.DELIVERIES[new], 32 << 20, inputs))) as b:
        before, after = _inventory(a), _inventory(b)
        for ed in delta.EDITIONS:
            path = f"server/{ed}.tar.gz"
            require(before[path] == OLD.ARCHIVES[ed] and after[path] == release.ARCHIVES[ed], "서버 지문 불일치")
            servers[ed] = b.read(path)
            x, locks, extra = delta._program(a.read(path), OLD, ed)
            y, new_locks, new_extra = delta._program(servers[ed], release, ed)
            changes._changes(x, y, changes.SERVER | {delta.own.INFO + "RECORD"})
            changes._changes(extra, new_extra, {"source/" + k for k in changes.WEB} | {"source/docs/operations/asgi-portal.md"})
            require(locks == new_locks, "의존성 잠금 또는 내장 코드 변경")
            deltas[ed] = dict(wheel=delta._changes(x, y), other=delta._changes(extra, new_extra), unchanged=locks)
    return servers, dict(members=after, delta=delta._changes(before, after), server_changes=deltas)


def collect(media):
    media = _cli_path(media)
    require(media.resolve(strict=True) == media and media.is_dir(), "원본의 실제 경로가 필요합니다.")
    inputs = {}
    raw = delta._pinned(media / SOURCES / (SOURCES + ".zip"), SOURCE_PIN, 64 << 20, inputs)
    with ZipFile(BytesIO(raw)) as z:
        data = z.read("index.json")
        require(digest(data) == INDEX_PIN, "기준표가 다릅니다.")
        index = json.loads(data)
    del raw
    cases = _expected(index)
    delta._pinned(media / (ev.BOARD + "-corrected") / (ev.BOARD + ".zip"), ev.PIN, 8 << 20, inputs)
    # Evidence loads only the historical board. Bind its empty inspection caches to the new payload.
    source = ev.Evidence(media, 61)
    require(not source.server_files and not source.cache, "이전 검사 결과가 남아 있습니다.")
    source.number, source.release = 62, release
    old, new = [delta._index(spec, inputs) for spec in (OLD, release)]
    servers, update = _update(media, inputs)
    raw = delta._pinned(media / HELPER / (HELPER + ".zip"), release.REPLACEMENT_ZIP_PIN, 16 << 20, inputs)
    with ZipFile(BytesIO(raw)) as z:
        helper = dict(members=_inventory(z), separate_review_required=True)
        tool = z.read("Autograde-Replacement.pyz")
        require(digest(tool) == release.REPLACEMENT_PIN, "재구성 도구 지문 불일치")
    profiles, rows = {}, {}
    with ZipFile(BytesIO(tool)) as z:
        spec = json.loads(z.read("index.json"))
        require(spec["release"] == release.VERSION and spec["tools"] == TOOLS and spec["update"] == release.UPDATE
                and spec["update_pin"] == release.DELIVERIES[release.UPDATE]
                and spec["kits"].keys() == new.keys() - {"START.html"}, "재구성 명세 불일치")
        helper["program"] = _inventory(z)
        helper["tools"] = {}
        for name, pin in TOOLS.items():
            require(helper["program"][name] == pin, "설치·운영 도구 지문 불일치")
            with ZipFile(BytesIO(z.read(name))) as program:
                helper["tools"][name] = _inventory(program)
        for name, setup in sorted(spec["kits"].items()):
            key, result, group = _compact(media, source, index, cases, z, name, setup, old[name], new[name],
                                          servers[setup["edition"]], inputs)
            profiles[key] = result
            rows.update(group)
    require(rows.keys() == cases.keys() and len(profiles) == 6 and len(source.cache) == 96, "전체 범위 불일치")
    assembly = cdx.Assembly(source, "update", rows)
    for ed, server in servers.items():
        assembly.server(f"server/{ed}.tar.gz", server, ed, update=True)
    ids = assembly.entries.keys() & rows.keys()
    require(ids == {k for k, v in cases.items() if v["update"]} and len(ids) == 8 and all(
        assembly.evidence[ed + "/" + k] == cases[k]["basis"] for ed in servers for k in ids), "갱신 범위 불일치")
    update["cases"] = sorted(ids)
    require(all(delta._stamp(p.lstat()) == s for p, s in inputs.items()), "검사 중 원본이 바뀌었습니다.")
    return dict(schema="autograde.receipt-scope.v1", release=release.VERSION, previous=OLD.VERSION,
                baseline=dict(server_media=OLD.DELIVERIES, sources=SOURCE_PIN, index=INDEX_PIN, board=ev.PIN),
                issued={**release.DELIVERIES, HELPER + ".zip": release.REPLACEMENT_ZIP_PIN},
                update=update, replacement=helper, reconstructed=profiles, unique_packages=len(source.cache),
                cases=cases, topics=dict(Counter(v["topic"] for v in cases.values())),
                scopes=dict(Counter(v["archive_scope"] for v in cases.values())), review_decisions_inherited=0,
                full_sbom=False, license_review_complete=False, signed=False, redistribution_approved=False,
                production_approved=False)


def files(report):
    lines = ["# R10.49.62 검토 근거 대조표", "", "재구성본 6종에서 확인한 검토 대상입니다. "
             "갱신 열은 갱신 ZIP의 두 서버에서 근거를 찾았는지 나타냅니다. 도구와 설치 스크립트는 별도 검토 대상입니다.",
             "", "| 항목 | 구성 요소 | 버전 | 갱신 | 기종 수 | 이전 근거와 비교 | 확인할 내용 |",
             "|---|---|---|---|---:|---|---|"]
    for key, item in sorted(report["cases"].items()):
        cells = (key, item["title"], item["version"] or "미확인", "포함" if item["update"] else "해당 없음",
                 str(len(item["targets"])), "변경" if item["evidence_changed"] else "동일", item["remaining"])
        lines.append("| " + " | ".join(s.replace("|", "&#124;").replace("\n", " ") for s in cells) + " |")
    out = {"summary.json": encode(report), "review.md": ("\n".join(lines) + "\n").encode()}
    out["SHA256SUMS"] = sums({k: digest(v) for k, v in out.items()})
    return out


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args(argv)
    try:
        require(not args.output.resolve().is_relative_to(args.media.resolve()), "출력은 원본 밖에 두세요.")
        _write(args.output, files(collect(args.media)), check=args.check)
    except (ValueError, OSError, KeyError, RuntimeError, BadZipFile):
        cli.exit(1, "검사 중단 · 기준표, 갱신본, 재구성 도구와 출력 위치를 확인하세요.\n")
    print("R10.49.62 · 재구성 6종 · 검토 대상 43건 중 갱신 서버 8건 · 승인 판정 없음")


if __name__ == "__main__":
    os.umask(0o077)
    main()
