"""Offline, additive source evidence for R10.49.17 review-v2. Never modifies that review.

--plan lists all cache inputs. Fetch them separately from the pinned upstreams, keeping
each bare Git repository's commit and tree objects (blobless and no checkout are fine).
--cache replays the comparisons. --verify checks the resulting ZIP without any cache.
Requires Python 3.11+. Neither packages nor project scripts from the cache are executed.
"""
from __future__ import annotations

import argparse
import csv
from hashlib import sha1
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import institution_crate_notices as base
finally:
    sys.path.pop(0)

REVIEW = "9e1a8d3d6396642f8033ef9694816fbb9841691415108c8bb569c3d9da5661b1"
REPORT = "f95150e37e7aab2ac65752e24b64265da1fa13030aa3978e4fd4b8af725b41d4"
REPOS = {
    "swc-project/swc": ("swc-git", "Cargo.toml", "d96eba1f1881334d50ffc144276dfa98e147a415e7c591ecdfcb81680361dc91"),
    "facebook/react": ("react-git", "compiler/Cargo.toml", "da6d3703ed11cbe42bd212c725957c98da23cbff1998c05fa4b3d976d1a58e93"),
}
# Left: crate-recorded VCS ID. Right: public snapshot selected by source blob comparison.
# A match does not assert these are identical commits or identify a release build.
COMMITS = {
    "19a623135e24cfd5b2815e9ab7074d65bf61e71f": "eb38433c37a347c3efa19f4fe907e49f3b128d72",
    "25b8caf4f4fb891f49519a52e75b50688043ee38": "309ba9602f9034bfec2c6d1bb8990971534ac8bc",
    "3814b6acfb2c70fde5d7331cd1377d25d5ef86d7": "9fd218151fda5bb51a21a37c58c3b86f87d7ea2c",
    "59a9a43a8d6c826de58766a111c459af68828ab1": "5b8c98d909b4c5db2730877f0be09182ee470a26",
    "6d8dfba17199bd5a0c4aa764dc428ab16ff9c501": "32c9894cff0ce90cd757566b06d7f6e93c9640de",
    "9170cd59ebf735925c00cf0fbe615d1feb181431": "29679adab06310fd97e1701fa3f7c7b7efd4ae22",
    "a82042d672c0ee887b0f38d57261ef54443d33ae": "d126ce743bb2de6b7b7c9bbeef4e42e55195a081",
    "b53b5916f4de53741bcf1361458a8c67cbb2cd95": "7a29dc74221e9755a6d41ba3985110d103da54f1",
    "bf79e29322cc951fcfa935688959b6d19cf887db": "4d08a81b5d3b58afe652a0f2640624bff50677c9",
    "cc1a7992b0ae13730350129354b4b723e59084f5": "b0bb60e6a945ca28d142d35fac097700196e9c91",
    "d137f6ecf0b0e40b599cb48e820089c5ddc697b2": "a49179203135618851417748ea9dc2b02044cae2",
    "e7f291cc56a4b5a015bda7305b9c4a28daf4c34d": "5bf27fd72e4667bac6cc86888b8facb8b91f8077",
    "f10b83098a834b7704c22df2c0db5539dee62893": "6867f7dc25b5bba4643ab7f5ef562b5fe3c28081",
    "ff7445e636429ab26ce3d388535a79c845d88c94": "fba23062c47c205839c1cff054ae8a5c380eec43",
}


def read_review(review):
    sums = base._verified(review / "SHA256SUMS", REVIEW).decode().splitlines()
    pins = {line[66:]: line[:64] for line in sums}
    root = review / "evidence"
    crates = json.loads(base._verified(root / "crates.json", pins["evidence/crates.json"]))
    index, _ = base.collect(crates, root / "crates")
    return {key: row for key, row in sorted(index.items()) if row["status"] == "missing-text"}


def inputs(rows):
    files, repos = {}, {}
    for key, row in rows.items():
        vcs = row["vcs"]
        repo, recorded = vcs["repo"], vcs["commit"]
        files[f"crates/{key}.crate"] = row["url"]
        if repo in REPOS:
            git, workspace, _ = REPOS[repo]
            commit = COMMITS[recorded]
            commits = repos.setdefault(git, {"origin": f"https://github.com/{repo}.git", "commits": set()})["commits"]
            commits.add(commit)
            if repo == "facebook/react":
                commits.add(recorded)
            names = (workspace, "LICENSE")
        elif row["references"] and repo in ("swc-project/plugins", "dudykr/ddbase", "bytecodealliance/wasm-tools"):
            commit, names = recorded, ("Cargo.toml",)
        else:
            continue
        for name in names:
            files[f"workspaces/{commit}-{name.replace('/', '-')}"] = f"https://raw.githubusercontent.com/{repo}/{commit}/{name}"
    for spec in repos.values():
        spec["commits"] = sorted(spec["commits"])
    return {"git": repos, "files": files}


