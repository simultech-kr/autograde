"""Reproduce the R10.49.17 web evidence addendum without modifying a release.

Offline operation uses a copy of the addendum as the source of the later
fontkit notice and rechecks every recorded digest against fixed receipts.
Only --online reads upstream data, in memory and from fixed public URLs.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import prepare_offline_classroom as offline
from scripts.prepare_offline_classroom import check, local, Stop


SUMS_SHA = "a26b2fbd6717f3bf0bdb76d808624b0bca9387382412c219035353f57c9b9882"
REVIEW_FILES = {
    "report.json": "91a85bf698ec27aa1a4f125fbd977c34cbea4ae06d78618c043a376a0c9d5b46",
    "evidence/next/input-origins.json": "e713bf32733394d205b81392215f3223600a84cfe402f921d6e0a0a68087a52e",
    "evidence/node/http-comparisons.json": "f1c4d92c0d67291cd53049d873828f259af75f367b0e17b717f2a9564363b8c4",
}
TARBALL = "npm/undici/undici-8.12.3.tgz"
PARENT_SHA = "e03fa2ed347527c915026c04810d3b9bcf9893a2176b314aa4c29c945612d18c"
HEAD = "ff9cc5e8556f488c045c884b4de367c5faed8522"
ADDED = "95c82ab48758f5ec6aa566b2d8fb0adaa6e8430f"
MOVED = "8db8d9d42ed65a7c83075bfd94abb16f5cc5034a"
FETCH_PATH = "lib/web/fetch/"
RAW = "https://raw.githubusercontent.com"
API = "https://api.github.com/repos"
FETCH_DIR = f"{API}/nodejs/undici/contents/{FETCH_PATH[:-1]}?ref={HEAD}"
FETCH_BASE = f"{RAW}/nodejs/undici/{HEAD}/{FETCH_PATH}"
UNDICI_REGISTRY = "https://registry.npmjs.org/undici/8.12.3"
# Digests of the complete upstream directory at HEAD, including the notice.
FETCH = {
    "LICENSE": "a21d6c8d3fc631198b97e57584697f7f9c37805c71c6cf9a12e4442b40394b88",
    "body.js": "d14c9cf426f78a0ef5f9ea07e896e777da55d545b032120fd81f5e2ed06b9352",
    "constants.js": "2e0f11d1ba87ce83219dff50325be48704931af5cd03a749fe710590bfd5bfb5",
    "data-url.js": "9f820a24256840c477d8f0630f9fae813f826e7644355933bb8ab66a59058a34",
    "formdata-parser.js": "51c6f86a8389d0db242c8d6f82f70c1f7b5c35373044ecaff69d9ab5331f22a0",
    "formdata.js": "f1bc0c3e92ac8639f632d2b79e5502165cdfb273725dba197ea692aedd8a44fa",
    "global.js": "6b38813b82ec8d5002009640515d35f83ab96d4f8e0066d71fae89324079a289",
    "headers.js": "3a581380ced63ee942d4fa87a1c73eacb4e44d456b35d4c0e696e595126d89eb",
    "index.js": "e3cc1063bb3bb8353f918d2b1c54b8d6991a71b06c4278959f0c2ef412a433b1",
    "request.js": "63fb5c976978e2b0f23b1064888c4775f9889a28e2422e0b2e1daa123c4420ac",
    "response.js": "851520e91226ecfc8421037b6c5a894c3b7a91013e9988d74a32f08cb3ae94ad",
    "util.js": "54b66da9dcf0e52fe761700bc5008b4bd2cb7ffe4490f6634c59ce7208505b44",
}
FONT_HEAD = "bd386c393cbe7e247c382e2afb1bf25b39f4549b"
FONT_LATER = "d65a577ea30bfce9ce84dc8045860b2abbc1968b"
FONT_COMPARE = f"{API}/foliojs/fontkit/compare/{FONT_HEAD}...{FONT_LATER}"
FONT_URL = f"{RAW}/foliojs/fontkit/{FONT_LATER}/LICENSE"
FONT_SHA = "cf22b8198f0886a8d4626121579114f23141070e1fceab02ab3c1c361e163440"
FONT_FILE = "fontkit-LICENSE.txt"
COMMENT = "https://github.com/foliojs/fontkit/pull/300#issuecomment-7012715374"
COMMENT_API = f"{API}/foliojs/fontkit/issues/comments/7012715374"
COMMENT_SHA = "946e69d6b071af68d9971aceb071ebc9b786a1bfe59e4e363ec6f1ad8f09e810"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(data, expected, label):
    check(digest(data) == expected, f"{label} SHA-256 불일치")
    return data


def fetch_files(package):
    pinned(package, PARENT_SHA, TARBALL)
    prefix = "package/" + FETCH_PATH
    files = {}
    with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as archive:
        for member in archive:
            if member.name.startswith(prefix):
                name = member.name[len(prefix):]
                check(name in FETCH and name not in files and member.isfile(), "fetch 파일 구성 불일치")
                files[name] = pinned(archive.extractfile(member).read(), FETCH[name], name)
    check(files.keys() == FETCH.keys(), "fetch 파일 누락")
    return files


def inspect_local(review, bundles):
    inputs = {path: json.loads(pinned(local(review / path, 2 << 20), sha, path))
              for path, sha in REVIEW_FILES.items()}
    report = inputs["report.json"]
    archives = report["dependency_archives"]
    check(report["release"] == "R10.49.17" and len(archives) == 4, "검토판과 설치 묶음을 확인하세요.")
    font = inputs["evidence/next/input-origins.json"]["fontkit@2.0.2"]
    check(font["repository"]["base"] == f"{RAW}/foliojs/fontkit/{FONT_HEAD}/", "fontkit 출처 불일치")
    fetch = next(row for row in inputs["evidence/node/http-comparisons.json"]
                 if row["name"] == "undici/lib/web/fetch")
    check(fetch["parent"] == PARENT_SHA and fetch["fetch_sha256"] == FETCH["index.js"]
          and fetch["evidence"] == FETCH["LICENSE"], "fetch 비교 자료 불일치")
    notice_path = fetch["notices"][0]["file"]
    notice = pinned(local(review / notice_path, 1 << 16), FETCH["LICENSE"], notice_path)
    package = None
    for path, sha in sorted(archives.items()):
        with offline._input(bundles / path, offline.MAX_BUNDLE) as stream:
            check(hashlib.file_digest(stream, "sha256").hexdigest() == sha, f"{path} SHA-256 불일치")
            stream.seek(0)
            with zipfile.ZipFile(stream) as archive:
                check(archive.namelist().count(TARBALL) == 1, f"{path} undici 파일 구성 불일치")
                current = pinned(archive.read(TARBALL), PARENT_SHA, path)
                check(package is None or package == current, "설치 묶음 간 undici 불일치")
                package = current
    files = fetch_files(package)
    check(files["LICENSE"] == notice, "fetch 고지문 불일치")
    return files, {
        "schema": "institution-web-supplement-v1", "release": report["release"],
        "production_approved": False, "publisher_verified": False, "license_review_complete": False,
        "review_files_sha256": REVIEW_FILES, "dependency_archives": archives,
        "fetch": {
            "package_path": TARBALL, "package_sha256": PARENT_SHA, "git_commit": HEAD,
            "registry": UNDICI_REGISTRY, "path": FETCH_PATH, "listing": FETCH_DIR,
            "source_base": FETCH_BASE, "files_sha256": FETCH, "review_notice": notice_path,
            "notice_added": f"{RAW}/nodejs/undici/{ADDED}/lib/fetch/LICENSE",
            "notice_moved": f"{RAW}/nodejs/undici/{MOVED}/{FETCH_PATH}LICENSE",
            "independent_version": None, "scope": "embedded-tree-only",
        },
        "fontkit": {
            "input_sha256": font["archive"], "registry": font["repository"]["registry"],
            "input_git_commit": FONT_HEAD, "notice_git_commit": FONT_LATER,
            "comparison": FONT_COMPARE, "commits_ahead": 70, "scope": "later-reference-only",
            "notice_file": FONT_FILE, "notice_url": FONT_URL, "notice_sha256": FONT_SHA,
            "comment": COMMENT, "comment_body_sha256": COMMENT_SHA, "comment_author": "blikblum",
        },
    }


def download(url):
    # No shell, redirects, credentials, curlrc, repository checkout or npm scripts.
    return subprocess.run(["curl", "--disable", "--fail", "--silent", "--show-error",
                           "--proto", "=https", "--max-filesize", "4194304", "--max-time", "45", url],
                          check=True, stdout=subprocess.PIPE).stdout


def upstream(files, evidence):
    """Optional fresh comparison. No unverified URL comes from the network."""
    def query(url):
        return json.loads(download(url))

    def change(repo, commit, path, status):
        doc = query(f"{API}/{repo}/commits/{commit}")
        matches = [item for item in doc["files"] if item["filename"] == path]
        check(doc["sha"] == commit and len(matches) == 1 and matches[0]["status"] == status,
              f"{path} 변경 이력 불일치")
        return matches[0]

    check(query(UNDICI_REGISTRY)["gitHead"] == HEAD, "undici Git 커밋 불일치")
    listing = query(FETCH_DIR)
    check(len(listing) == len(FETCH) and {x["name"] for x in listing if x["type"] == "file"} == FETCH.keys(),
          "fetch 저장소 목록 불일치")
    for name, data in files.items():
        check(download(FETCH_BASE + name) == data, f"fetch 원본 불일치 {name}")
    change("nodejs/undici", ADDED, "lib/fetch/LICENSE", "added")
    move = change("nodejs/undici", MOVED, FETCH_PATH + "LICENSE", "renamed")
    check(move["changes"] == 0 and move["previous_filename"] == "lib/fetch/LICENSE", "fetch 이동 이력 불일치")
    for key in ("notice_added", "notice_moved"):
        check(download(evidence["fetch"][key]) == files["LICENSE"], "fetch 고지문 이력 불일치")

    font = evidence["fontkit"]
    check(query(font["registry"])["gitHead"] == FONT_HEAD, "fontkit Git 커밋 불일치")
    compare = query(FONT_COMPARE)
    check(compare["status"] == "ahead" and compare["ahead_by"] == font["commits_ahead"]
          and compare["behind_by"] == 0 and compare["merge_base_commit"]["sha"] == FONT_HEAD,
          "fontkit 후속 커밋 불일치")
    change("foliojs/fontkit", FONT_LATER, "LICENSE", "added")
    comment = query(COMMENT_API)
    check(comment["html_url"] == COMMENT and comment["user"]["login"] == font["comment_author"]
          and comment["author_association"] == "MEMBER" and digest(comment["body"].encode()) == COMMENT_SHA,
          "fontkit 저장소 답변 변경")
    return download(FONT_URL)


def render(evidence, notice):
    pinned(notice, FONT_SHA, FONT_FILE)
    readme = f"""# R10.49.17 웹 구성요소 출처 대조

