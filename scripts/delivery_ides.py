"""Bind an offline IDE notice handoff to independent pins and the classroom review.

Only trusted packaging rules are imported. No supplied program is run and no
member name is used as a destination, even for the Chromium HTML document.
"""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import stat
import tarfile
import zipfile
import zlib

_spec = importlib.util.spec_from_file_location(
    "ide_recipe", Path(__file__).resolve().parent / "ide/package-linux-python-demo.py")
recipe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(recipe)
ROOT = "notices/ides/"
REVIEW = "ide-notice-review.json"
MAC = "Autograde IDE.app.zip"
DIGEST = re.compile("[0-9a-f]{64}")
# Same extra candidates as ide/python-license-review.py. Do not let a worksheet
# turn arbitrary package files into redistributable notices.
EXTRA = re.compile(r"[a-z0-9_.+-]+_(?:licen[cs]es?|copying|copyright|notice|thirdpartynotices)"
                   r"(?:\.(?:md|txt|html?))?", re.I | re.ASCII)


class InvalidDelivery(ValueError):
    """Report only known diagnostics, never a path or a value from a package."""


def _require(ok, message):
    if not ok:
        raise InvalidDelivery(message)


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "duplicate JSON key in IDE evidence")
    return result


def _parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                      parse_constant=lambda _: _require(False, "nonfinite number in IDE evidence"))


def _label(value):
    _require(isinstance(value, str) and 0 < len(value) <= 1024 and value.isprintable(), "invalid IDE label")
    return value


def _relative(name):
    _require(not {"", ".", ".."}.intersection(_label(name).split("/")) and ":" not in name and "\\" not in name,
             "invalid IDE member path")
    return name


def _pinned(path, pin, maximum):
    _require(DIGEST.fullmatch(pin) and path.is_file() and 0 < path.stat().st_size <= maximum
             and path.absolute() == path.resolve(strict=True), "invalid IDE artifact")
    with path.open("rb") as stream:
        _require(hashlib.file_digest(stream, "sha256").hexdigest() == pin, "IDE artifact SHA-256 mismatch")


def _members(path, top, wanted):
    """Read only notice candidates and specified metadata, with bounded total size."""
    result = {}
    total = 0

    def visit(name, size, regular, read):
        nonlocal total
        if not name.startswith(top):
            return
        key = _relative(name[len(top):])
        if key not in wanted and not recipe.is_notice(key):
            return
        total += size
        _require(regular and key not in result and 0 < size <= wanted.get(key, recipe.MAX_NOTICE)
                 and total <= 160 << 20, "invalid IDE notice layout")
        raw = read()
        _require(size == len(raw) and b"\0" not in raw, "invalid IDE notice content")
        result[key] = raw

    if path.name.endswith(".tar.gz"):
        with gzip.open(path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|", bufsize=1 << 20) as archive:
            for count, item in enumerate(archive):
                _require(count < 150_000 and item.offset_data + item.size < 5 << 30, "oversized Linux package")
                if not item.isdir():
                    visit(item.name, item.size, item.isfile(), lambda: archive.extractfile(item).read())
    else:
        with zipfile.ZipFile(path) as archive:
            _require(len(archive.infolist()) <= 150_000, "oversized IDE ZIP")
            for item in archive.infolist():
                if not item.is_dir():
                    kind = stat.S_IFMT(item.external_attr >> 16)
                    regular = (item.orig_filename == item.filename and kind in (0, stat.S_IFREG)
                               and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED))
                    visit(item.orig_filename, item.file_size, regular, lambda: archive.read(item))
    _require(wanted.keys() <= result.keys(), "missing IDE evidence")
    return result


def _put_notices(files, evidence):
    index = {}
    for key, raw in files.items():
        name = ROOT + "text/" + hashlib.sha256(raw).hexdigest() + ".txt"
        evidence.setdefault(name, raw)
        index[key] = name
    return index