def _blob(data):
    # Git's object name for a regular file. Crate and report integrity use independent SHA-256 pins.
    return sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def _sources(row, raw):
    parsed, _ = base._parse({k: row[k] for k in ("name", "version", "checksum")}, raw)
    base._require(all(parsed[k] == row[k] for k in ("license", "manifest_sha256", "status")) and
                  all(row["vcs"][k] == v for k, v in parsed["vcs"].items()), "crate metadata mismatch")
    sources = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        for entry in archive:
            if entry.isdir():
                continue
            base._require(entry.isfile() and not entry.issparse(), "non-regular source")
            name = entry.name.split("/", 1)[1]
            if name in (".cargo_vcs_info.json", "Cargo.lock", "Cargo.toml"):
                continue
            data = archive.extractfile(entry).read()
            if name == "Cargo.toml.orig":
                name = "Cargo.toml"
                package = tomllib.loads(data.decode())["package"]
            sources[name] = _blob(data)
    base._require(any(k.endswith(".rs") for k in sources), "no Rust sources")
    return package, sources


def _tree(repo, commit, *paths):
    base._require(repo.is_dir() and repo.resolve() == repo.absolute(), "use a local Git directory")
    # Do not let a partial clone fetch missing objects, use replace refs or honor inherited GIT_DIR.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    data = subprocess.check_output(["git", "--git-dir", str(repo), "ls-tree", "-rz", commit, "--", *paths],
                                   env=env, timeout=20)
    files = {}
    for line in data.split(b"\0"):
        if line.startswith((b"100644 blob ", b"100755 blob ")):
            header, path = line.split(b"\t", 1)
            files[path.decode()] = header.split()[2].decode()
    return files


def _compare(files, sources, root):
    for name, blob in sources.items():
        base._require(files.get(f"{root}/{name}") == blob, f"source mismatch {root}/{name}")


def _workspace(cache, commit, path):
    f = cache / "workspaces" / f"{commit}-{path.replace('/', '-')}"
    base._require(f.is_file() and f.absolute() == f.resolve() and f.stat().st_nlink == 1, "workspace path")
    with f.open("rb") as stream:
        data = stream.read(base.MIB + 1)
    base._require(0 < len(data) <= base.MIB, "workspace size")
    return data


def _audit(cache, key, row, texts):
    vcs = row["vcs"]
    repo, root, recorded = vcs["repo"], vcs["path"], vcs["commit"]
    package, sources = _sources(row, base._verified(cache / "crates" / (key + ".crate"), row["checksum"]))
    inherited = package.get("license") == {"workspace": True}
    details = dict(crate_url=row["url"], crate_sha256=row["checksum"], license=row["license"],
                   manifest_sha256=vcs["original_manifest_sha256"], inherited=inherited,
                   recorded_manifest=vcs["manifest_url"], recorded_commit=recorded, references={})
    if row["references"]:
        base._require(vcs["manifest_matches"], "repository manifest mismatch")
        details.update(kind="existing-repository", references=vcs["reference_origins"])
        if inherited:
            data = _workspace(cache, recorded, "Cargo.toml")
            ws = tomllib.loads(data.decode())["workspace"]["package"]
            base._require(ws["license"] == row["license"], "workspace declaration mismatch")
            details.update(workspace_url=f"https://raw.githubusercontent.com/{repo}/{recorded}/Cargo.toml",
                           workspace_sha256=base._digest(data))
        return details
    if key == "parcel_sourcemap-2.1.1":
        return dict(details, kind="unresolved", reason="no-root-text")
    git, workspace, pin = REPOS[repo]
    commit = COMMITS[recorded]
    tree = _tree(cache / git, commit, root, workspace, "LICENSE")
    _compare(tree, sources, root)
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/"
    details.update(comparison_commit=commit, compared_manifest=url + root + "/Cargo.toml",
                   compared_blobs=sources, rust_files=sum(k.endswith(".rs") for k in sources))
    if not inherited:
        base._require(key == "swc_sourcemap-10.0.2" and package["license"] == "BSD-3-Clause", "unexpected declaration")
        return dict(details, kind="unresolved", reason="explicit-other-license")
    data = _workspace(cache, commit, workspace)
    text = base._verified(cache / "workspaces" / f"{commit}-LICENSE", pin)
    base._require(tree[workspace] == _blob(data) and tree["LICENSE"] == _blob(text), "workspace blob mismatch")
    ws = tomllib.loads(data.decode())["workspace"]
    member = root.removeprefix(workspace.removesuffix("Cargo.toml"))
    base._require("crates/*" in ws["members"] and member.startswith("crates/") and member.count("/") == 1 and
                  member not in ws.get("exclude", []) and ws["package"]["license"] == row["license"],
                  "workspace membership or declaration mismatch")
    version = ws["package"]["version"] if package["version"] == {"workspace": True} else package["version"]
    if repo == "facebook/react":
        original = _tree(cache / git, recorded, root, "LICENSE")
        _compare(original, {k: v for k, v in sources.items() if k.endswith(".rs")}, root)
        base._require(original["LICENSE"] == _blob(text), "recorded root license differs")
        details["recorded_rust_and_license_match"] = True
    path = f"references/{pin}.txt"
    texts[path] = text
    return dict(details, kind="workspace" if version == row["version"] else "workspace-version-differs",
                comparison_version=version, workspace_url=url + workspace, workspace_sha256=base._digest(data),
                references={url + "LICENSE": path})


