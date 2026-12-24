"""Check the installed files, published npm metadata and *separate* upstream notice revisions."""
from __future__ import annotations

from hashlib import sha1, sha256
import json
from pathlib import PurePosixPath
import re

from instructor_release_report import encode, require


REGISTRY = {
    ("@microsoft/dev-tunnels-ssh", "3.12.22"): "061f0b34de852574dadd38acf484455ab9e58bb59ed92ad992019b55dd1995d9",
    ("@microsoft/dev-tunnels-ssh-tcp", "3.12.22"): "dbb2affc7feb700394934f136d85df3214e65bd198dc3a563063279ab35f5dae",
    ("@vscode/l10n", "0.0.11"): "62a8fbcf5713520bfea421ec886e11a58e673692edc2a8dc5077543b9cc76ae1",
    ("@vscode/l10n", "0.0.18"): "8b5032609e62966a6575f41543b40dcfcc82779aa89311d926bf3486f06890a0",
    ("boolbase", "1.0.0"): "cdbdd0892df76fdcb117aa6c87cef12aeb99225cb90b8e12f182f3f6f1efce3b",
    ("format", "0.2.2"): "d9fa5ffa9d3603136450c7d95855166c9a773f0e5139e25248c20704ec587f48",
    ("load-yaml-file", "0.2.0"): "a72a1c7f2d1968f70860baf297ec79c3bee16050fb6e2030cd41fba150b6a87a",
    ("tr46", "0.0.3"): "c20d82a358f998dd564519689765373451149661ebfca1040450f0fdf180878f",
}
# These are the registry gitHead revisions. A later notice candidate must never replace one.
TREES = {
    "format": ("samsonjs/format", "4f898096759776b7c84fa7a25b13c923dadfe46e",
               "ec0d0688639602fbd21075985d1e8eba4c0ba86cd70225ef7096709ee529980f", [".npmignore"]),
    "tr46": ("jsdom/tr46", "a8009f9ce80ff5dbe71dd71e203afe4e4c878d28",
             "09198cd7ea4bf8416bca1456831321793250352f082b389ff42d85d731fe9369", ["lib/mappingTable.json"]),
    "load-yaml-file": ("LinusU/load-yaml-file", "d3e4568e0721591b4df1c4649a4920ec0c2d02b0",
                       "e365ece91bb6bd8fdea34eaf345aa2a13f0f36057d8c7980f2e66d666659a25f", []),
}
CHECKS = "notices/ide-sources/origins.json"
SOURCES = {f"reg-{n.replace('/', '%2f')}-{v}.json": f"https://registry.npmjs.org/{n.replace('/', '%2f')}/{v}"
           for n, v in REGISTRY}
SOURCES.update({f"tree-{n}.json": f"https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1"
                for n, (repo, commit, _, _) in TREES.items()})


def reference(source, path, body):
    return dict(source=source, path=path, sha256=sha256(body).hexdigest())


def _read(read, name, pin):
    body = read(name)
    require(sha256(body).hexdigest() == pin, f"공개 자료가 기준과 다릅니다. {name}")
    return json.loads(body)


def _tree_check(tree, installed, head, expected_extra):
    require(tree["truncated"] is False and tree["sha"] == head, "게시 커밋의 전체 파일 목록을 확인하세요.")
    blobs = {item["path"]: item["sha"] for item in tree["tree"] if item["type"] == "blob"}
    require(not any(re.match(r"^(license|licence|copying|notice)(?:\.|$)", path, re.I)
                    for path in blobs), "저장소 최상위의 고지 파일을 다시 확인하세요.")
    extras = sorted(installed.keys() - blobs.keys())
    require(extras == expected_extra, "저장소 외부의 설치 파일 구성이 다릅니다.")
    matched = {}
    for path, body in sorted(installed.items()):
        if path in blobs:
            # Git blob IDs only compare objects. SHA-256 pins protect the snapshot and installed bytes.
            oid = sha1(b"blob %d\0" % len(body) + body, usedforsecurity=False).hexdigest()
            require(oid == blobs[path], "저장소와 설치 파일의 내용이 다릅니다.")
            matched[path] = oid
    require("package.json" in matched, "배포판의 매니페스트를 저장소와 대조할 수 없습니다.")
    return dict(matched_blobs=matched, outside_tree=extras, root_notice_file=False)


def _installed(origin, path, read_ide):
    records = origin["files"]
    require(origin["kind"] == "npm" and origin["ref"] == "package:" + path
            and origin["installed"] == origin["matched"] == len(records)
            and origin["missing"] == origin["changed"] == origin["not_checked"] == 0,
            "npm 원본과 설치 파일의 대조 기록을 확인하세요.")
    result = {}
    for name, entry in records.items():
        require(PurePosixPath(name).as_posix() == name and not name.startswith("/")
                and ".." not in name.split("/") and "\\" not in name, "npm 항목의 경로가 잘못되었습니다.")
        raw = read_ide(path.removesuffix("package.json") + name)
        require(entry["state"] == "matched" and entry["sha256"] == entry["source_sha256"] == sha256(raw).hexdigest(),
                "설치 파일이 검토한 npm 원본과 다릅니다.")
        result[name] = raw
    return result


