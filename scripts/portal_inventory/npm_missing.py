"""Bind the seven open npm identity/notice records to the portal lock entries.

The comparison ZIP is data only. Its receipts describe package versions and
generated files, never a grant of rights or the contents of a live host.
"""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile


REFERENCE_SHA256 = "35828c0bb10a5d6b9d4915f9d8ed7f7edcb6decf6a5c1e7d38314d666607dd20"
REQUESTS = {"client-only": 1, "server-only": 2, "@next/font": 3, "unistore": 4}
BABEL, FETCH = "babel-packages", "undici/lib/web/fetch"
NAMES = {*REQUESTS, BABEL, FETCH}
KEYS = {("npm-nested", name) for name in NAMES} | {("npm", "client-only")}
FIELDS = ("group", "name", "version", "declared", "evidence", "notices", "targets")


def _require(ok, name):
    if not ok:
        raise ValueError(f"npm 설치 기록과 검토 근거를 다시 대조하세요. {name}")


def _bind(components, previous, entries):
    # The top-level client marker and the copy in Next.js have the same
    # version, but only the former is identified by a tarball in the lock.
    targets = KEYS | {("npm", "next"), ("npm", "undici")}
    original = {(r["group"], r["name"]): (f"component-{n:04d}", r)
                for n, r in enumerate(previous, 1)}
    selected = {}
    for row in components:
        key = (row["group"], row["name"])
        if key not in targets:
            continue
        rid, old = original[key]
        _require(key not in selected and row.get("reference_id") == rid
                 and all(row.get(field) == old[field] for field in FIELDS)
                 and row.get("origin") == "source/web/package-lock.json", rid)
        if key[0] == "npm":
            _require(row.get("integrity") == old["integrity"]
                     and row.get("lock_path") == old["origin"], rid)
        selected[key] = row
    _require(set(selected) == targets, "상위 패키지와 설치 경로")
    for record in entries:
        key = record["group"], record["name"]
        if key not in KEYS:
            continue
        row = selected[key]
        _, old = original[key]
        parent = selected[("npm", record["npm_package"])]
        _require(row.get("issues") and all(row[field] == record[field] for field in FIELDS)
                 and record["origin"] == old["origin"]
                 and record["npm_sha256"] == parent["evidence"]
                 and record["npm_integrity"] == parent["integrity"]
                 and record["npm_version"] == parent["version"]
                 and record.get("parent_sha256", parent["evidence"]) == parent["evidence"],
                 row["reference_id"])
        yield row["reference_id"], record, parent


