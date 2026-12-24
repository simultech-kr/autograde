"""Build the offline, supplemental IDE 0.5.34 provenance report. No npm install or extraction."""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import zipfile

_path = sys.path[:]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import delivery_ides
    import ide_notice_catalog
    import inspect_submanifests
    import check_legacy_origin
    import check_ms_origin
    import npm_sources as npm
    import npm_origin_view
    import product_manifest_origins as product
    import verify_builtin_origins as builtin
    from verify_builtin_origins import digest, require
finally:
    sys.path[:] = _path

UPSTREAM_NOTICES = json.loads(Path(__file__).with_name("upstream-notices-0.5.34.json").read_bytes())
NOTICES_PIN = "0a04cd09aecc15df75d78c69d36aefc6a3f6b058666fcab9ddc0b112cb423327"
CHECKS = {"legacy": ("boolbase@1.0.0", "format@0.2.2", "tr46@0.0.3", "load-yaml-file@0.2.0"),
          "microsoft": ("@vscode/l10n@0.0.11", "@vscode/l10n@0.0.18",
                        "@microsoft/dev-tunnels-ssh@3.12.22", "@microsoft/dev-tunnels-ssh-tcp@3.12.22")}
CANVAS = "extensions/mermaid-markdown-features/node_modules/@napi-rs/canvas/"
ZIP = "Autograde-IDE-0.5.34-Review.zip"


def scan(path, top, folders, wanted, *, installed_paths=None):
    """Digest installed files under selected package roots. Nested dependencies own their files."""
    files = {folder: {} for folder in folders}
    texts = {}
    total = 0

    def visit(name, size, regular, open_entry):
        nonlocal total
        if not name.startswith(top):
            return
        key = name[len(top):]
        if installed_paths is not None and regular:
            require(npm.safe_path(key) and key not in installed_paths, "설치본의 상대 경로가 중복되거나 잘못되었습니다.")
            installed_paths.add(key)
        folder, _, tail = key.rpartition("/")
        while folder and folder + "/" not in files:
            parent, _, part = folder.rpartition("/")
            if part == "node_modules" and not key.startswith(tuple(product.PRODUCT_ROOTS)):
                folder = ""
                break
            folder, tail = parent, part + "/" + tail
        if not folder and key not in wanted:
            return
        total += size
        require(regular and npm.safe_path(key) and 0 <= size <= 128 << 20
                and total <= 1 << 30, "설치 경로 또는 크기 오류")
        with open_entry() as stream:
            if key in wanted:
                require(key not in texts and 0 < size <= 1 << 20, "설치 원문 파일 구성 오류")
                content = stream.read()
                require(len(content) == size, "설치 파일이 잘렸습니다.")
                texts[key] = content
                pin = digest(content)
            else:
                hasher = sha256()
                copied = 0
                while chunk := stream.read(256 << 10):
                    hasher.update(chunk)
                    copied += len(chunk)
                require(copied == size, "설치 파일이 잘렸습니다.")
                pin = hasher.hexdigest()
        if folder:
            group = files[folder + "/"]
            require(tail not in group, "설치 파일 중복")
            group[tail] = pin

    if path.name.endswith(".tar.gz"):
        with gzip.open(path, "rb") as raw, tarfile.open(fileobj=raw, mode="r|", bufsize=1 << 20) as tar:
            for i, item in enumerate(tar):
                require(i < 150000 and item.offset_data + item.size < 5 << 30, "TAR 크기 초과")
                if not item.isdir():
                    visit(item.name, item.size, item.isfile() and not item.issparse(),
                          lambda: tar.extractfile(item))
    else:
        with zipfile.ZipFile(path) as archive:
            require(len(archive.infolist()) <= 150000, "ZIP 크기 초과")
            for info in archive.infolist():
                if not info.is_dir():
                    ok = (stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                          and info.orig_filename == info.filename)
                    visit(info.orig_filename, info.file_size, ok, lambda: archive.open(info))
    require(texts.keys() == wanted and all("package.json" in group for group in files.values()),
            "설치본에서 대조할 파일을 찾지 못했습니다.")
    return files, texts


