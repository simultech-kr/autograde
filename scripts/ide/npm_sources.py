"""Read pinned Code-OSS dependencies without installing or executing them."""
from __future__ import annotations

import base64
from hashlib import new
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile

from verify_builtin_origins import _read_blobs, digest, require

GIT_SET = "f8a88d5359f19ec7fbf7d4dd8c073385dfcb47ff04b1973937844161b26d04e5"
MOCK = "extensions/microsoft-authentication/packageMocks/keytar/"
LOCK = re.compile(r"(?:extensions/(?:[a-z0-9_-]+/(?:server/)?)?)?package-lock\.json")
REGISTRY = re.compile(r"https://registry\.npmjs\.org/(?:@[a-z0-9.-]+/)?[a-z0-9.-]+/-/[a-z0-9.-]+\.tgz")
RAW_GIT = r"https://raw\.githubusercontent\.com/[\w.-]+/[\w.-]+/[0-9a-f]{40}/"
RAW_NOTICE = re.compile(RAW_GIT + r"(?:LICENSE(?:\.(?:txt|md))?|License\.md)")
RAW_SOURCE = re.compile(RAW_GIT + r"(?:(?:l10n/|src/ts/ssh(?:-tcp)?/)?(?:package\.json|README\.md)"
                       r"|src/ts/ssh(?:-tcp)?/LICENSE|version\.json|build\.js|index\.js|format(?:-min)?\.js"
                       r"|Readme\.md|readme\.md)")
NOTICE_FILES = {"LICENSE", "LICENSE.txt", "LICENSE.md", "ThirdPartyNoticeText.txt"}
PACKAGE_PINS = json.loads(Path(__file__).with_name("npm-0.5.34.sha256.json").read_bytes())


def split_location(manifest):
    prefix, sep, suffix = manifest.partition("node_modules/")
    lock = prefix + "package-lock.json"
    require(sep and LOCK.fullmatch(lock) and suffix.endswith("/package.json")
            and safe_path(suffix), "잠금 파일 경로를 확인하세요.")
    return lock, sep + suffix


def git_inputs(source, manifests):
    require((source / ".git").is_dir(), "Code-OSS Git 원본을 확인하세요.")
    paths = {split_location(p)[0] for p in manifests if "node_modules/" in p}
    paths.update({"cglicenses.json", MOCK + "package.json", MOCK + "index.js"})
    require(len(paths) == 22, "출처 파일 수가 다릅니다.")
    blobs = _read_blobs(source, paths, 1 << 20)
    pins = "".join(digest(blobs[p]) + "  " + p + "\n" for p in sorted(blobs))
    require(digest(pins.encode()) == GIT_SET, "출처 파일의 검사값이 다릅니다.")
    locks = {p: json.loads(raw)["packages"] for p, raw in blobs.items() if LOCK.fullmatch(p)}
    licenses = json.loads(re.sub(rb"(?m)^\s*//.*$", b"", blobs["cglicenses.json"]))
    return blobs, locks, licenses


def resolve(manifest, locks):
    lock, path = split_location(manifest)
    # A fixture inside a package is NOT a separate dependency of the same name.
    base, sep, inner = path.rpartition("node_modules/")
    match = re.fullmatch(r"((?:@[\w.-]+/)?[\w.-]+)/(.+)", inner)
    require(match, "패키지 경로가 잘못되었습니다.")
    name, relative = match.groups()
    record = locks[lock][base + sep + name]
    version = record["version"]
    owner = f"{name}@{version}"
    url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
    require(owner in PACKAGE_PINS and record["resolved"] == url and REGISTRY.fullmatch(url),
            "검증되지 않은 npm 패키지입니다.")
    return dict(owner=owner, lockfile=lock, source_sha256=PACKAGE_PINS[owner], url=url,
                integrity=record["integrity"], source_path=relative)


def safe_path(path):
    return ("\\" not in path and "\0" not in path
            and not any(p in {"", ".", ".."} for p in path.split("/")))


def cached(directory, sha, url, fetch, *, source_check=False):
    """Only request files pinned by the review. Never follow a mutable URL or redirect."""
    npm = REGISTRY.fullmatch(url)
    allowed = RAW_SOURCE.fullmatch(url) if source_check else npm or RAW_NOTICE.fullmatch(url)
    require(allowed and re.fullmatch("[a-f0-9]{64}", sha)
            and safe_path(url.removeprefix("https://")), "원본 주소와 SHA-256을 확인하세요.")
    limit = (32 << 20) if npm else (256 << 10)
    path = directory / (sha + (".tgz" if npm else ".txt"))
    if os.path.lexists(path):
        require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit,
                "캐시 파일 형식 오류")
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    else:
        require(fetch, "캐시에 원본이 없습니다. 최초 1회 --fetch를 사용하세요.")
        data = subprocess.run(["curl", "-q", "--fail", "--silent", "--show-error",
                               "--proto", "=https", "--max-time", "60", "--max-filesize",
                               str(limit), url], check=True, stdout=subprocess.PIPE, timeout=65).stdout
        require(0 < len(data) <= limit and digest(data) == sha, "내려받은 원본의 검사값이 다릅니다.")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(data)
    require(0 < len(data) <= limit and digest(data) == sha, "캐시 내용이 변경되었습니다.")
    return data


def unpack(raw, source):
    """Keep only hashes, selected texts and root metadata. Do not extract any paths."""
    hashes = source["integrity"].split()
    require(any(h.startswith("sha512-") for h in hashes) and digest(raw) == source["source_sha256"],
            "npm SHA-256 또는 SHA-512를 확인하세요.")
    for item in hashes:
        algorithm, expected = item.split("-", 1)
        require(algorithm in {"sha512", "sha1"} and new(algorithm, raw, usedforsecurity=False).digest()
                == base64.b64decode(expected, validate=True), "npm 검사값과 잠금 파일이 일치하지 않습니다.")
    hashes, texts = {}, {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        for number, entry in enumerate(archive, 1):
            path = entry.name.removeprefix("package/")
            require(number <= 20000 and entry.offset_data + entry.size <= 256 << 20
                    and entry.name.startswith("package/") and safe_path(path) and entry.isfile()
                    and not entry.issparse() and 0 <= entry.size <= 128 << 20 and path not in hashes,
                    "npm 압축 파일 구성 오류")
            content = archive.extractfile(entry).read()
            require(len(content) == entry.size, "npm 파일이 잘렸습니다.")
            hashes[path] = digest(content)
            if (path in NOTICE_FILES or path == "package.json" or path.lower() == "readme.md"
                    or source["owner"] == "format@0.2.2" and path == "format.js"):
                require(len(content) <= 1 << 20, "원문 크기를 확인하세요.")
                texts[path] = content
    package = json.loads(texts["package.json"])
    require(f"{package['name']}@{package['version']}" == source["owner"], "npm 패키지 정보가 다릅니다.")
    return hashes, texts, package


def readme_section(raw):
    """Preserve the exact bytes, including the original line endings, in the selected section."""
    start = re.search(rb"(?im)^#{2,4}\s+licen[cs]e[ \t]*\r?$|^\(The MIT License\)\r?$", raw)
    if not start:
        return None
    text = raw[start.start():]
    end = re.search(rb"(?m)^\[[^\r\n]+\]:", text)
    if end:
        text = text[:end.start()]
    if all(term in text.lower() for term in (b"copyright", b"permission is hereby granted",
                                              b"the software is provided", b"dealings in")):
        return text
    return None