def audit(rows, cache):
    texts = {}
    findings = {k: _audit(cache, k, row, texts) for k, row in rows.items()}
    return base._canonical(dict(review_sha256=REVIEW, receipt_sha256=base.RECEIPT, rows=findings)), texts


GUIDE = """# Autograde Python R10.49.17 · SWC Rust 출처 보충 검토

이 자료는 review-v2에 추가로 붙여 읽는 기술 검토 기록입니다. 배포 승인이나 법률 의견을 제공하지 않습니다.
원본 검토의 상태와 보류 건수는 바뀌지 않습니다. 후보 컴포넌트가 실제 바이너리에 포함되었는지는 별도 확인이 필요합니다.

## 검토 순서

1. review.csv에서 상태와 선언, 버전, 원본과 대조한 위치를 확인합니다.
2. unresolved 2건은 별도 확인이 필요합니다. [parcel_sourcemap 2.1.1의 기록 커밋](https://github.com/parcel-bundler/source-map/tree/a136bd6ba9f1d3cded501ae824341be0a54c5ce3)에서 루트 원문을
   확보하지 못했습니다. [swc_sourcemap 10.0.2](https://github.com/swc-project/swc/blob/6867f7dc25b5bba4643ab7f5ef562b5fe3c28081/crates/swc_sourcemap/Cargo.toml)는 BSD-3-Clause를 직접 선언하므로 SWC의 Apache-2.0을 연결하지 않았습니다.
3. React 11건은 workspace-version-differs입니다. 패키지는 0.1.0이고 [대조한 워크스페이스](https://github.com/facebook/react/blob/fba23062c47c205839c1cff054ae8a5c380eec43/compiler/Cargo.toml)는 0.0.1-oidc.0입니다.
   패키지의 Rust 파일과 [루트 LICENSE](https://github.com/facebook/react/blob/ff7445e636429ab26ce3d388535a79c845d88c94/LICENSE)는 기록된 커밋에서도 일치합니다. 빌드 출처와 버전 차이를 추가 확인합니다.
4. SWC 37건은 workspace입니다. 패키지 원본 매니페스트가 워크스페이스의 라이선스를 상속하고,
   대조 커밋의 선언과 버전이 패키지에 기재된 값과 일치합니다.
   예를 들어 swc_common 26.0.0의 [공통 선언](https://github.com/swc-project/swc/blob/29679adab06310fd97e1701fa3f7c7b7efd4ae22/Cargo.toml)과 [루트 LICENSE](https://github.com/swc-project/swc/blob/29679adab06310fd97e1701fa3f7c7b7efd4ae22/LICENSE)를 대조할 수 있습니다.
5. existing-repository 20건은 review-v2에 이미 있는 저장소 참조입니다. 이 중 10건은 패키지의 워크스페이스
   상속 표기와 루트 선언도 대조했습니다. 이 20건에 대해 전체 소스 대조를 수행한 것은 아닙니다.

## 범위와 재현

265건 중 패키지 자체의 원문을 확보하지 못한 70건만 다룹니다. 새로 대조한 49건은 패키지에 포함된 파일을
기준으로 공개 커밋의 동일 경로와 Git 객체 이름을 비교했습니다. 대상에는 Rust 파일 797개가 포함됩니다.
Cargo.toml.orig는 저장소의 Cargo.toml과 대조했고 정규화된 Cargo.toml, Cargo.lock, .cargo_vcs_info.json은
소스 비교에서 제외했습니다. 저장소에만 있는 추가 파일은 검사하지 않았습니다. 패키지가 기록한 커밋과
대조 커밋이 다르므로 동일한 커밋 또는 동일한 빌드라는 의미는 아닙니다.

review.json에는 출처 URL, 매니페스트 및 패키지 해시, 대조한 파일의 Git 객체 이름이 있습니다.
추가한 원문은 이 ZIP의 references/에, 기존 20건의 원문은 원래 review-v2의 evidence/crates/references/에 있습니다.
파일명은 원문 SHA-256입니다.

프로젝트 루트에서 아래 명령으로 보충 ZIP과 기준 검토 기록의 무결성을 확인합니다.

    python3 -ISB scripts/institution_rust_supplement.py --review <review-v2> --verify <보충.zip>

전체 대조를 재현하려면 --verify <보충.zip> 대신 --plan으로 필요한 원본 목록을 확인합니다.
목록에 지정된 주소와 경로로 별도 캐시를 준비합니다. Git은 체크아웃 없이 bare 저장소에 지정된 커밋과
트리만 있으면 됩니다. --cache <캐시> --output <새.zip>으로 오프라인에서 재실행합니다.
"""


