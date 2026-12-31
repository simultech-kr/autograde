"""Offline source-notice supplement for cryptography 50.0.2.

Only static package records, declared dependencies, and licensing documents
are considered. No signing, binary attribution or license clearance is implied.
Rebuild using --collect-inputs with a populated python_class_native cache.
"""
from __future__ import annotations

import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from scripts import institution_evidence_pins as pins
    from scripts import mac_trial_native_evidence as prior, python_class_native as supplier
    from scripts import prepare_offline_classroom as transfer
    from scripts.institution_packages import EDITIONS, SYSTEMS, MIB, digest
finally:
    sys.path.pop(0)

RECEIPT = "native-sources.json"
PIN = "b9677ea97b1545bfca5a44e7a11c9034c5d6edcc7036753c4d25bb4e6dbba549"
PREFIX = "cryptography-50.0.2.dist-info/licenses/"
PARENT = {f"notices/wheels/cryptography-50.0.2/{i:02}-{name}.txt": PREFIX + name
          for i, name in enumerate(("LICENSE", "LICENSE.APACHE", "LICENSE.BSD"), 1)}
AUTHOR = "notices/native/openssl-4.0.3/AUTHORS.md"
SCOPE = {"required": 33, "excluded": 7, "unspecified": 1}


def _check(ok):
    if not ok:
        raise ValueError("cryptography 50.0.2의 공급자 명세와 소스 배포본 고지를 대조하세요.")


def _read(path, pin, limit=MIB):
    try:
        content = transfer.local(path, limit)
    except (transfer.Stop, OSError, RuntimeError) as exc:
        raise ValueError(f"고지 원본 파일을 확인하세요. {path.name}") from exc
    _check(digest(content) == pin)
    return content


def _wheels(review, offline, *, release=pins.DEFAULT):
    report = json.loads(_read(review / "report.json", pins.report_pin(release), 2 * MIB))
    _check(report["release"] == release)
    matches = [row for row in report["components"] if row["group"] == "python" and row["name"] == "cryptography"]
    _check(len(matches) == 2)
    result = {}
    for system, platform in SYSTEMS.items():
        targets = sorted(f"{edition} · {platform}" for edition in EDITIONS.values())
        item, = (row for row in matches if sorted(row["targets"]) == targets)
        _check(item["version"] == "50.0.2")
        for edition in EDITIONS:
            path = f"{edition}/{system}.zip"
            raw = _read(offline / path, report["dependency_archives"][path], 128 * MIB)
            with ZipFile(BytesIO(raw)) as bundle:
                wheel = bundle.read("wheels/" + item["origin"])
                _check(digest(wheel) == item["evidence"])
            del raw
        result[system] = wheel
    return result


def _projection(row):
    # Omit supplier host paths, email addresses, timestamps and platform properties.
    name, version = row["name"], row["version"]
    license_name = next((item["expression"] for item in row.get("licenses", [])), "")
    kind = "cargo" if row["purl"].startswith("pkg:cargo/") else "generic"
    result = dict(name=name, version=version, declared=license_name, scope=row.get("scope", "unspecified"),
                  ecosystem=kind, sbom=supplier.RUST if kind == "cargo" else supplier.SSL)
    if "hashes" in row:
        entry, = row["hashes"]
        _check(entry["alg"] == "SHA-256")
        result.update(source_sha256=entry["content"])
        if kind == "generic":
            result["source_url"] = row["externalReferences"][0]["url"]
        else:
            result["source_url"] = f"https://static.crates.io/crates/{name}/{name}-{version}.crate"
    return result


def _inventory(wheels):
    mac = wheels["macos-arm64"]
    reference = supplier.components(mac)
    _check(len(reference) == 41 and Counter(row["scope"] for row in reference) == SCOPE)
    _check(reference == [_projection(row) for row in prior._inventory(mac)])
    expected = {(r["name"], r["version"]): r for r in reference}
    _check(len(expected) == len(reference))
    parent, bindings = {}, {}
    for system, raw in sorted(wheels.items()):
        with ZipFile(BytesIO(raw)) as archive:
            texts = {name: archive.read(path) for name, path in PARENT.items()}
            _check(not parent or texts == parent)
            parent = texts
            docs = {path: archive.read(path) for path in (supplier.RUST, supplier.SSL)}
            rust, ssl = json.loads(docs[supplier.RUST]), json.loads(docs[supplier.SSL])
            rows = [rust["metadata"]["component"], *rust["components"], *ssl["components"]]
            _check(len(rows) == len(expected) and {(r["name"], r["version"]): _projection(r) for r in rows} == expected)
            bindings[system] = dict(wheel_sha256=digest(raw), sboms={k: digest(v) for k, v in docs.items()})
    return expected, parent, bindings