def _registration(row, origin, read_public, installed):
    name, version = row["name"], row["version"]
    pin = REGISTRY[(name, version)]
    registry = f"reg-{name.replace('/', '%2f')}-{version}.json"
    published = _read(read_public, registry, pin)
    package = json.loads(installed["package.json"])
    require(all((obj["name"], obj["version"]) == (name, version) for obj in (origin, published, package))
            and published["dist"]["tarball"] == origin["url"]
            and published["dist"]["integrity"] in origin["integrity"].split(),
            "레지스트리와 설치 원본의 버전 또는 무결성 값이 다릅니다.")
    candidate = origin["repository_check"]["commit"]
    head = published.get("gitHead")
    require(re.fullmatch(r"[a-f0-9]{40}", candidate) and
            any("/" + candidate + "/" in doc["path"] for doc in origin["notices"]), "원문 출처가 다릅니다.")
    # Keep only package identifiers and comparison metadata, never registry maintainer fields.
    result = dict(name=name, version=version, registry=SOURCES[registry], registry_sha256=pin,
                  tarball=origin["url"], integrity=published["dist"]["integrity"], registry_git_head=head,
                  notice_candidate=candidate, approved_for_production=False,
                  npm_files={p: sha256(b).hexdigest() for p, b in installed.items()})
    if name in TREES:
        _, commit, tree_pin, extras = TREES[name]
        require(head == commit and head != candidate, "게시 커밋과 고지 후보의 관계를 확인하세요.")
        key = f"tree-{name}.json"
        checked = _tree_check(_read(read_public, key, tree_pin), installed, commit, extras)
        result.update(tree=SOURCES[key], tree_sha256=tree_pin, **checked)
    else:
        require(head is None, "새로운 게시 커밋 정보를 검토하세요.")
    return result


def assess(report, read_ide, read_review, read_public, files):
    raw = read_review(CHECKS)
    origins = json.loads(raw)["supplemental"]
    rows = []
    versions = set()
    for row in report["rows"]:
        if "커밋 확인" not in row["attention"]:
            continue
        path, name, version = row["location"], row["name"], row["version"]
        versions.add((name, version))
        origin = origins["package:" + path]
        installed = _installed(origin, path, read_ide)
        proof = _registration(row, origin, read_public, installed)
        report_path = f"evidence/npm-{name.lstrip('@').replace('/', '-')}-{version}.json"
        data = encode(proof)
        require(files.setdefault(report_path, data) == data, "같은 패키지의 설치본과 근거가 다릅니다.")
        evidence = [reference("supplement", report_path, data), reference("ide", path, installed["package.json"]),
                    reference("review", CHECKS, raw)]
        for _, doc in row["links"]:
            evidence.append(reference("review", doc, read_review(doc)))
        finding = f"npm 원본 대조 기록과 설치 파일 {len(installed)}개가 모두 일치합니다. "
        if proof["registry_git_head"]:
            category = "게시 커밋 대조"
            count = len(proof["matched_blobs"])
            finding += (f"게시 커밋 {proof['registry_git_head'][:10]}에서 {count}개 파일의 Git 객체가 일치합니다. "
                        "저장소 최상위에 독립된 고지 파일이 없어 이후 커밋의 고지문을 별도 후보로 표시했습니다.")
            if name == "format":
                require([item["type"] for item in json.loads(installed["package.json"])["licenses"]] == ["MIT"],
                        "이전 형식의 라이선스 필드가 다릅니다.")
                finding += " licenses 배열에는 MIT가 있고 .npmignore는 게시 커밋에 없습니다."
            if name == "tr46":
                finding += " lib/mappingTable.json은 게시 커밋에 없습니다."
            action = {"format": "코드 머리말과 이후 고지문의 저작권 연도 차이를 원 저작자 기준으로 확인하세요.",
                      "tr46": "매핑 표를 만든 데이터의 버전과 별도 고지 조건을 확인하세요.",
                      "load-yaml-file": "설치본과 일치하는 다섯 파일에 이후 고지문을 사용할 근거를 확인하세요."}[name]
        else:
            category = "게시 커밋 미기재"
            finding += "레지스트리에 gitHead가 없습니다. " + origin["repository_check"]["basis"]
            action = "게시자에게 소스 버전과 원문 적용 범위를 확인하고 기록하세요. 고지 후보 " + proof["notice_candidate"][:10]
        rows.append(dict(name=f"{name} {version}", location=path, category=category,
                         finding=finding, action=action, evidence=evidence))
    require(versions == set(REGISTRY) and len(rows) == 11, "커밋 검토 대상이 다릅니다.")
    return rows