MSAL = "@azure/msal-node-runtime@0.20.1"
MSAL_RECIPE = "46d3374257603d26e29d49a7109897ea20faf9e000dca32da2ce0ef628f49cd8"
MSAL_BINARIES = {
    "macos-native": {
        "dist/macos/arm64/libmsalruntime.dylib": "199205f181f827fb48db5ae7daf451623082a6f8e0a559fa9a538eb31d228a39",
        "dist/macos/arm64/msal-node-runtime.node": "417682aa85c5a14767c4aa8fbd3d5e4429359d4132986aead70f831056dc52e3",
    },
    "linux-native": {
        "dist/linux/x64/libmsalruntime.so": "80e1bb2399e22b827a1e878e59dfd30e8f389085dbdc2f070d1216b830c369ae",
        "dist/linux/x64/msal-node-runtime.node": "1e2348eaf27fad5bd600a2c6167b1fd07820492e8fdb4ca90934b973dbc9ae50",
    },
}


def compare(installed, original, *, source=None, platform=None):
    # Model only the reviewed install copies, without executing copyBinaries.js.
    copies = {}
    if (source and source.get("owner") == MSAL and source.get("source_path") == "package.json"
            and source.get("source_sha256") == npm.PACKAGE_PINS[MSAL]
            and original.get("copyBinaries.js") == installed.get("copyBinaries.js") == MSAL_RECIPE):
        for path, pin in MSAL_BINARIES.get(platform, {}).items():
            if original.get(path) == pin:
                copies["dist/" + path.rsplit("/", 1)[1]] = path
    files = {}
    counts = dict(installed=len(installed), matched=0, missing=0, changed=0, not_checked=0)
    for name, value in sorted(installed.items()):
        copied = name not in original and name in copies
        expected = original.get(copies[name] if copied else name)
        state = "missing" if expected is None else "matched" if value == expected else "changed"
        counts[state] += 1
        files[name] = dict(sha256=value, source_sha256=expected, state=state)
        if copied:
            files[name].update(source_path=copies[name], recipe_path="copyBinaries.js", recipe_sha256=MSAL_RECIPE)
    return dict(counts, files=files, differences=[k for k in files if files[k]["state"] != "matched"])


def notice(row, files, kind, path, data):
    require(data.decode("utf-8").strip() and b"\0" not in data, "고지문 형식 오류")
    pin = digest(data)
    file = f"notices/{pin}.txt"
    files[file] = data
    item = dict(kind=kind, path=path, file=file, sha256=pin)
    if item not in row["notices"]:
        row["notices"].append(item)


def npm_notes(row, texts, notices, licenses, canvas, upstream):
    nested = row["kind"] == "nested"
    for name in sorted(npm.NOTICE_FILES.intersection(texts)):
        notice(row, notices, "parent" if nested else "source", row["owner"] + "/" + name, texts[name])
    if nested:
        return
    if row["owner"] == "format@0.2.2":
        # Preserve the two different original date ranges. No dynamic license site.
        for filename, start, end in (("Readme.md", b"License\n=======", None),
                                     ("format.js", b"// Copyright 2010", b"\n\n")):
            raw = texts[filename]
            require(row["files"][filename]["state"] == "matched" and raw.count(start) == 1,
                    "format 원본의 고지 구간이 변경되었습니다.")
            excerpt = raw[raw.index(start):]
            if end:
                require(end in excerpt, "format 소스 고지 끝을 확인하세요.")
                excerpt = excerpt[:excerpt.index(end) + 1]
            require(b"Copyright" in excerpt and b"sjs.mit-license.org" in excerpt and len(excerpt) < 256,
                    "format 저작권 문구를 확인하세요.")
            notice(row, notices, "excerpt", row["owner"] + "/" + filename, excerpt)
    for name, raw in texts.items():
        if name.lower() == "readme.md" and row["files"].get(name, {}).get("state") == "matched":
            section = npm.readme_section(raw)
            if section:
                notice(row, notices, "readme", row["owner"] + "/" + name + " · License", section)
    if row["name"].startswith("@napi-rs/canvas-"):
        require(row["version"] == json.loads(canvas["package.json"])["version"], "canvas 버전 불일치")
        notice(row, notices, "sibling", CANVAS + "LICENSE", canvas["LICENSE"])
    for entry in licenses:
        if entry.get("name") != row["name"]:
            continue
        for field in ("fullLicenseText", "licenseDetail", "prependLicenseText"):
            if entry.get(field):
                data = ("\n".join(entry[field]) + "\n").encode()
                notice(row, notices, "cglicenses", f"cglicenses.json · {row['name']} · {field}", data)
    if row["owner"] in upstream:
        content, crosscheck = upstream[row["owner"]]
        notice(row, notices, "repository", UPSTREAM_NOTICES[row["owner"]]["url"], content)
        if crosscheck:
            row["repository_check"] = crosscheck