def _check_rows(platform, report, sbom, notices, lines):
    """Count installation paths, retaining the original declaration and legacy hints."""
    source = {item["bom-ref"]: item for item in sbom["components"]}
    _require(len(source) == len(sbom["components"]), "duplicate IDE component")
    priority = {"NOASSERTION": [], "UNLICENSED": []}
    missing, without = [], []
    lines.extend(("", platform))
    for row in report["components"]:
        ref = _label(row["ref"])
        item = source.pop(ref)
        labels = [e["license"].get("id", e["license"].get("name")) for e in item.get("licenses", [])]
        _require((_label(row["name"]), _label(row["version"]), row["declarations"]) ==
                 (item["name"], item["version"], labels), "IDE component mismatch")
        paths = row["notice_paths"]
        _require(set(paths) <= notices.keys(), "unresolved IDE notice path")
        if not paths:
            without.append(ref)
        if not labels:
            missing.append(ref)
        for label in priority:
            if label in labels:
                priority[label].append(ref)
        if not labels or priority.keys() & set(labels):
            lines.extend(("", f"{row['name']} {row['version']} · {', '.join(map(_label, labels)) or '선언 없음'}",
                          "  " + ref))
            if row.get("legacy_license_types"):
                lines.append("  구형 선언 필드  " + ", ".join(map(_label, row["legacy_license_types"])))
            lines.extend("  " + notices[path] for path in paths)
            if not paths:
                lines.append("  연결된 고지 후보 없음")
    manual = report["manual_review"]
    _require(not source and all(sorted(values) == sorted(report["priority"][key]) for key, values in priority.items())
             and sorted(missing) == sorted(manual["missing_declarations"])
             and sorted(without) == sorted(manual["without_notice_paths"]), "IDE review count mismatch")
    return {"components": len(sbom["components"]), "notice_count": len(notices),
            "noassertion": len(priority["NOASSERTION"]), "unlicensed": len(priority["UNLICENSED"]),
            "missing_declarations": len(missing), "without_notice_paths": len(without)}