기관 검토판 v2에 덧붙이는 자료입니다. 기존 검토판 및 설치 묶음은 그대로 유지합니다.

## undici에 포함된 fetch

표준판과 Google 선택판의 Mac·Ubuntu 설치 묶음 네 개에서 같은 undici 보관 파일을 확인했습니다.
`lib/web/fetch/`의 JavaScript 11개와 고지문 한 개가 [저장소의 해당 커밋](https://github.com/nodejs/undici/tree/{HEAD}/{FETCH_PATH})과 바이트 단위로 일치합니다.
[고지문 추가](https://github.com/nodejs/undici/commit/{ADDED})와 [경로 이동](https://github.com/nodejs/undici/commit/{MOVED}) 전후 원문도 같습니다.
원문은 기존 검토판의 `{evidence["fetch"]["review_notice"]}`에 있습니다.
내장 소스의 기준은 이 Git 커밋입니다. 독립 패키지의 버전은 확정하지 않았습니다.

## @next/font의 fontkit 입력 자료

기존 검토판에서 확인한 [입력 커밋](https://github.com/foliojs/fontkit/tree/{FONT_HEAD})에는 별도 LICENSE 파일이 없습니다.
`{FONT_FILE}`은 [70개 커밋 뒤 추가된 고지문](https://github.com/foliojs/fontkit/commit/{FONT_LATER})의 원문입니다.
[저장소 구성원의 답변]({COMMENT})은 이전 릴리스의 MIT 표기를 설명합니다.
후속 고지문을 당시 배포본에 포함된 원문으로 취급하지 마세요. 적용 범위와 dfa, brotli, @swc/helpers 등 다른 구성요소는 별도 검토가 필요합니다.

## 다시 확인하는 방법

이 폴더에서 `shasum -a 256 -c SHA256SUMS`로 파일을 확인하세요.
`evidence.json`에는 대조 경로와 파일별 SHA-256, 공개 출처가 있습니다.
오프라인 검사는 기존 검토판과 설치 묶음을 고정된 대조 기록과 비교합니다. 공개 저장소를 다시 조회하려면 검사기에 `--online`을 지정하세요.
이 자료는 라이선스 검토 완료나 배포 승인을 의미하지 않습니다.
"""
    result = {"README.md": readme.encode(), FONT_FILE: notice,
              "evidence.json": (json.dumps(evidence, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()}
    result["SHA256SUMS"] = "".join(f"{digest(result[key])}  {key}\n" for key in sorted(result)).encode()
    return result


def verify(folder, expected):
    check({p.name for p in folder.iterdir()} == expected.keys(), "보충 자료 파일 목록 불일치")
    for name, data in expected.items():
        check(local(folder / name, 1 << 20) == data, f"보충 자료 불일치 {name}")


def build(review, bundles, *, sources=None, online=False):
    check(online != (sources is not None), "보충 자료 폴더 또는 공개 출처 확인 중 하나를 선택하세요.")
    files, evidence = inspect_local(review, bundles)
    notice = upstream(files, evidence) if online else local(sources / FONT_FILE, 1 << 16)
    result = render(evidence, notice)
    pinned(result["SHA256SUMS"], SUMS_SHA, "SHA256SUMS")
    if sources is not None:
        verify(sources, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--offline", required=True, type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--sources", type=Path)
    source.add_argument("--online", action="store_true")
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--check", type=Path)
    operation.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not (args.online or args.sources or args.check):
        parser.error("--output에는 --sources 또는 --online이 필요합니다.")
    sources = None if args.online else args.sources or args.check
    if args.output:
        dest = offline._new(args.output)
        for parent in (args.review, args.offline, sources):
            check(parent is None or not dest.is_relative_to(parent.resolve()), "원본 폴더 밖에 새 경로를 지정하세요.")
    result = build(args.review, args.offline, sources=sources, online=args.online)
    if args.output:
        dest.mkdir(mode=0o700)
        for name, data in result.items():
            with (dest / name).open("xb") as stream:
                stream.write(data)
        verify(dest, result)
    elif args.check != sources:
        verify(args.check, result)
    print(digest(result["SHA256SUMS"]), " SHA256SUMS")


if __name__ == "__main__":
    try:
        main()
    except (Stop, OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"보충 자료 검증 중단. {error}") from error