def repository_evidence(owner, pin, cache, fetch, packages):
    """Compare selected npm files with the exact Git revision carrying the candidate."""
    require(UPSTREAM_NOTICES.get(owner) == pin and
            digest(encode(UPSTREAM_NOTICES)) == NOTICES_PIN, "검토한 패키지별 고지 경로 또는 검사값이 다릅니다.")
    content = npm.cached(cache, pin["sha256"], pin["url"], fetch)
    family = next((k for k, names in CHECKS.items() if owner in names), None)
    if not family:
        return content, None
    base = pin["url"].rsplit("/", 1)[0]
    commit = base.rsplit("/", 1)[1]
    sources = {}

    def reference(relative, expected):
        require(npm.safe_path(relative), "원본 대조 경로가 올바르지 않습니다.")
        url = base + "/" + relative
        raw = npm.cached(cache, expected, url, fetch, source_check=True)
        sources[relative] = {"url": url, "sha256": digest(raw)}
        return raw

    hashes, _, metadata = packages[owner]
    check = (check_ms_origin if family == "microsoft" else check_legacy_origin).verify(
        owner, commit, hashes, metadata, reference)
    require(check.get("basis") and sources, "저장소 대조 결과가 비어 있습니다.")
    return content, dict(check, reference_files=sources, commit=commit)


def location(row, prefix):
    ref = row["ref"]
    if "manifest" not in row:
        require(ref in {"autograde-ide", "autograde-extension"}, "제품 식별자 오류")
        return ref
    require(ref == "package:" + row["manifest"] and row["manifest"].startswith(prefix),
            "검토 대상 경로 오류")
    return row["manifest"][len(prefix):]