def _inspect(directory, version, pins, mac_rebuild=None):
    _require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "invalid IDE extension version")
    linux = f"Autograde-IDE-{version}-linux-x64"
    archives = {"macos-native": MAC, "linux-native": f"linux-{version}/{linux}.tar.gz"}
    vsix = f"autograde-vscode-{version}.vsix"
    names = {*archives.values(), vsix, REVIEW}
    _require(names == pins.keys(), "four independent IDE pins required")
    # An updated Mac app and its two-platform review must always travel as a
    # pair. Use the original Linux and VSIX inputs, without copying either.
    paths = {n: ((mac_rebuild if mac_rebuild is not None and n in (MAC, REVIEW) else directory) / n)
             for n in names}
    limits = {REVIEW: 16 << 20, vsix: 64 << 20, **dict.fromkeys(archives.values(), 2 << 30)}
    for name, limit in limits.items():
        _pinned(paths[name], pins[name], limit)

    raw = paths[REVIEW].read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == pins[REVIEW], "IDE review changed")
    review = _parse(raw)
    _require(review["schema"] == "autograde.classroom-package-review.v1" and review["extension"] == version
             and review["vsix_sha256"] == pins[vsix] and review["platforms"].keys() == archives.keys()
             and review["license_review_complete"] is False and review["deployment_ready"] is False,
             "IDE review identity mismatch")
    extension = "extension/"
    runtime = extension + recipe.LOCAL_PYTHON + "runtime.json"
    data = _members(paths[vsix], "", {extension + "package.json": 256 << 10, runtime: 256 << 10})
    pkg = _parse(data.pop(extension + "package.json"))
    python = _parse(data.pop(runtime))
    _require(pkg["publisher"] == "autograde" and pkg["name"] == "autograde-vscode" and pkg["version"] == version
             and python["version"] == review["python"] and re.fullmatch(r"3\.\d+\.\d+", review["python"])
             and python["wasi"] == "preview1", "unexpected VSIX or Python runtime")
    evidence = {ROOT + REVIEW: raw}
    index = {"vsix": _put_notices(data, evidence)}
    platforms = {}
    lines = ["IDE 라이선스 우선 검토 목록", "선언 없음, NOASSERTION 및 UNLICENSED 항목을 설치 경로별로 표시합니다.",
             "고지 후보와 구형 선언은 검토 근거입니다. 이용 조건 및 재배포 가능 여부는 별도 검토가 필요합니다."]
    for key, name in archives.items():
        mac = key == "macos-native"
        top = "Autograde IDE.app/" if mac else linux + "/"
        prefix = "Contents/Resources/" if mac else ""
        report = review["platforms"][key]
        primary, extra = report["notice_sha256"], report["supplemental_notice_sha256"]
        _require(report["archive_sha256"] == pins[name] and not primary.keys() & extra.keys()
                 and all(EXTRA.fullmatch(n.rsplit("/", 1)[-1]) for n in extra)
                 and {prefix + n for n in recipe.required_notices(mac)} <= primary.keys(), "IDE notice set mismatch")
        sbom_name = prefix + recipe.SBOM
        wanted = {sbom_name: 8 << 20, **{_relative(n): 2 << 20 for n in extra}}
        records = _members(paths[name], top, wanted)
        sbom_raw = records.pop(sbom_name)
        sbom = _parse(sbom_raw)
        _require(hashlib.sha256(sbom_raw).hexdigest() == report["sbom_sha256"]
                 and recipe.notice_records(sbom) == primary, "IDE inventory mismatch")
        _require({n: hashlib.sha256(b).hexdigest() for n, b in records.items()} == primary | extra,
                 "IDE notice SHA-256 mismatch")
        start = prefix + recipe.PREFIX
        versions = {c["bom-ref"]: c["version"] for c in sbom["components"]}
        _require(versions["autograde-extension"] == version and
                 versions["runtime:" + start + recipe.LOCAL_PYTHON + "runtime.json"] == review["python"],
                 "embedded IDE runtime version mismatch")
        _require({extension + n[len(start):]: b for n, b in records.items() if n.startswith(start)} == data,
                 "embedded IDE notices differ from VSIX")
        index[key] = _put_notices(records, evidence)
        summary = _check_rows(key, report, sbom, index[key], lines)
        inventory = review["inventory"][key]
        _require(inventory["sbom_sha256"] == report["sbom_sha256"] and inventory["license_review_complete"] is False
                 and inventory["components"] == summary["components"] and inventory["notice_files_verified"] == len(primary)
                 and inventory["declarations_needing_review"] == {
                     "NOASSERTION": summary["noassertion"], "UNLICENSED": summary["unlicensed"]},
                 "IDE inventory summary mismatch")
        summary["sbom_path"] = ROOT + key + ".cdx.json"
        evidence[summary["sbom_path"]] = sbom_raw
        platforms[key] = summary

    # A lab operator may replace a large package while the other platform is being read.
    for name, limit in limits.items():
        _pinned(paths[name], pins[name], limit)
    evidence[ROOT + "index.json"] = (json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    evidence[ROOT + "priority.txt"] = ("\n".join(lines) + "\n").encode()
    return {"artifacts": [{"path": n, "sha256": pins[n]} for n in sorted(names)], "extension": version,
            "python": review["python"], "platforms": platforms, "vsix_notices": len(index["vsix"]),
            "unique_notices": len({p for paths in index.values() for p in paths.values()}),
            "review_path": ROOT + REVIEW, "index_path": ROOT + "index.json", "priority_path": ROOT + "priority.txt",
            "license_review_complete": False, "deployment_ready": False}, evidence


def inspect_ides(directory: Path, version: str, pins: dict[str, str], *,
                 mac_rebuild: Path | None = None) -> tuple[dict, dict[str, bytes]]:
    """Verify two IDE distributions, one VSIX and the exact corresponding review."""
    try:
        return _inspect(directory, version, pins, mac_rebuild)
    except InvalidDelivery:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, OSError, EOFError, RecursionError,
            RuntimeError, tarfile.TarError, zipfile.BadZipFile, zlib.error) as exc:
        raise InvalidDelivery("invalid IDE evidence") from exc