def _bundle(raw, texts):
    base._require(base._digest(raw) == REPORT, "supplemental review differs from pinned evidence")
    base._require(set(texts) == {f"references/{pin}.txt" for _, _, pin in REPOS.values()} and
                  all(base._digest(data) == Path(name).stem for name, data in texts.items()), "reference mismatch")
    sheet = StringIO(newline="")
    writer = csv.writer(sheet)
    writer.writerow(["패키지", "판정", "패키지 선언", "상속", "대조 버전", "Rust 파일", "확인 사항",
                     "패키지 원본", "기록 매니페스트", "대조 매니페스트", "워크스페이스", "원문 출처"])
    for key, row in sorted(json.loads(raw)["rows"].items()):
        writer.writerow([key, row["kind"], row["license"], "예" if row["inherited"] else "아니요",
                         row.get("comparison_version", ""), row.get("rust_files", ""), row.get("reason", ""),
                         row["crate_url"], row["recorded_manifest"], row.get("compared_manifest", ""),
                         row.get("workspace_url", ""), "\n".join(sorted(row["references"]))])
    files = {**texts, "README.md": GUIDE.encode(), "review.csv": sheet.getvalue().encode("utf-8-sig"), "review.json": raw}
    files["SHA256SUMS"] = "".join(f"{base._digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return result.getvalue()


def _publish(path, data):
    base._require(path.suffix == ".zip" and path.absolute() == path.resolve(), "choose a fresh ZIP path")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "supplement"
        stage.write_bytes(data)
        os.link(stage, path)  # Atomic no-clobber publication, even if a target appeared during audit.


ZIP_SHA256 = "a8aa49c06e2df0cd20cd0c7bc648f06b897c85e6696d84c1b7ad04f39b7c844a"


def verify(review: Path, archive: Path) -> dict:
    """Validate the baseline evidence and exact supplement bytes before opening a ZIP."""
    rows = read_review(review)
    raw = base._verified(archive, ZIP_SHA256)
    with ZipFile(BytesIO(raw)) as packaged:
        report = packaged.read("review.json")
    base._require(base._digest(report) == REPORT, "report checksum mismatch")
    result = json.loads(report)
    base._require(result["rows"].keys() == rows.keys(), "report coverage mismatch")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--cache", type=Path)
    action.add_argument("--plan", action="store_true")
    action.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.output) != bool(args.cache):
        parser.error("--cache requires --output and vice versa")
    if args.verify:
        rows = verify(args.review, args.verify)["rows"]
    else:
        rows = read_review(args.review)
        if args.plan:
            print(json.dumps(inputs(rows), indent=2, sort_keys=True))
            return
        data = _bundle(*audit(rows, args.cache))
        base._require(base._digest(data) == ZIP_SHA256, "ZIP differs from reviewed supplement")
        _publish(args.output, data)
    print(json.dumps(dict(rows=len(rows), sha256=ZIP_SHA256, report_sha256=REPORT,
                          operation="verify" if args.verify else "replay"), sort_keys=True))


if __name__ == "__main__":
    main()
