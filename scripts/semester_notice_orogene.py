"""Offline evidence for the Orogene component inside the Mac IDE.

The caller supplies the archive and public member readers. None of the
provided code is run, and no files are extracted from the crate.
"""
from __future__ import annotations

import gzip
from hashlib import sha1, sha256
from io import BytesIO
import json
import tarfile
import zlib


VERSION = "0.3.23"
TAG = "v" + VERSION
TAG_ID = "7dbedd156e551a1a7ef558065677dc078703bc86"
COMMIT = "52213c4ace175512f773e27d3f91988cab64f822"
CRATE = f"node-maintainer-{VERSION}.crate"
SUBDIR = "crates/node-maintainer"
API = "https://api.github.com/repos/orogene/orogene/git/"
RAW = f"https://raw.githubusercontent.com/orogene/orogene/{COMMIT}/"
IDE = ("Contents/Resources/editor/app/extensions/typescript-language-features/node_modules/"
       "@vscode/ts-package-manager/node-maintainer/")
SOURCES = {
    "index": "https://index.crates.io/no/de/node-maintainer",
    CRATE: f"https://static.crates.io/crates/node-maintainer/{CRATE}",
    "Apache-2.0.txt": "https://www.apache.org/licenses/LICENSE-2.0.txt",
    TAG: API + "ref/tags/" + TAG,
    "tag.json": API + "tags/" + TAG_ID,
    "tree.json": API + "trees/" + COMMIT + "?recursive=1",
    "LICENSE": RAW + "LICENSE",
    "README.md": RAW + SUBDIR + "/README.md",
    "Cargo.toml": RAW + SUBDIR + "/Cargo.toml",
}
PINS = {
    CRATE: "f4bd9ee531e4bc9b858d9f2e874c0128551e98ca839ea3f4ca8e0c8ebe61385e",
    "Apache-2.0.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    TAG: "bf63ad00fc883f0622d99a090322545369b5411baab610ffad7e2d3b13d3ea3f",
    "tag.json": "e06316bdfc6051426d61199aa449abc0d5672179a8434943b35a59a3b45dc678",
    "tree.json": "e22c51c914ac28560a3be24282994c166fa3b9cde74b95794aedf6062aeddccc",
    "LICENSE": "23edda23d0e6471e41fa922807e06e655a7a3b57752dcd193b150a9cbfeaa770",
    "README.md": "fa225549cb8db73b4df24bd222e6342866fe4ca489824698a2961a19fa8c9513",
    "Cargo.toml": "82c3ca2cd320771f99ee39129e00be3306e4e435f376b8aa10da3b4c438476df",
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(items):
    obj = dict(items)
    _require(len(obj) == len(items), "공개 자료에 중복 항목이 있습니다.")
    return obj


def _registry(raw):
    # The sparse index grows with each new version. Bind just this version to
    # the separately pinned crate and never retain unrelated registry records.
    _require(isinstance(raw, bytes) and 0 < len(raw) <= 2 << 20, "레지스트리 목록 크기를 확인하세요.")
    items = (json.loads(line, object_pairs_hook=_unique) for line in raw.splitlines())
    selected, = [entry for entry in items if entry["vers"] == VERSION]
    _require(selected["name"] == "node-maintainer" and selected["cksum"] == PINS[CRATE]
             and selected["yanked"] is False, "레지스트리의 해당 버전과 원본 해시가 다릅니다.")


def _crate(data):
    # Inspect only bounded metadata slices in memory after authenticating the entire .crate.
    with gzip.GzipFile(fileobj=BytesIO(data[CRATE])) as zipped:
        raw = zipped.read((1 << 20) + 1)
    _require(len(raw) <= 1 << 20, "패키지 크기를 확인하세요.")
    wanted = {".cargo_vcs_info.json", "Cargo.toml", "Cargo.toml.orig", "README.md"}
    prefix = CRATE.removesuffix(".crate") + "/"
    fields, seen = {}, set()
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as archive:
        for member in archive:
            name = member.name
            _require(member.isreg() and not member.sparse and name.startswith(prefix) and name not in seen
                     and not {"", ".", ".."}.intersection(name.split("/")) and "\\" not in name
                     and 0 <= member.size <= len(raw) - member.offset_data, "패키지 파일 목록이 다릅니다.")
            seen.add(name)
            key = name[len(prefix):]
            if key in wanted:
                fields[key] = raw[member.offset_data:member.offset_data + member.size]
    _require(set(fields) == wanted and fields["Cargo.toml.orig"] == data["Cargo.toml"]
             and fields["README.md"] == data["README.md"], "패키지와 공개 소스의 파일이 다릅니다.")
    vcs = json.loads(fields[".cargo_vcs_info.json"])
    _require(vcs == {"git": {"sha1": COMMIT}, "path_in_vcs": SUBDIR}, "패키지의 원본 커밋이 다릅니다.")
    for key in ("Cargo.toml", "Cargo.toml.orig"):
        package = fields[key].decode().split("[package]\n", 1)[1].split("\n[", 1)[0].splitlines()
        _require({'name = "node-maintainer"', f'version = "{VERSION}"', 'license = "Apache-2.0"'} <= set(package),
                 "패키지의 이름, 버전 또는 라이선스 선언이 다릅니다.")


def _tree(data):
    ref, tag, tree = (json.loads(data[k]) for k in (TAG, "tag.json", "tree.json"))
    _require(ref["ref"] == "refs/tags/" + TAG and ref["object"]["type"] == "tag"
             and ref["object"]["sha"] == tag["sha"] == TAG_ID and tag["tag"] == TAG
             and tag["object"]["type"] == "commit" and tag["object"]["sha"] == tree["sha"] == COMMIT
             and tree["truncated"] is False, "Orogene 태그와 전체 소스 목록을 확인하세요.")
    entries = _unique([(e["path"], e) for e in tree["tree"]])
    for name in ("LICENSE", "README.md", "Cargo.toml"):
        entry = entries[name if name == "LICENSE" else SUBDIR + "/" + name]
        raw = data[name]
        # Git object identity only. Each file also has an independent SHA-256 pin.
        blob = sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        _require(entry["type"] == "blob" and entry["sha"] == blob and entry["size"] == len(raw),
                 "소스 목록과 원문이 다릅니다.")
    _require(not any(key.rsplit("/", 1)[-1].lower().split(".")[0] == "notice" for key in entries),
             "별도 NOTICE 파일이 발견되어 재검토가 필요합니다.")
    _require(b"Apache License, Version 2.0" in data["LICENSE"] and b"The ISC License" in data["LICENSE"]
             and b"npm, Inc." in data["LICENSE"] and b"Version 2.0, January 2004" in data["Apache-2.0.txt"],
             "Orogene의 Apache 및 npm ISC 고지 원문을 확인하세요.")
    return len(entries)


def _installed(row, read_ide, readme):
    _require(row["location"] == IDE + "package.json" and row["name"] == "node-maintainer@" + VERSION,
             "검토 대상이 node-maintainer 설치 위치와 다릅니다.")
    parts = {}
    for name in ("README.md", "package.json", "node_maintainer_bg.wasm"):
        path = IDE + name
        raw = read_ide(path)
        matches = [e for e in row["evidence"] if e["source"] == "ide" and e["path"] == path]
        _require(len(matches) == 1 and matches[0]["sha256"] == sha256(raw).hexdigest(), "설치본 해시가 다릅니다.")
        parts[name] = raw
    pkg = json.loads(parts["package.json"])
    _require(pkg["name"] == "node-maintainer" and pkg["version"] == VERSION and pkg["license"] == "Apache-2.0"
             and parts["README.md"] == readme and parts["node_maintainer_bg.wasm"].startswith(b"\0asm\1\0\0\0"),
             "설치본의 README, 선언 또는 WASM 형식이 다릅니다.")
    return sha256(parts["node_maintainer_bg.wasm"]).hexdigest()


def enrich(row, read_ide, read_public, files):
    """Append only the comparison and two notices, after every comparison succeeds."""
    try:
        data = {name: read_public(name) for name in SOURCES}
        for name, pin in PINS.items():
            _require(isinstance(data[name], bytes) and sha256(data[name]).hexdigest() == pin,
                     "공개 원본의 SHA-256이 다릅니다. " + name)
        _registry(data["index"])
        _crate(data)
        count = _tree(data)
        wasm = _installed(row, read_ide, data["README.md"])
    except (KeyError, TypeError, AttributeError, IndexError, UnicodeError, RecursionError, EOFError,
            OSError, zlib.error, tarfile.TarError) as exc:
        raise ValueError("node-maintainer의 공개 원본 대조를 완료할 수 없습니다.") from exc
    # No raw registry entries, commit author, tagger, contributor email or crate payload.
    meta = dict(schema="autograde.orogene-comparison.v1", component=row["name"], tag=TAG, tag_sha=TAG_ID,
                commit=COMMIT, source_sha256=PINS, registry=dict(version=VERSION, cksum=PINS[CRATE], yanked=False),
                tree_entries=count, notice_paths=[], root_notices=["Apache-2.0", "npm ISC"],
                cargo_toml_orig_matches=True, readme_matches=True, installed_wasm_sha256=wasm,
                wasm_origin_verified=False, redistribution_review_complete=False)
    extra = {
        "evidence/orogene.json": (json.dumps(meta, sort_keys=True, indent=2) + "\n").encode(),
        "evidence/orogene-LICENSE.txt": data["LICENSE"],
        "evidence/Apache-2.0.txt": data["Apache-2.0.txt"],
    }
    _require(files.keys().isdisjoint(extra), "기존 대조 자료를 덮어쓸 수 없습니다.")
    evidence = [*row["evidence"], *(dict(source="supplement", path=key, sha256=sha256(raw).hexdigest())
                                   for key, raw in extra.items())]
    result = dict(row, evidence=evidence,
                  finding=f"상위 패키지의 MIT와 달리 node-maintainer는 Apache-2.0을 선언합니다. "
                          f"IDE·배포 패키지·{TAG}의 README가 같습니다. Orogene 루트 LICENSE에 Apache 2.0과 "
                          f"npm ISC 고지가 있으며 소스 목록 {count}개에서 별도 NOTICE 파일은 확인되지 않았습니다.",
                  action="설치된 WASM의 빌드 출처와 재배포 가능 여부는 미확인입니다. 빌드 기록을 대조하고 "
                         "Apache 전문과 npm ISC 고지를 포함해 재배포 조건을 검토하세요.")
    files.update(extra)
    return result
