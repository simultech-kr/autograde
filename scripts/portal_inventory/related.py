"""Index the original texts by the component they were investigated for, not a guessed license."""
from pathlib import PurePosixPath
import json

from scripts.institution_packages import digest, require


SWC = {
    "@next/swc-linux-x64-gnu": ("linux-x64-gnu", 262),
    "@next/swc-darwin-arm64": ("darwin-arm64", 256),
    "@next/swc-linux-arm64-gnu": ("linux-arm64-gnu", 259),
}
KIND = {
    "package": "패키지 원문",
    "existing-repository": "저장소 비교 자료",
    "workspace": "상위 프로젝트 참고",
    "workspace-version-differs": "다른 버전 참고",
    "unresolved": "원문 미확인",
}


def drafts(files):
    """Prepare questions only for the two crates lacking a suitable reference."""
    original = json.loads(files["reference/web/rust/review.json"])["rows"]
    index = json.loads(files["reference/web/rust/index.json"])
    results = {}
    for key, record in original.items():
        if record["kind"] != "unresolved":
            continue
        require(index[key]["checksum"] == record["crate_sha256"] and not record["references"],
                "공급자 문의 대상과 지문을 확인하세요.")
        question = ("We could not locate the corresponding license text in the crate or repository root."
                    if record["reason"] == "no-root-text" else
                    "The crate declaration differs from the project-wide license we found. "
                    "Could you clarify which notice applies specifically to this crate?")
        path = "requests/" + key + ".txt"
        files[path] = (
            f"Request for the copyright and license notice for {key}\n\n"
            "Hello,\n\n"
            "We are reviewing third-party notices for an educational software distribution. "
            f"We found a reference to {key} in an SWC binary. The crate lists {record['license']}. "
            f"{question}\n\n"
            "Could you provide the copyright attribution and full license text for this release, "
            "or point us to an authoritative public copy at a specific revision?\n\n"
            f"Crate  {record['crate_url']}\nSHA-256  {record['crate_sha256']}\n"
            f"Source revision  {record['recorded_commit']}\n\nThank you.\n"
        ).encode()
        results[key] = path
    require(set(results) == {"parcel_sourcemap-2.1.1", "swc_sourcemap-10.0.2"}, "공급자 문의 항목을 확인하세요.")
    return results


def _swc(row, facts, files):
    platform, count = SWC[row["name"]]
    root = "reference/web/"
    if platform == "linux-arm64-gnu":
        keys = facts["rust_candidates"]
    else:
        data = json.loads(files[root + f"node/swc-{platform}.json"])
        require(data["evidence"] == row["evidence"], "SWC 압축 파일이 다릅니다.")
        keys = data["crate_records"]
    require(count == len(set(keys)), "SWC 후보 수를 확인하세요.")
    index = json.loads(files[root + "rust/index.json"])
    other = json.loads(files[root + "rust/review.json"])["rows"]
    rows = []
    for key in sorted(keys):
        item = index[key]
        if isinstance(keys, dict):
            require(keys[key]["checksum"] == item["checksum"], "Cargo.lock과 Rust 파일 지문이 다릅니다.")
        raw = item["files"]
        kind = "package" if raw else other[key]["kind"]
        if not raw:
            require(item["checksum"] == other[key]["crate_sha256"], "비교 자료가 다른 crate를 가리킵니다.")
        refs = [*item["references"], *([] if raw else other[key]["references"].values())]
        if kind == "unresolved":
            refs = []  # An unconfirmed generic reference cannot resolve a gap.
        for paths, label in [(raw or refs, KIND[kind]), (refs if raw else [], "비교 자료")]:
            if not paths and (kind != "unresolved" or label != KIND[kind]):
                continue
            links = [root + "rust/" + p for p in dict.fromkeys(paths)]
            for link in links:
                require(digest(files[link]) == PurePosixPath(link).stem, "Rust 자료 지문이 다릅니다.")
            rows.append(dict(name=key, label=label, paths=links))
    return sorted(rows, key=lambda e: (bool(e["paths"]), e["name"]))


def for_case(row, facts, files):
    if row["name"] in SWC:
        return _swc(row, facts, files)
    if row["name"] == "babel-packages":
        index = json.loads(files["reference/web/babel/babel-inputs.json"])
        result = []
        for p in index["packages"]:
            sha = p["notice"]["sha256"]
            path = f"reference/web/babel/{sha}.txt"
            require(digest(files[path]) == sha, "Babel 입력 고지 파일을 확인하세요.")
            result.append(dict(name=p["name"] + " " + p["version"], label="빌드 입력 참고", paths=[path]))
        return result
    return [dict(name=p.removeprefix("wheels/notices/").removeprefix("web/web/"),
                 label="참고 자료", paths=["reference/" + p])
            for p in facts.get("attachments", []) + facts.get("native_notice_files", [])]
