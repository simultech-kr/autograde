"""Verify server/client boundary markers and the @next/font compiler trace, offline.

The original upstream receipts were made for a different distribution. Reuse
only upstream hashes, then bind every output to the selected evaluation build.
Do not attribute a marker to a repository owner or treat the parent LICENSE
as a replacement for a missing package notice.
"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

from . import institution_evidence_pins as pins
from .check_babel_inputs import read
from .institution_babel_addendum import ARCHIVES, NEXT_SHA256, TARBALL
from .institution_packages import digest, require

MARKERS = "0c3eb086026ae8e69aaca480cccc926ed8b64aea3508cba9cd1acf95f0699c76"
TRACE = "2f6450429a6fa03fb589114a68fac8e82b256b6d4e9cc9dc36baf80bb1221469"
ORIGINS = "e713bf32733394d205b81392215f3223600a84cfe402f921d6e0a0a68087a52e"
CLIENT = "npm/client-only/client-only-0.0.1.tgz"
PREFIX = "package/dist/compiled/"
FONT = "@next/font"


def _read(file, pin, limit=65536):
    raw = read(file, limit)
    require(digest(raw) == pin, f"Next.js 검토 원본과 다릅니다. {file.name}")
    return raw


def _member(bundle, name, limit):
    matches = [item for item in bundle.infolist() if item.filename == name]
    require(len(matches) == 1 and 0 < matches[0].file_size <= limit,
            f"ZIP 안에서 원본 한 개를 확인하세요. {name}")
    return bundle.read(matches[0])


def _match(data, prefix, expected):
    """Expected hashes include the intentionally empty marker entry points."""
    hashes = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as tar:
        for item in tar:
            if item.isdir() or not item.name.startswith(prefix):
                continue
            key = item.name[len(prefix):]
            if prefix == PREFIX and not key.startswith(("server-only/", "client-only/", "@next/font/")):
                continue
            require(item.isfile() and not item.issparse() and 0 <= item.size < 3 << 20
                    and key in expected and key not in hashes, "Next.js 검토 파일의 경로와 형식을 확인하세요.")
            hashes[key] = digest(tar.extractfile(item).read())
    require(hashes == expected, "설치 파일과 마커 또는 글꼴 빌드 기록이 일치하지 않습니다.")


def _archives(offline, standalone, markers, font_outputs):
    expected = {name + "/" + file: pin for name, tree in markers.items() for file, pin in tree.items()}
    expected.update({FONT + "/" + file: pin for file, pin in font_outputs.items()})
    for index, (path, pin) in enumerate(ARCHIVES.items()):
        with ZipFile(BytesIO(_read(offline / path, pin, 112 << 20))) as bundle:
            client = _member(bundle, CLIENT, 65536)
            nxt = _member(bundle, TARBALL, 45 << 20)
        require(digest(client) == standalone and digest(nxt) == NEXT_SHA256,
                "검토 대상 npm 원본이 설치판과 다릅니다.")
        # Identical tarball hashes across all four uploads. Parse once.
        if index == 0:
            _match(client, "package/", markers["client-only"])
            _match(nxt, PREFIX, expected)


def _markers(receipt):
    hashes = {}
    for row in receipt["rows"]:
        name = row["name"]
        require(row["version"] == "0.0.1" and row["license_declaration"] == "MIT"
                and row["embedded_notice_present"] is False and row["rfc_exports_match"] is True,
                "마커 선언과 출처를 확인하세요.")
        files = row["original_and_16.4.6_files"]
        first, second = ({f["file"]: f["sha256"] for f in files if "/" + commit + "/" in f["url"]}
                         for commit in (receipt["commit"], receipt["next_16.4.6"]))
        require(len(files) == 6 and len(first) == 3 and first == second and name not in hashes,
                "마커 반입본과 Next.js 사본이 일치하지 않습니다.")
        hashes[name] = first
    require(set(hashes) == {"client-only", "server-only"}, "두 마커의 출처가 모두 필요합니다.")
    return hashes


def _font(source, docs, receipt, origins, compiled):
    trace = receipt["fontkit"]
    outputs = compiled["modules"][FONT]["files"]
    require(len(outputs) == 57 and outputs["dist/fontkit/index.js"] == trace["sha256"],
            "글꼴 처리 코드와 빌드 기록이 다릅니다.")
    packages = trace["packages"]
    require(len(packages) == 12 and packages.keys() == origins.keys()
            and sum(len(p["chunk_inputs"]) for p in packages.values()) == 40,
            "fontkit 입력 패키지와 소스 목록을 확인하세요.")
    texts = {"Apache-2.0.txt", "brotli-1.3.3-header-excerpt.txt"}
    for spec, package in packages.items():
        require(package["integrity"] == compiled["packages"][spec]["integrity"],
                "글꼴 빌드 입력의 npm 지문을 확인하세요.")
        texts.update(package["files"].values())
        if not package["files"]:
            item = origins[spec]
            repo = item["repository"]
            require(repo["package_sha256"] == item["metadata_sha256"]
                    and repo["declared"] == package["declaration"], "글꼴 패키지의 원본 선언이 다릅니다.")
    require(len(texts) == 11 and len(trace["brotli_apache_headers"]) == 7
            and set(trace["brotli_apache_headers"]) <= packages["brotli@1.3.3"]["chunk_inputs"].keys(),
            "글꼴 라이선스 원문과 헤더 출처를 확인하세요.")
    for name in sorted(texts):
        docs[name] = _read(source / name, receipt["file_sha256"][name])
    reference = origins["@swc/helpers@0.4.14"]["repository"]
    docs["swc-root-reference.txt"] = _read(source / "swc-root-reference.txt", reference["root_reference_sha256"])
    return outputs


def collect(review: Path, offline: Path, source: Path, *, release=pins.DEFAULT) -> tuple[list[dict], dict[str, bytes]]:
    report = json.loads(_read(review / "report.json", pins.report_pin(release), 2 << 20))
    require(report["release"] == release and report["dependency_archives"] == ARCHIVES,
            f"{release} 설치판 네 개가 모두 필요합니다.")
    docs = {name: _read(source / name, pin) for name, pin in (
        ("marker-origin.json", MARKERS), ("evidence.json", TRACE), ("input-origins.json", ORIGINS))}
    markers = json.loads(docs["marker-origin.json"])
    trees = _markers(markers)
    sources = {item["name"]: item for item in markers["rows"]}
    trace = json.loads(docs["evidence.json"])
    bundle = "Autograde-Next-Origins.zip"
    with ZipFile(BytesIO(_read(review / "sources" / bundle, report["supplements"][bundle], 2 << 20))) as z:
        raw = _member(z, "next-16.4.6.fontbuild.json", 1 << 20)
    require(digest(raw) == trace["fontkit"]["receipt_sha256"], "글꼴 빌드 기록의 지문을 확인하세요.")
    compiled = _font(source, docs, trace, json.loads(docs["input-origins.json"]), json.loads(raw))
    require({p.name for p in source.iterdir()} == docs.keys(), "Next.js 보충 파일 목록을 확인하세요.")
    client_sha = sources["client-only"]["npm_sha256"]
    _archives(offline, client_sha, trees, compiled)
    rows = []
    for row in report["components"]:
        name = row["name"]
        standalone = row["group"] == "npm" and name == "client-only"
        if not standalone and not (row["group"] == "npm-nested" and name in (*trees, FONT)):
            continue
        expected = compiled if name == FONT else trees[name]
        require(row["evidence"] == (client_sha if standalone else expected["package.json"])
                and (standalone or row["parent_sha256"] == NEXT_SHA256) and not row["notices"],
                "명세와 npm 사본의 근거 파일이 다릅니다.")
        if name == FONT:
            summary = ("네 설치판의 글꼴 출력 57개가 재현 기록과 같습니다. fontkit 빌드 입력은 12개 패키지의 "
                       "40개 파일입니다. 8개 패키지의 원문 9개와 brotli 소스 7개의 Apache 2.0 헤더를 대조했습니다.")
            remaining = ("fontkit·dfa의 원문과 brotli·@swc/helpers의 MIT 표기 범위를 확인하세요. "
                         "SWC 저장소의 Apache 2.0 원문은 참고 자료입니다.")
            details = dict(output_files=57, packages=12, chunk_inputs=40, notice_files=9, brotli_headers=7,
                           receipts=["evidence.json", "input-origins.json"], root_reference="swc-root-reference.txt")
        else:
            origin = "독립 설치본" if standalone else "Next.js 내장본"
            summary = (f"네 설치판의 {name} {origin} 파일 세 개가 npm 0.0.1과 동일합니다. "
                       "Next.js 반입 당시와 16.4.6의 소스 지문도 일치합니다.")
            remaining = ("패키지에 MIT 선언만 있습니다. 배포자에게 저작권 표시와 원문을 확인하세요. "
                         "React RFC와 Next.js 소스 일치만으로 권리자를 정하지 않습니다.")
            details = dict(file_hashes=expected, npm_sha256=sources[name]["npm_sha256"],
                           receipts=["marker-origin.json"])
        rows.append(dict(evidence=row["evidence"], summary=summary, remaining=remaining,
                         review_required=True, **details))
    require(len({item["evidence"] for item in rows}) == len(rows) == 4, "Next.js 검토 대상 4건을 확인하세요.")
    return rows, docs