# Independent Mac application identities. R10.18 retains the R10.16 build.
# Neither the IDE nor its companion checksum is a source of trust.
CLASS_MAC_PIN = "180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096"
CLASS_SBOM_PIN = "d0c5d49ef831862ab2772cda7dd0e8fc0936b100ec9cb97ff5dad6fe77617c68"
CLASS_MAC_PIN_037 = "8b78a91cad94e66306e0d20e08d3149f80a28619cbd78747e71206deb46d289b"
CLASS_SBOM_PIN_037 = "58eb0527399361faf5857aa05a9a49cbc8c61689789fcdc38c3a0f65e1c7d243"
CLASS_MAC_PIN_038 = "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07"
CLASS_SBOM_PIN_038 = "fbb53275c6fc1c11428c9bc650a461ea65bec748bc7423791d83c9d46555dfbe"
CLASS_PLATFORM = "macos-native"
CLASS_PREFIX = "Contents/Resources/"


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def _mac_file_pins(path, hashes):
    """Never put binaries or user-supplied filenames into the evidence ZIP."""
    top = "Autograde IDE.app/"
    required = {top + _relative(key): pin for key, pin in hashes.items()}
    total = 0
    with zipfile.ZipFile(path) as archive:
        _require(len(archive.infolist()) <= 150_000, "invalid Mac package size")
        for item in archive.infolist():
            if item.filename not in required:
                continue
            expected = required[item.filename]
            total += item.file_size
            _require(expected and item.filename == item.orig_filename and not item.is_dir()
                     and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                     and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                     and 0 <= item.file_size <= 64 << 20 and total <= 256 << 20,
                     "invalid Mac supporting file")
            with archive.open(item) as stream:
                _require(hashlib.file_digest(stream, "sha256").hexdigest() == expected,
                         "Mac supporting file mismatch")
            required[item.filename] = None
    _require(not any(required.values()), "missing Mac supporting file")


def _mac_manifest_evidence(sbom, components, upstream):
    """R10.20 must not silently downgrade to a worksheet with no legacy fields.

    The worksheet already compares each package's ordered labels with its actual
    package.json. Bind the format itself, review state and Code-OSS source here.
    """
    def values(record, key):
        return [p["value"] for p in record.get("properties", []) if p["name"] == "autograde:" + key]

    _require(values(sbom["metadata"], "legacy-license-format") == ["npm-types-v1"],
             "Mac legacy license format mismatch")
    _require(values(components["code-oss"], "upstream-commit") == [upstream]
             and re.fullmatch("[0-9a-f]{40}", upstream), "Mac Code-OSS upstream mismatch")
    for ref, item in components.items():
        if ref.startswith("package:"):
            _require(values(item, "license-reviewed") == ["false"], "Mac package review flag mismatch")
        else:
            _require(not values(item, "legacy-license"), "unexpected Mac legacy license evidence")


