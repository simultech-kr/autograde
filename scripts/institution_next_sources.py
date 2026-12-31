"""Offline evidence for the npm Next.js 16.4.6 compiled tree used by both editions.

Run with Python 3.12 -ISB and --trial, --dependencies and --output. The Mac
trial supplies authenticated source receipts and texts, not installed versions.
The dependency ZIP supplies the actual cross-platform Next.js npm tarball.
Neither package is imported, executed or unpacked on disk.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import BadZipFile, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from scripts import collect_mac_trial_extra as extra, collect_mac_trial_fontbuild as font
    from scripts import collect_mac_trial_rsc as react, mac_trial_sources as origins
    from scripts import mac_trial_supplement as supplemental, mac_trial_versions as versions
finally:
    sys.path.pop(0)

NAME = "Autograde-Next-Origins.zip"
PIN = "4a20ebcff70223c813ebbce7ed397485463dd1bbe5447d06e5393fa236b82afd"
TRIAL = "ec7493b291a7e38a54078812371485ee128234c09498dbb9d097cf8846b3b09f"
DEPENDENCIES = "9d1b427581b3ae79dd65729a079fb3100d98964880855cb6f3c6468b9a85a728"
TARBALL = "npm/next/next-16.4.6.tgz"
PROOFS = (react, extra, font)
PARTIAL = {
    "client-only": "배포 파일 세 개가 일치합니다. MIT 표기만 있고 별도 원문은 확인하지 못했습니다.",
    "server-only": "배포 파일 세 개가 일치합니다. MIT 표기만 있고 별도 원문은 확인하지 못했습니다.",
    "unistore": "README의 저작자와 MIT 링크만 확인했습니다. 고지 전문은 추가 확인이 필요합니다.",
    "string-hash": "README에 저작자 선언과 CC0 참조만 있습니다. 별도 고지 전문으로 처리하지 않았습니다.",
    "@next/font": "상위 Next.js 저장소 고지는 참고용입니다. 내장 fontkit 2.0.2는 README의 MIT 표기만 확인했습니다.",
}


def _require(ok):
    if not ok:
        raise ValueError("Next.js 16.4.6 모듈의 출처, 재현 자료와 원문을 확인하세요.")


def _read(path, pin, limit):
    _require(path.is_file() and path.resolve() == path.absolute() and 0 < path.stat().st_size <= limit)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) <= limit and origins.digest(data) == pin)
    return data


def _compiled(tgz):
    _require("sha512-" + b64encode(sha512(tgz).digest()).decode() == versions.SRI)
    tree = {}
    with tarfile.open(fileobj=BytesIO(tgz), mode="r|gz") as bundle:
        for item in bundle:
            key = item.name.partition("/")[2]
            if item.isdir() or not key.startswith("dist/compiled/") or key.endswith(".map"):
                continue
            name = key.removeprefix("dist/compiled/")
            _require(item.isfile() and not item.issparse() and name not in tree and 0 <= item.size < 3 << 20)
            tree[name] = origins.digest(bundle.extractfile(item).read())
    versions.verify_tree(tree)
    return tree


def _texts(receipt, tree, read):
    _require(origins.digest(receipt) == origins.PIN)
    doc = json.loads(receipt)
    records = doc["records"]
    names = records.keys() - {"Codicon", "fontkit"}
    prefixes = tuple(name + "/" for name in names)
    subset = {k: v for k, v in tree.items() if k.startswith(prefixes)}
    _require(len(names) == 16 and len(subset) == 119 and origins.digest(origins.encode(subset)) == supplemental.TREE)
    for name in origins.MARKERS:
        sub = {k[len(name)+1:]: v for k, v in subset.items() if k.startswith(name + "/")}
        _require(origins.matches_marker(name, sub))
    result = {}
    for name in sorted(names):
        record = records[name]
        detail = dict(version="", note=PARTIAL.get(name, record["note"]), texts={})
        result[name] = detail
        if name in PARTIAL:
            continue
        if name == "babel-packages":
            _require(record["scope"] == "bundle" and len(record["files"]) == 17)
            detail["note"] = ("생성된 번들에 단일 배포 버전이 없습니다. 직접 입력한 17개 패키지의 고지만 "
                              "확인했습니다. 하위 의존성과 적용 범위는 별도 검토가 필요합니다.")
        else:
            _require(record["scope"] == "direct" and len(record["files"]) == 1)
        for key in record["files"]:
            raw = read(key)
            _require(origins.digest(raw) == doc["hashes"][key] and raw.decode().strip() and b"\0" not in raw)
            if name in origins.README:
                # These four README sections contain the full license, unlike
                # the short declarations and links deliberately excluded above.
                _require(all(part in raw for part in (b"Copyright", b"Permission is hereby granted", b"THE SOFTWARE.")))
                detail["note"] += " 원본 README의 License 절 전문입니다."
            detail["texts"]["next-sources/" + key] = raw
    _require(sum(len(value["texts"]) for value in result.values()) == 27)
    return result


def _versions(result, tree, read):
    versions.verify_tree(tree)
    references = versions.read_receipt()
    names = set()
    for collector in PROOFS:
        raw = read(collector.RECEIPT.name)
        _require(origins.digest(raw) == collector.PIN)
        receipt = json.loads(raw)
        rows = []
        for directory in receipt["modules"]:
            ref = references[directory]
            row = dict(group="next", source=versions.BASE + directory + "/package.json",
                       name=ref["name"], version="")
            _require(ref["kind"] in {"unresolved", "reference"} and directory not in versions.LABELS)
            versions.apply(row, ref, directory, tree, None)
            rows.append(row)
        # Offline, read-only checks. This replays the three existing file-level
        # comparisons, including Next-specific patches to React Server DOM.
        collector.apply(rows, tree, receipt)
        for row in rows:
            name = row["name"]
            _require(name not in names and row["version"])
            names.add(name)
            note = f'재현한 출력 파일 {row["version_proof"]["files"]}개와 일치했습니다.'
            if collector is react:
                note += " Next.js 패치를 적용한 버전입니다."
            if name == "lru-cache":
                note += " 동일한 출력은 확인했으나 원래 빌드에서 직접 지정한 이력은 미확인입니다."
            if name == "ci-info":
                note += f" Git 커밋 {extra.CI_REV[:12]}의 버전입니다."
            item = result.setdefault(name, dict(texts={}, note="", version=""))
            item.update(version=row["version"], note=(item["note"] + " " + note).strip())
    _require(len(names) == 10)


def _parse(files):
    tree = json.loads(files.pop("tree.json"))
    versions.verify_tree(tree)
    result = _texts(files.pop(origins.RECEIPT), tree, files.pop)
    _versions(result, tree, files.pop)
    _require(len(result) == 25 and not files)
    return result


def collect(source: Path) -> dict[str, dict]:
    """The caller independently verifies the Next.js SRI and all 1,112 compiled files."""
    try:
        raw = _read(source, PIN, 1 << 20)
        with ZipFile(BytesIO(raw)) as archive:
            _require(len(archive.infolist()) == len(set(archive.namelist())) == 32)
            _require(sum(item.file_size for item in archive.infolist()) <= 1 << 20)
            return _parse({item.filename: archive.read(item) for item in archive.infolist()})
    except (BadZipFile, OSError, KeyError, TypeError, RuntimeError) as exc:
        raise ValueError("Next.js 보충 자료를 확인하세요.") from exc


def _pack(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(files.items()):
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            archive.writestr(item, data)
    return stream.getvalue()


def build(trial: Path, dependencies: Path, output: Path) -> str:
    """Rebuild a deterministic evidence ZIP without network or package execution."""
    with ZipFile(BytesIO(_read(dependencies.resolve(), DEPENDENCIES, 128 << 20))) as archive:
        tree = _compiled(archive.read(TARBALL))
    with ZipFile(BytesIO(_read(trial.resolve(), TRIAL, 144 << 20))) as archive:
        checked = origins.verify(lambda key: archive.read(supplemental.PREFIX + key))
    receipt = checked[origins.RECEIPT]
    records = _texts(receipt, tree, checked.__getitem__)
    files = {origins.RECEIPT: receipt, "tree.json": origins.encode(tree)}
    for collector in PROOFS:
        files[collector.RECEIPT.name] = origins.encode(collector.read_receipt()) + b"\n"
    for item in records.values():
        files.update({path.removeprefix("next-sources/"): text for path, text in item["texts"].items()})
    _parse(dict(files))
    payload = _pack(files)
    _require(origins.digest(payload) == PIN and output.absolute() == output.resolve())
    with output.open("xb") as stream:
        stream.write(payload)
    return PIN


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("trial", "dependencies", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    print(build(**vars(parser.parse_args())))