def _originals(cache, mac, parent):
    entries, texts = supplier.inspect_native(mac, cache, fetch=False)
    texts.update(parent)
    _check(len(texts) == 64 and prior._pin({k: digest(v) for k, v in texts.items()}) == prior._TEXTS)
    ssl, = (row for row in entries if row["ecosystem"] == "generic")
    _check((ssl["name"], ssl["version"]) == ("openssl", "4.0.3"))
    with tarfile.open(fileobj=BytesIO(supplier._source(ssl, cache, False)), mode="r:gz") as archive:
        item = archive.getmember("openssl-4.0.3/AUTHORS.md")
        _check(item.isfile() and item.size == 1022)
        texts[AUTHOR] = archive.extractfile(item).read()
        _check(digest(texts[AUTHOR]) == prior._AUTHORS_PIN)
    ssl["notices"].append(AUTHOR)
    for entry in entries:
        if "workspace_path" in entry:
            _check(not entry["notices"] and entry["workspace_sha256"] == prior._SOURCE_PIN)
            entry["notices"] = sorted(parent)
        _check(bool(entry["notices"]))
    return entries, texts


def _verify(receipt, expected, parent, bindings):
    _check(receipt["wheel_bindings"] == bindings and receipt["schema"] == "autograde.native-source-notices.v1")
    rows, documents = receipt["components"], receipt["documents"]
    _check(len(rows) == len(expected) and {(row["name"], row["version"]) for row in rows} == expected.keys())
    _check(set(documents) == {file for row in rows for file in row["notices"]} and len(documents) == 65)
    _check(all(documents[path] == digest(data) for path, data in parent.items()))
    _check(prior._pin({k: v for k, v in documents.items() if k != AUTHOR}) == prior._TEXTS)
    _check(documents[AUTHOR] == prior._AUTHORS_PIN)
    for row in rows:
        _check(all(row[key] == value for key, value in expected[(row["name"], row["version"])].items()))
    _check(len({r.get("source_sha256") or r["workspace_sha256"] for r in rows}) == 34)


def collect_inputs(review: Path, offline: Path, cache: Path, output: Path, *, release=pins.DEFAULT):
    dest = transfer._new(output)
    wheels = _wheels(review, offline, release=release)
    expected, parent, bindings = _inventory(wheels)
    entries, texts = _originals(cache, wheels["macos-arm64"], parent)
    docs = {key: digest(data) for key, data in texts.items()}
    receipt = dict(schema="autograde.native-source-notices.v1", components=entries, documents=docs,
                   wheel_bindings=bindings, source_archives=34, scope=SCOPE, redistribution_approved=False)
    _verify(receipt, expected, parent, bindings)
    raw = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    _check(digest(raw) == PIN)
    dest.mkdir(mode=0o700)
    for name, data in {**{docs[key] + ".txt": content for key, content in texts.items()}, RECEIPT: raw}.items():
        with (dest / name).open("xb") as stream:
            stream.write(data)


def collect(review: Path, offline: Path, source: Path, *, release=pins.DEFAULT) -> tuple[list[dict], dict[str, bytes]]:
    """Recheck the four wheel occurrences against a pinned source-review receipt."""
    expected, parent, bindings = _inventory(_wheels(review, offline, release=release))
    raw = _read(source / RECEIPT, PIN)
    receipt = json.loads(raw)
    _verify(receipt, expected, parent, bindings)
    texts = {RECEIPT: raw}
    for pin in sorted(set(receipt["documents"].values())):
        texts[pin + ".txt"] = _read(source / (pin + ".txt"), pin)
    result = []
    for row in bindings.values():
        result.append(dict(evidence=row["wheel_sha256"], files=sorted(texts), receipt=RECEIPT,
                           source_archive_hashes_verified=True, archive_count=34, document_count=65,
                           component_count=41, supplier_scope=SCOPE,
                           summary="공급자 명세 41개 항목을 소스 배포본 34개와 대조하고 Rust·OpenSSL 관련 원문 65건을 연결했습니다.",
                           remaining="공급자 명세의 필수 33건, 제외 7건, 범위 미표기 1건을 구분해 실제 배포 범위와 고지 조건을 검토하세요."))
    return result, texts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("review", "offline", "cache", "collect-inputs"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--release", choices=pins.RELEASES, default=pins.DEFAULT)
    args = parser.parse_args()
    collect_inputs(args.review, args.offline, args.cache, args.collect_inputs, release=args.release)