def platform_report(directory, platform, summary, key, rows, sources, upstream, notices, mac_rebuild=None):
    filename, top, prefix = builtin.PACKAGES[key]
    blobs, licenses, locations, packages = sources
    manifests = {k for k in rows if k.endswith("/package.json")}
    subpaths = {path: path.removeprefix(prefix) for path in platform["manifest_files_without_name_or_version"]}
    require(all(p.startswith(prefix) for p in subpaths), "설치본 하위 매니페스트의 위치를 확인하세요.")
    folders = ({p.removesuffix("package.json") for p in manifests if p in locations}
               | {npm.MOCK} | product.PRODUCT_ROOTS)
    wanted = manifests | {CANVAS + "package.json", CANVAS + "LICENSE"} | set(subpaths.values())
    path = (mac_rebuild if mac_rebuild and filename == builtin.MAC else directory) / filename
    builtin._pinned(path, summary["archive_sha256"], 1 << 30)
    regular = set()
    files, texts = scan(path, top + prefix, folders, wanted, installed_paths=regular)
    builtin._pinned(path, summary["archive_sha256"], 1 << 30)
    products = product.product_evidence(directory, {k: texts[k] for k in (product.PROFILE_REF, product.EXT_REF)},
                                        installed=files, platform=key)
    canvas = {k: texts[CANVAS + k] for k in ("package.json", "LICENSE")}
    require(digest(canvas["LICENSE"]) == platform["notice_sha256"][prefix + CANVAS + "LICENSE"]
            and json.loads(canvas["package.json"])["name"] == "@napi-rs/canvas", "관련 원문 검사값 불일치")
    extra = []
    for manifest, meta in sorted(rows.items()):
        row = {k: meta.get(k) for k in ("name", "ref", "version", "declarations", "manifest_sha256")}
        row.update(notices=[], owner_declaration="")
        if manifest in manifests:
            require(digest(texts[manifest]) == row["manifest_sha256"], "설치 매니페스트 검사값 불일치")
        if manifest in products:
            row.update(products[manifest])
        elif manifest == npm.MOCK + "package.json":
            original = {k[len(npm.MOCK):]: digest(v) for k, v in blobs.items() if k.startswith(npm.MOCK)}
            row.update(compare(files[npm.MOCK], original), kind="mock", owner="Code-OSS · " + npm.MOCK)
            require(row["matched"] == 2 and not row["differences"], "모의 모듈 원본 불일치")
            notice(row, notices, "repository", "Code-OSS · LICENSE.txt", blobs["LICENSE.txt"])
        else:
            source = locations[manifest]
            hashes, notes, package = packages[source["owner"]]
            relative = source["source_path"]
            parent = relative.removesuffix("package.json")
            installed = files[manifest.removesuffix("package.json")]
            row.update(source, kind="nested" if parent else "npm")
            if parent:
                row["owner_declaration"] = package.get("license", "")
            row.update(compare(installed, {k[len(parent):]: v for k, v in hashes.items() if k.startswith(parent)},
                               source=source, platform=key))
            require(row["files"]["package.json"]["state"] == "matched",
                    "설치된 package.json과 npm 원본이 다릅니다. " + manifest)
            npm_notes(row, notes, notices, licenses, canvas, upstream)
        extra.append(row)
    require(len(extra) == summary["outside_selection"]
            and sorted(row["ref"] for row in extra) == summary["outside_refs"], "추가 검토 누락")
    subs = inspect_submanifests.classify(platform, {p: texts[key] for p, key in subpaths.items()},
                                        installed_paths={prefix + p for p in regular})
    return dict(summary, additional=extra, submanifests=subs)