def _details(archive, record):
    name = record["name"]
    files = record["installed_files"]
    trace = json.loads(archive.read("web/" + record["attachments"][0]))
    if name == BABEL:
        packages = trace["packages"]
        texts = {item["notice"]["sha256"] for item in packages}
        _require(trace["outputs"] == files and trace["version"] is None and len(packages) == 129
                 and len(texts) == 27 and len(trace["external"]) == 14
                 and all(sha256(archive.read(f"web/babel/{pin}.txt")).hexdigest() == pin for pin in texts), name)
        return dict(summary="번들 출력 2개를 빌드 기록과 대조했습니다. 입력 패키지 129개와 고지 27개를 연결했습니다.",
                    remaining="개별 입력에만 버전이 있습니다. 번들의 제작 근거와 외부 참조 14개, 고지 적용 범위를 검토하세요.",
                    compiler=trace["compiler"], graph_sha256=trace["graph_sha256"], counts=trace["counts"],
                    independent_version_confirmed=False)
    if name == FETCH:
        comparison = trace["comparison"]
        _require(trace["parent_sha256"] == record["npm_sha256"]
                 and trace["parent_version"] == record["npm_version"] == "8.14.1"
                 and not trace["independent_version_confirmed"] and len(trace["code_files"]) == 11
                 and files == {**trace["code_files"], "LICENSE": comparison["digests"]["LICENSE"]}
                 and files["index.js"] != comparison["digests"]["index.js"], name)
        return dict(summary="undici 8.14.1의 fetch JavaScript 파일 11개를 확인했습니다. 비교 패키지와 고지는 같고 index.js는 다릅니다.",
                    remaining="undici-fetch 1.0.0-rc.4는 비교용입니다. 내장 코드의 변경 이력과 고지 범위를 확인하세요.",
                    independent_version_confirmed=False, comparison_only=comparison["url"],
                    code_sha256=trace["code_sha256"])
    _require(trace["compiled_files"] == files and trace["review_required"], name)
    if name == "@next/font":
        source = json.loads(archive.read("web/fontkit/provenance.json"))
        packages = trace["fontkit"]["packages"]
        _require(len(files) == 57 and source["compiled_sha256"] == files["dist/fontkit/index.js"]
                 and len(packages) == 12 and sum(len(p["chunk_inputs"]) for p in packages.values()) == 40
                 and not source["release_notice_confirmed"] and not source["original_notice_in_package"]
                 and source["comparison"]["notice_sha256"] == sha256(archive.read("web/fontkit/LICENSE-later.txt")).hexdigest()
                 and source["comparison"]["ahead_by"] == 70, name)
        return dict(summary="글꼴 출력 파일 57개와 fontkit 빌드에 쓰인 12개 패키지의 파일 40개를 대조했습니다. "
                            "참고 고지는 2.0.2 소스보다 70커밋 뒤에 추가됐습니다.",
                    remaining="fontkit 2.0.2와 dfa 1.2.0의 고지 원문, brotli와 @swc/helpers의 적용 범위를 확인하세요.",
                    release_notice_confirmed=False, inputs=sorted(packages))
    if name == "unistore":
        previous = json.loads(archive.read("web/previous/web/unistore.json"))
        declaration = archive.read("web/web/unistore/declaration-3.4.1.txt")
        _require(trace["historical_notice_only"] and not trace["history"]["release_license_text_verified"]
                 and previous["binding"]["bundle_sha256"] == files["unistore.js"]
                 and previous["upstream"]["declaration_sha256"] == sha256(declaration).hexdigest()
                 and previous["upstream"]["SPDX_declaration"] == "MIT", name)
        return dict(summary="3.4.1의 README에 Jason Miller의 저작권 표시와 MIT 링크가 있습니다. 별도 고지는 3.0.3의 자료입니다.",
                    remaining="3.4.1에 적용할 원문을 요청하세요. 과거 고지는 이력을 대조할 때만 사용하세요.",
                    release_notice_confirmed=False, historical_notice_only=True,
                    npm_sha256=previous["upstream"]["sha256"])
    marker = trace["marker"]
    _require(len(files) == 3 and not marker["embedded_notice_present"]
             and marker["license_declaration"] == "MIT" and marker["name"] == name
             and marker["version"] == record["version"] and marker["npm_sha256"] == trace["npm_sha256"]
             and (record["group"] != "npm" or marker["npm_sha256"] == record["evidence"]), name)
    for commit in (trace["original_commit"], trace["next_commit"]):
        at_revision = {r["file"]: r["sha256"] for r in marker["original_and_16.4.6_files"]
                       if f"/{commit}/" in r["url"]}
        _require(at_revision == files, name)
    location = "독립 설치본" if record["group"] == "npm" else "Next.js 내장본"
    return dict(summary=f"{location}의 파일 3개가 npm 0.0.1 및 Next.js 두 시점의 기록과 일치합니다. 패키지에는 MIT 선언만 있습니다.",
                remaining="이 버전의 저작권 표시와 고지 전문을 배포자에게 확인하세요.",
                release_notice_confirmed=False, npm_sha256=trace["npm_sha256"])


def collect(components, reference):
    """Return the five missing-notice and two missing-version records by inventory ID."""
    _require(sha256(reference).hexdigest() == REFERENCE_SHA256, "참조 ZIP")
    results = {}
    with ZipFile(BytesIO(reference)) as archive:
        original = json.loads(archive.read("report.json"))["components"]
        entries = json.loads(archive.read("web/index.json"))["items"]
        for rid, record, parent in _bind(components, original, entries):
            name = record["name"]
            sources = ["web/" + p for p in record["supporting_files"]]
            row = _details(archive, record)
            row.update(sources=[p for p in sources if p.endswith(".json")],
                       attachments=[p for p in sources if p.endswith(".txt")],
                       package=record["npm_package"], package_sha256=record["npm_sha256"],
                       entry=record["entry"], entry_sha256=record["entry_sha256"],
                       review_required=True)
            if record["group"] == "npm-nested":
                row.update(parent_name=parent["name"], parent_version=parent["version"],
                           parent_reference_id=parent["reference_id"])
            if name in REQUESTS:
                path = f"requests/request-{REQUESTS[name]}.txt"
                draft = archive.read(path).decode("utf-8")
                _require(f"{name} {record['version']} · {record['origin']}" in draft
                         and record["evidence"] in draft, name)
                row["request_path"] = path
            results[rid] = row
    _require(len(results) == len(KEYS), "검토 대상 7건")
    return results
