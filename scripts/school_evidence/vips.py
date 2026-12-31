"""Offline source-level supplements for the three sharp-libvips artifacts.

Hashes of the original npm artifacts, native libraries and upstream archives must
match before linking older build evidence to the current installation profiles.
Only read regular members in memory. Never run the upstream recipe or binaries.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile

from scripts import deadlines_match as review
from scripts.portal_provenance import image_packages as image
from scripts.qa_files import _read, _require

CACHE = review.ROOT / "build/provenance56/image/cache"
REPORT = review.ROOT / "docs/testing/assets/provenance56/image/report.json"
REPORT_PIN = "7ba5c0bb1cb2c746c26d2474b347969d7096f5f95f5e752c727fbb87b6d73d7f"
LOCK = Path(image.__file__).with_suffix("") / "sources.json"
ERROR = "libvips 구성품의 기종, 원본 소스와 고지 지문을 확인하세요."
NESTED = re.compile(r"(?:copy(?:ing|right)|licen[cs]e|notice|patents?|legals?|terms)(?:[._-].*)?", re.I)
# The root-level license documents explicitly refer to these additional files.
REFERENCES = {
    "freetype": {"docs/FTL.TXT", "docs/GPLv2.TXT", "src/bdf/README", "src/pcf/README"},
    "jpeg": {"README.ijg"},
}
SCOPE = {
    "proxy-libintl": "제작 명세에서 macOS와 musl에만 선택합니다. Ubuntu의 GNU libc는 이 조건에 해당하지 않습니다.",
    "nsgif-release": "NetSurf 1.0.0 비교본입니다. libvips에 포함된 소스와 헤더 4개, COPYING이 일치합니다. "
                     "별도 바이너리 버전은 확인되지 않았습니다.",
    "vips": "libvips 원본에 포함된 libnsgif의 COPYING도 확인했습니다. 외부 패치와 실제 빌드 설정을 검토하세요.",
}


def _pinned(path, pin, limit):
    data = _read(path, limit)
    _require(sha256(data).hexdigest() == pin, ERROR)
    return data


def _source(key, data, row, texts):
    """Retain paths relative to the source root and distinguish nested candidates."""
    gifs = {}
    if key == "vips":
        gifs = {"libvips/foreign/libnsgif/" + name: name for name in image.GIF}
    elif key == "nsgif-release":
        gifs = {path: name for name, path in image.GIF.items()}
    expected = row["notice_candidates"]
    refs = REFERENCES.get(key, set())
    found, matched = {}, {}
    with tarfile.open(fileobj=BytesIO(data)) as archive:
        for item in archive:
            if not item.isfile():
                continue
            path = item.name.partition("/")[2]
            kind = ("source" if path in expected else "reference" if path in refs
                    else "nested" if NESTED.fullmatch(path.rsplit("/", 1)[-1]) else None)
            if not kind and path not in gifs:
                continue
            _require(not item.issparse() and 0 < item.size <= 1 << 20
                     and not {"", ".", ".."}.intersection(item.name.split("/"))
                     and "\\" not in path and path not in found, ERROR)
            body = archive.extractfile(item).read()
            pin = sha256(body).hexdigest()
            if path in gifs:
                _require(gifs[path] not in matched, ERROR)
                matched[gifs[path]] = pin
            if kind:
                _require(len(body) == item.size and body.decode().strip() and b"\0" not in body
                         and expected.get(path, pin) == pin and texts.setdefault(pin, body) == body, ERROR)
                found[path] = dict(path=path, sha256=pin, kind=kind)
    _require(expected and set(expected) | refs <= found.keys() and matched == row["gif_inputs"], ERROR)
    return [found[path] for path in sorted(found)]


def _targets(inventory, current, report):
    """Keep the current binary identities distinct from earlier runtime checks."""
    targets = {}
    _require(set(current) == set(report["bundles"]) == set(image.PLATFORMS), ERROR)
    for target, record in current.items():
        old = report["bundles"][target]
        core = record["package"]
        _require(old["sha256"][core] == record["sha256"] and old["binary_sha256"] == record["native_sha256"], ERROR)
        for name, pin in old["sha256"].items():
            _require(inventory["packages"][pin]["name"] == name and all(
                pin in inventory["profiles"][ed + "-" + target]["dependencies"]
                for ed in ("standard", "google")), ERROR)
        targets[target] = {k: v for k, v in record.items() if k != "components"}
    return targets


def collect(media: Path, inventory: dict) -> tuple[dict, dict[str, bytes]]:
    """Join the pinned 35 fabrication inputs to both editions without network access."""
    current = review.vips_inventory.collect(media, inventory)
    report = json.loads(_pinned(REPORT, REPORT_PIN, 128 << 10))
    lock = json.loads(_pinned(LOCK, image.LOCK, 32 << 10))
    rows = report["library_sources"]
    _require(report["inputs"] == lock and report["production_approved"] is False
             and set(lock) == set(rows) | set(image.PATCHES.values()) | {"recipe"}, ERROR)
    targets = _targets(inventory, current, report)
    native = current["macos-arm64"]
    components = {entry["name"]: entry for entry in native["components"]}
    _require(len(components) == len(rows) == 29 and all(
        item["components"] == native["components"] and item["source_sha256"] == native["source_sha256"]
        for item in current.values()), ERROR)
    _require(rows["vips"]["gif_inputs"] == rows["nsgif-release"]["gif_inputs"], ERROR)

    def read(key):
        meta = lock[key]
        raw = _pinned(CACHE / key, meta["sha256"], meta["size"])
        _require(len(raw) == meta["size"], ERROR)
        return raw

    versions = _pinned(media / review.vips_inventory.upstream.ARM / "vips/versions.txt",
                       native["source_sha256"], 4096)
    urls = image.resolve(read("recipe"), versions)
    _require({key: link for key, (_, link) in urls.items()} ==
             {key: meta["url"] for key, meta in lock.items() if key not in {"recipe", "nsgif-release"}}, ERROR)
    texts, libraries = {}, []
    for key, row in sorted(rows.items(), key=lambda item: item[1]["notice_name"]):
        name = row["notice_name"]
        entry = components.pop(name)
        _require((entry["version"] or None) == row["declared_version"]
                 and row["line"] == urls.get(key, (None,))[0] and image.PATCHES.get(key) == row["patch"], ERROR)
        patch = row["patch"]
        if patch:
            read(patch)
        notices = _source(key, read(key), row, texts)
        source = dict(lock[key], notices=notices, recipe_line=row["line"])
        scope = SCOPE.get(key, "빌드 명세에 지정된 소스입니다. 설치 바이너리에 포함된 범위는 별도 확인이 필요합니다.")
        libraries.append(dict(name=name, version=row["declared_version"], declaration=entry["declaration"],
                              scope=scope, sources=[source], patch=lock[patch] if patch else None))
    _require(not components and sum(len(r["sources"][0]["notices"]) for r in libraries) == 94, ERROR)
    return dict(release=review.VERSION, targets=targets, libraries=libraries, recipe=lock["recipe"],
                report_sha256=REPORT_PIN, inputs_sha256=image.LOCK, original_build_reproduced=False,
                license_review_complete=False, redistribution_approved=False, production_approved=False), texts
