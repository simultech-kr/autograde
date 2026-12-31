"""Recheck the string-hash and unistore declarations offline.

Only --collect-inputs contacts fixed upstream sources. The five output files
contain text, never npm code. In particular the historical MIT text must not
be presented as an original unistore 3.4.1 release notice.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from scripts import institution_evidence_pins as pins
    from scripts import institution_next_sources as compiled
    from scripts import prepare_offline_classroom as files
    from scripts.mac_trial_sources import digest
finally:
    sys.path.pop(0)


NEXT_SHA = "954cc114e2e4f57464f6d2f6640ec9b7a8e493ad4373c692b2d37d135da2806a"
RELEASE = "c266d1fb93b7c585d1a9110f4da35af0991a624c"
REMOVAL = "b32e6bb117afa3bd2869ac0b39459a73ddea4978"
PARENT = "d6c3830bbb300c051f20309345c647a97144aaca"
REGISTRY = "https://registry.npmjs.org/"
API = "https://api.github.com/repos/developit/unistore/"
RAW = "https://raw.githubusercontent.com/developit/unistore/"
CC = "https://creativecommons.org/publicdomain/zero/1.0/legalcode.txt"
HISTORICAL = RAW + PARENT + "/LICENSE"
OLD_NPM = REGISTRY + "unistore/-/unistore-3.0.3.tgz"
OLD_PIN = "3da28e909667bf589bb5d6e71b316c045c4f541e8b0e9465e385fd70ff0623d1"
VERSIONS = {"string-hash": ("1.1.3", "CC0-1.0"), "unistore": ("3.4.1", "MIT")}
PINS = {
    "cc0-1.0.txt": "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499",
    "unistore-historical-license.txt": "df88246bd228fce9d1e476692e8ea2c3309101070652f9ad57fff8fb566e6790",
}
HISTORY = {
    "release": "unistore@3.4.1", "registry": REGISTRY + "unistore/3.4.1", "gitHead": RELEASE,
    "readme": RAW + RELEASE + "/README.md",
    "readme_sha256": "9e24224113e53a805fe76ed8084e13697a070061191f627c2053c0ea67f5c364",
    "removed_file": "LICENSE", "removal": API + "commits/" + REMOVAL, "parent": PARENT,
    "comparison": API + "compare/" + REMOVAL + "..." + RELEASE + "?per_page=1",
    "ahead_by": 88, "behind_by": 0, "historical_license": HISTORICAL,
    "historical_npm": OLD_NPM, "historical_npm_sha256": OLD_PIN,
    "historical_license_sha256": PINS["unistore-historical-license.txt"],
    "release_license_text_verified": False,
}


def _check(ok):
    if not ok:
        raise ValueError("Next.js 내장 모듈의 배포본, 원문 또는 이력 근거가 일치하지 않습니다.")


def _read(path, pin, limit=128 << 10):
    try:
        data = files.local(path, limit)
    except (files.Stop, OSError, RuntimeError) as exc:
        raise ValueError(f"검토용 원본 파일을 확인하세요. {path.name}") from exc
    _check(digest(data) == pin)
    return data


def _receipts(review):
    data = _read(review / "sources" / compiled.NAME, compiled.PIN, 1 << 20)
    with ZipFile(BytesIO(data)) as archive:
        return json.loads(archive.read("origins.json")), json.loads(archive.read("tree.json"))


def _source_name(name):
    return f"{name}-{VERSIONS[name][0]}.txt"


def _history_bytes():
    return (json.dumps(HISTORY, indent=2, sort_keys=True) + "\n").encode()


def _fetch(url):
    # No redirects, client settings or untrusted URLs from local manifests.
    return subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--max-filesize", "300000",
                           "--connect-timeout", "6", "--max-time", "25", url],
                          check=True, timeout=30, capture_output=True).stdout


def _verified(url, pin):
    data = _fetch(url)
    _check(digest(data) == pin)
    return data


def _verify_history(license_text, npm, readme):
    # Retain only the fields relevant to the removal. No account profiles.
    meta = json.loads(_fetch(HISTORY["registry"]))
    _check(meta["gitHead"] == RELEASE and meta["dist"]["integrity"] ==
           "sha512-" + b64encode(sha512(npm).digest()).decode())
    _check(_verified(HISTORY["readme"], HISTORY["readme_sha256"]) == readme)
    removal = json.loads(_fetch(HISTORY["removal"]))
    _check(removal["sha"] == REMOVAL and [p["sha"] for p in removal["parents"]] == [PARENT])
    change, = removal["files"]
    _check(change["filename"] == "LICENSE" and change["status"] == "removed")
    deleted = change["patch"].splitlines()[1:]
    _check(all(line.startswith("-") for line in deleted)
           and "".join(line[1:] + "\n" for line in deleted).encode() == license_text)
    diff = json.loads(_fetch(HISTORY["comparison"]))
    _check(diff["base_commit"]["sha"] == diff["merge_base_commit"]["sha"] == REMOVAL
           and diff["status"] == "ahead" and diff["ahead_by"] == HISTORY["ahead_by"]
           and diff["behind_by"] == HISTORY["behind_by"])
    with tarfile.open(fileobj=BytesIO(_verified(OLD_NPM, OLD_PIN)), mode="r:gz") as old:
        _check(old.extractfile("package/LICENSE").read() == license_text)


def collect_inputs(review, output):
    """Explicit network step. All npm tarballs are pinned before reading members."""
    dest = files._new(output)
    origins, _ = _receipts(review)
    texts = {"cc0-1.0.txt": _verified(CC, PINS["cc0-1.0.txt"]),
             "unistore-historical-license.txt": _verified(HISTORICAL, PINS["unistore-historical-license.txt"])}
    for name, (version, declared) in VERSIONS.items():
        source = origins["records"][name]["sources"][0]
        url = f"{REGISTRY}{name}/-/{name}-{version}.tgz"
        _check(source["url"] == url)
        data = _verified(url, source["sha256"])
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
            meta = json.load(archive.extractfile("package/package.json"))
            _check((meta["name"], meta["version"], meta["license"]) == (name, version, declared))
            readme = archive.extractfile("package/README.md").read()
        member = _source_name(name)
        excerpt = compiled.origins._excerpt(name, readme)
        _check(digest(excerpt) == origins["hashes"][member])
        texts[member] = excerpt
        if name == "unistore":
            _verify_history(texts["unistore-historical-license.txt"], data, readme)
            texts["history.json"] = _history_bytes()
    dest.mkdir(mode=0o700)
    for key, data in texts.items():
        with (dest / key).open("xb") as stream:
            stream.write(data)


def _tree(report, offline):
    # Each reviewed delivery must contain the exact same pinned Next tarball.
    tree = None
    for path, pin in report["dependency_archives"].items():
        raw = _read(offline / path, pin, 160 << 20)
        with ZipFile(BytesIO(raw)) as archive:
            package = archive.read(compiled.TARBALL)
        _check(digest(package) == NEXT_SHA)
        if tree is None:
            tree = compiled._compiled(package)
        del raw, package
    _check(len(report["dependency_archives"]) == 4)
    return tree


def collect(review: Path, offline: Path, source: Path, *, release=pins.DEFAULT) -> tuple[list[dict], dict[str, bytes]]:
    report = json.loads(_read(review / "report.json", pins.report_pin(release), 2 << 20))
    origins, expected = _receipts(review)
    tree = _tree(report, offline)
    _check(tree == expected and report["release"] == release)
    documents = {**PINS, "history.json": digest(_history_bytes())}
    result = []
    for name, (version, declared) in VERSIONS.items():
        row, = (r for r in report["components"] if r["group"] == "npm-nested" and r["name"] == name)
        _check(row["parent_sha256"] == NEXT_SHA and row["evidence"] == tree[name + "/package.json"]
               and row["version"] == version and row["declared"] == declared)
        member = _source_name(name)
        documents[member] = origins["hashes"][member]
        registry = origins["records"][name]["sources"][0]
        item = dict(evidence=row["evidence"], declaration=member, package=registry["url"],
                    package_sha256=registry["sha256"], compiled_files={k: v for k, v in tree.items()
                    if k.startswith(name + "/")}, parent_sha256=NEXT_SHA)
        if name == "string-hash":
            item.update(summary="1.1.3 README의 저작자 선언과 명시된 CC0 1.0 주소에 대응하는 Creative Commons 공식 전문을 대조했습니다.",
                        remaining="공식 참조문과 배포본의 선언을 함께 제시하고 적용 범위를 검토하세요.",
                        reference="cc0-1.0.txt", reference_url=CC, role="linked-reference")
        else:
            item.update(summary="3.4.1 README는 Jason Miller와 MIT 링크를 표기합니다. 3.0.3의 LICENSE와 같은 파일이 3.4.1보다 88개 커밋 앞서 삭제됐습니다.",
                        remaining="이전 원문은 이력 확인용입니다. 3.4.1에 적용할 정확한 고지 원문을 저작자에게 확인하세요.",
                        reference="unistore-historical-license.txt", reference_url=HISTORICAL,
                        role="historical-only", history="history.json")
        result.append(item)
    return result, {k: _read(source / k, pin) for k, pin in documents.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--collect-inputs", type=Path, required=True, help="신규 저장 경로. 외부 원본에 접속합니다.")
    args = parser.parse_args()
    collect_inputs(args.review, args.collect_inputs)