def _inspect_instructor_mac(ide_zip, catalog, *, release):
    if release == "R10.18":
        mac_pin, sbom_pin, extension = CLASS_MAC_PIN, CLASS_SBOM_PIN, "0.5.36"
    elif release == "R10.19":
        mac_pin, sbom_pin, extension = CLASS_MAC_PIN_037, CLASS_SBOM_PIN_037, "0.5.37"
    elif release == "R10.20":
        mac_pin, sbom_pin, extension = CLASS_MAC_PIN_038, CLASS_SBOM_PIN_038, "0.5.38"
    else:
        raise InvalidDelivery("unknown Mac instructor IDE release")
    from delivery_ide_sources import mac_sources, PREFIX as source_prefix
    _pinned(ide_zip, mac_pin, 700 << 20)
    spec = importlib.util.spec_from_file_location(
        "mac_worksheet", Path(__file__).resolve().parent / "ide/python-license-review.py")
    worksheet = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worksheet)
    report = worksheet.worksheet(ide_zip, mac_pin, {
        "sbom_sha256": sbom_pin,
        "declarations_needing_review": {"NOASSERTION": 8, "UNLICENSED": 3}}, mac=True)
    ext = CLASS_PREFIX + recipe.PREFIX
    python = ext + recipe.LOCAL_PYTHON
    sbom_name = CLASS_PREFIX + recipe.SBOM
    bundle_name = CLASS_PREFIX + "autograde/bundle.json"
    primary = report["notice_sha256"]
    _require(not report["supplemental_notice_sha256"]
             and {CLASS_PREFIX + n for n in recipe.required_notices(True)} <= primary.keys(),
             "Mac notice set mismatch")
    records = _members(ide_zip, "Autograde IDE.app/", {
        sbom_name: 8 << 20, bundle_name: 256 << 10, ext + "package.json": 256 << 10,
        python + "runtime.json": 256 << 10})
    sbom_raw = records.pop(sbom_name)
    sbom = _parse(sbom_raw)
    bundle = _parse(records.pop(bundle_name))
    package = _parse(records.pop(ext + "package.json"))
    runtime = _parse(records.pop(python + "runtime.json"))
    _require(hashlib.sha256(sbom_raw).hexdigest() == sbom_pin
             and recipe.notice_records(sbom) == primary
             and {n: hashlib.sha256(data).hexdigest() for n, data in records.items()} == primary,
             "Mac notice SHA-256 mismatch")
    components = {c["bom-ref"]: c for c in sbom["components"]}
    runtime_entry = components["runtime:" + python + "runtime.json"]
    _require(bundle["extensionVersion"] == package["version"] == components["autograde-extension"]["version"]
             == extension and bundle["arch"] == "arm64" and package["publisher"] == "autograde"
             and package["name"] == "autograde-vscode" and bundle["version"] == components["code-oss"]["version"]
             and bundle["nodeVersion"] == components["node-runtime"]["version"]
             and runtime["version"] == runtime_entry["version"] == "3.12.12"
             and runtime["wasi"] == "preview1" and runtime_entry["hashes"] == [
                 {"alg": "SHA-256", "content": runtime["files"]["python.wasm"]}],
             "Mac IDE or runtime identity mismatch")
    if release == "R10.20":
        _mac_manifest_evidence(sbom, components, bundle["upstreamCommit"])
    evidence = {ROOT + CLASS_PLATFORM + ".cdx.json": sbom_raw}
    index = _put_notices(records, evidence)
    lines = ["Mac 교수자 시연판 · IDE 검토 우선순위", "공급자의 선언 및 원문 대조는 배포 승인을 의미하지 않습니다."]
    summary = _check_rows(CLASS_PLATFORM, report, sbom, index, lines)
    summary.update(sbom_path=ROOT + CLASS_PLATFORM + ".cdx.json", archive_sha256=mac_pin)
    rows, origins, hashes = mac_sources(catalog, report, bundle["upstreamCommit"], index, evidence,
                                        extension=extension)
    for key, value in runtime["files"].items():
        _require(hashes.setdefault(python + _relative(key), value) == value, "conflicting Python runtime pin")
    _mac_file_pins(ide_zip, hashes)
    _pinned(ide_zip, mac_pin, 700 << 20)
    paths = dict(review_path=ROOT + REVIEW, index_path=ROOT + "index.json",
                 priority_path=ROOT + "priority.txt", catalog_path=source_prefix + "catalog.json",
                 origins_path=source_prefix + "origins.json")
    flags = dict(license_review_complete=False, deployment_ready=False, approved_for_production=False)
    summary.update(supplemental_files=sum(len(a["files"]) for a in origins["supplemental"].values()),
                   runtime_files=len(runtime["files"]), submanifests=len(origins["submanifests"]),
                   counts={kind: sum(row["kind"] == kind for row in rows)
                           for kind in ("own", "included", "supplemental", "builtin")})
    evidence[paths["review_path"]] = _json_bytes(dict(
        schema="autograde.instructor-mac-worksheet.v1", platforms={CLASS_PLATFORM: report},
        extension=package["version"], python=runtime["version"], **flags))
    evidence[paths["index_path"]] = _json_bytes({CLASS_PLATFORM: index})
    evidence[paths["priority_path"]] = ("\n".join(lines) + "\n").encode()
    evidence[paths["catalog_path"]] = _json_bytes(dict(
        schema="autograde.instructor-mac-catalog.v1", archive_sha256=mac_pin,
        rows=rows, orphans=origins["orphans"], **flags))
    evidence[paths["origins_path"]] = _json_bytes(origins)
    unique = {hashlib.sha256(v).digest() for n, v in evidence.items() if "/text/" in n}
    return dict(artifacts=[{"path": MAC, "sha256": mac_pin}], extension=package["version"],
                python=runtime["version"], platforms={CLASS_PLATFORM: summary}, unique_notices=len(unique),
                orphans=origins["orphans"], **flags, **paths), evidence


def inspect_instructor_mac(ide_zip: Path, catalog: Path, *, release: str = "R10.18") -> tuple[dict, dict[str, bytes]]:
    """Select trusted pins by the requested handoff, never by the archive contents."""
    try:
        return _inspect_instructor_mac(ide_zip, catalog, release=release)
    except InvalidDelivery:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, OSError, EOFError, RecursionError,
            RuntimeError, zipfile.BadZipFile, zlib.error) as exc:
        raise InvalidDelivery("invalid Mac instructor IDE evidence") from exc