def inspect(source, directory, cache, fetch=False, mac_rebuild=None):
    base, roots = builtin.inspect(source, directory, mac_rebuild=mac_rebuild)
    raw = ((mac_rebuild or directory) / builtin.REVIEW).read_bytes()
    require(digest(raw) == base["review_sha256"], "검토 자료 검사값 오류")
    platforms = json.loads(raw)["platforms"]
    rows = {}
    for key, info in base["platforms"].items():
        rows[key] = {location(row, info["manifest_prefix"]): row for row in platforms[key]["components"]
                     if row["ref"] in info["outside_refs"]}
    paths = set().union(*rows.values())
    blobs, locks, licenses = npm.git_inputs(source, paths)
    blobs.update(roots)
    locations = {m: npm.resolve(m, locks) for m in sorted(paths) if "node_modules/" in m}
    packages = {}
    records = {}
    for loc in locations.values():
        owner = loc["owner"]
        identity = (loc["url"], loc["source_sha256"], loc["integrity"])
        if owner in packages:
            require(records[owner] == identity, "잠금 파일의 원본 정보가 다릅니다.")
            continue
        data = npm.cached(cache, loc["source_sha256"], loc["url"], fetch)
        packages[owner] = npm.unpack(data, loc)
        records[owner] = identity
    require(packages.keys() == npm.PACKAGE_PINS.keys() and UPSTREAM_NOTICES.keys() <= packages.keys(),
            "원본 대조 대상 수가 다릅니다.")
    require(set().union(*CHECKS.values()) <= UPSTREAM_NOTICES.keys(), "고지 원본 대조가 누락되었습니다.")
    upstream = {k: repository_evidence(k, pin, cache, fetch, packages) for k, pin in UPSTREAM_NOTICES.items()}
    report = dict(schema="autograde.ide-supplemental-origin.v1", ide_version=base["ide_version"],
                  upstream_commit=builtin.UPSTREAM, git_inputs_sha256=npm.GIT_SET,
                  review_sha256=base["review_sha256"], package_count=len(packages),
                  scope="selected_package_roots_and_first_party_profile_and_extension_payload",
                  license_review_complete=False, deployment_ready=False, platforms={})
    notices = {}
    for key, info in base["platforms"].items():
        report["platforms"][key] = platform_report(
            directory, platforms[key], info, key, rows[key], (blobs, licenses, locations, packages),
            upstream, notices, mac_rebuild)
    return report, base, roots, notices


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def write_bundle(output, files):
    require(not os.path.lexists(output), "결과 폴더가 이미 존재합니다.")
    sums = "".join(digest(files[n]) + "  " + n + "\n" for n in sorted(files))
    payload = dict(files, SHA256SUMS=sums.encode())
    output.mkdir(mode=0o700)
    (output / "notices").mkdir(mode=0o700)
    with zipfile.ZipFile(output / ZIP, "x") as archive:
        for name, data in sorted(payload.items()):
            require(npm.safe_path(name) and re.fullmatch(r"[a-zA-Z0-9_.\-]+(?:/[a-zA-Z0-9_.\-]+)*", name)
                    and name != ZIP, "출력 경로 오류")
            (output / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (output / name).open("xb") as handle:
                handle.write(data)
            entry = zipfile.ZipInfo(name, (2026, 12, 16, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(output / ZIP) as archive:
        require(set(archive.namelist()) == payload.keys() and all(archive.read(k) == v for k, v in payload.items()),
                "결과 압축 파일 검증 실패")
    return digest((output / ZIP).read_bytes())


def build(source, directory, cache, output, fetch=False, mac_rebuild=None, full_catalog=False):
    require(not os.path.lexists(output), "검토 자료를 저장할 새 폴더를 지정하세요.")
    report, base, roots, files = inspect(source, directory, cache, fetch, mac_rebuild)
    files.update({"report.json": encode(report), "index.html": npm_origin_view.render(report),
                  "builtin.json": encode(base), "builtin.html": builtin.render(base, roots)})
    if full_catalog:
        pins = dict(builtin.IDE_PINS)
        if mac_rebuild:
            pins.update(builtin.REBUILD)
        summary, evidence = delivery_ides.inspect_ides(directory, report["ide_version"], pins, mac_rebuild=mac_rebuild)
        require(files.keys().isdisjoint(evidence), "중복된 검토 파일입니다.")
        files.update(evidence)
        catalog = ide_notice_catalog.collect(report, base, summary, files)
        files["catalog.json"] = encode(catalog)
        files["origins.html"] = files.pop("index.html")
        files["index.html"] = ide_notice_catalog.render(catalog)
    pin = write_bundle(output, files)
    return dict(archive_sha256=pin, report_sha256=digest(files["report.json"]),
                package_count=report["package_count"], deployment_ready=False,
                reviewed={k: len(v["additional"]) for k, v in report["platforms"].items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "ide-dir", "cache", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="캐시에 없는 고정된 원본만 HTTPS로 다운로드")
    parser.add_argument("--mac-rebuild", type=Path, help="경로 제거 후 재빌드한 Mac ZIP과 검토 자료 폴더")
    parser.add_argument("--full-catalog", action="store_true", help="전체 설치 구성 목록과 고지 파일 및 원본 대조 포함")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.ide_dir, args.cache, args.output, args.fetch,
                               args.mac_rebuild, args.full_catalog)))
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError, zipfile.BadZipFile,
            subprocess.SubprocessError) as exc:
        parser.exit(1, f"출처 대조 중단 ({type(exc).__name__}) {exc}\n")
