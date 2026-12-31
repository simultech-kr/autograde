"""Collect bounded text evidence for the exact SWC crate set selected by R10.49.16.

Network access is opt-in via --collect-inputs. Do not build packages, follow
redirects, unpack archive paths to disk or infer rights from a declaration.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
import json
import os
from pathlib import Path
import re
import ssl
import sys
import tarfile
import tempfile
import time
import tomllib
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener
import zlib

MIB = 1 << 20
LOCK = "8b1119e0e003b16e508a62a86db38401200a382c63c5113da5500e42a59f5670"
RECEIPT = "332f79488f770f30f34c3a2dd6c5b754a55276445687219040431a1effb175e6"
NOTICE = re.compile(r"(?:licen[cs]e|unlicen[cs]e|copying|copyright|notice|patents)(?:[._ -].+)?", re.I)
ROOTS = {
    "browserslist/browserslist-rs": ("LICENSE",),
    "bytecodealliance/wasm-tools": ("LICENSE-MIT", "LICENSE-APACHE", "LICENSE-Apache-2.0_WITH_LLVM-exception"),
    "bytecodealliance/wasmtime": ("LICENSE",),
    "dudykr/ddbase": ("LICENSE",),
    "etemesi254/zune-image": ("LICENSE.md", "LICENSE-ZLIB"),
    "facebook/react": ("LICENSE",),
    "napi-rs/napi-rs": ("LICENSE",),
    "parcel-bundler/source-map": ("LICENSE",),
    "swc-project/plugins": ("LICENSE",),
    "swc-project/swc": ("LICENSE",),
}
LOOKUP = {"cranelift-assembler-x64": "bytecodealliance/wasmtime", "zune-core": "etemesi254/zune-image"}


def _digest(data):
    return sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _check_lock(crates):
    _require(_digest(_canonical(crates)) == LOCK, "SWC의 crate 버전 및 원본 체크섬 목록이 다릅니다.")
    for key, pin in crates.items():
        _require(key == f"{pin['name']}-{pin['version']}" and re.fullmatch(r"[A-Za-z0-9_-]+", pin["name"])
                 and re.fullmatch(r"[A-Za-z0-9.+-]+", pin["version"])
                 and re.fullmatch(r"[a-f0-9]{64}", pin["checksum"]), "crate 식별자를 확인하세요.")


def _url(pin):
    return f"https://static.crates.io/crates/{pin['name']}/{pin['name']}-{pin['version']}.crate"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("crate 다운로드 경로 변경을 거부했습니다.")


class _TooLarge(ValueError):
    pass


def _fetch(url, context, limit=8 * MIB):
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=context))
    with opener.open(url, timeout=15) as response:
        _require(response.status == 200 and response.geturl() == url, "잘못된 원본 응답입니다.")
        size = response.getheader("Content-Length")
        if size and int(size) > limit:
            raise _TooLarge
        payload = response.read(limit)
        if not size and len(payload) == limit:
            raise _TooLarge
        _require(not size or len(payload) == int(size), "압축 파일의 크기가 다릅니다.")
        return payload


def _parse(pin, payload):
    """The exact checksum must be known before even reading an archive header."""
    _require(_digest(payload) == pin["checksum"], "crate 원본의 체크섬이 다릅니다.")
    if len(payload) > 8 * MIB:
        raise _TooLarge
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    data = inflater.decompress(payload, 64 * MIB)
    if not inflater.eof:
        raise _TooLarge
    _require(not inflater.unused_data, "crate 압축 파일 끝을 확인하세요.")
    root = f"{pin['name']}-{pin['version']}/"
    selected, seen = {}, set()
    with tarfile.open(fileobj=BytesIO(data), mode="r:") as archive:
        for entry in archive:
            if entry.isdir():
                continue
            name = entry.name.removeprefix(root)
            _require(name != entry.name and name not in seen and len(name) <= 512 and "\\" not in name
                     and all(part not in ("", ".", "..") for part in name.split("/"))
                     and name.isprintable() and len(seen) < 16384, "crate 경로 또는 파일 수를 확인하세요.")
            seen.add(name)
            readme = root == "qstring-0.7.2/" and name == "README.md"
            if (name not in ("Cargo.toml", "Cargo.toml.orig", ".cargo_vcs_info.json") and not readme
                    and not NOTICE.fullmatch(name.rsplit("/", 1)[-1])):
                continue
            _require(entry.isfile() and not entry.issparse(), "원문은 일반 파일이어야 합니다.")
            if entry.size > MIB or len(selected) >= 128:
                raise _TooLarge
            raw = archive.extractfile(entry).read(entry.size + 1)
            _require(len(raw) == entry.size and b"\0" not in raw, "잘못된 원문입니다.")
            if raw.decode("utf-8").strip():
                selected[name] = raw
    manifest = selected.pop("Cargo.toml")
    original = selected.pop("Cargo.toml.orig", None)
    vcs = selected.pop(".cargo_vcs_info.json", None)
    excerpts = {}
    if "README.md" in selected:
        raw = selected["README.md"]
        _require(_digest(raw) == "2ba8935b27270fd4faa652ee6a5c105dbf9a8484774de5654ce69b3e8fcb7d4a",
                 "qstring README를 확인하세요.")
        start = raw.index(b"### MIT License")
        selected["README.md"] = raw[start:]
        excerpts["README.md"] = dict(start=start, end=len(raw), sha256=_digest(raw))
    package = tomllib.loads(manifest.decode("utf-8"))["package"]
    _require((package["name"], package["version"]) == (pin["name"], pin["version"]),
             "Cargo.toml 이름 또는 버전이 다릅니다.")
    declared = package.get("license", "")
    reference = package.get("license-file", "")
    _require(all(isinstance(x, str) and len(x) <= 512 and x.isprintable() for x in (declared, reference)),
             "Cargo.toml 고지 항목을 확인하세요.")
    origins = {name: f"notices/{_digest(blob)}.txt" for name, blob in selected.items()}
    files = {origins[name]: blob for name, blob in selected.items()}
    status = "verified" if files and (not reference or reference.removeprefix("./") in origins) else "missing-text"
    if status == "verified" and not (declared or reference):
        status = "missing-declaration"
    item = dict(**pin, url=_url(pin), status=status, license=declared, license_file=reference,
                manifest_sha256=_digest(manifest), origins=origins, files=sorted(files), references=[])
    if excerpts:
        item["excerpts"] = excerpts
    if status == "missing-text" and original and vcs:
        item["vcs"] = _origin(package, vcs, original)
    return item, files


def _origin(package, vcs, original):
    source = json.loads(vcs)
    path, commit = source.get("path_in_vcs", ""), source["git"]["sha1"]
    _require(re.fullmatch("[0-9a-f]{40}", commit) and
             (not path or all(re.fullmatch("[a-zA-Z0-9_-]+", part) for part in path.split("/"))),
             "crate에 포함된 저장소 위치를 확인하세요.")
    repo = package.get("repository", "").removeprefix("https://github.com/").split("/tree/")[0].removesuffix(".git")
    github = repo or LOOKUP.get(package["name"], "")
    _require(github in ROOTS, "검토 대상 밖의 저장소입니다.")
    return dict(repo=github, declared=bool(repo), commit=commit, dirty=source["git"].get("dirty", False),
                path=path, original_manifest_sha256=_digest(original), metadata_sha256=_digest(vcs))


@lru_cache(maxsize=128)
def _public(url, context):
    try:
        return _fetch(url, context, MIB)
    except (ValueError, OSError, HTTPException):
        return b""


def _references(item, files, context):
    """Identify root-level references separately. Never upgrade a crate's own notice status."""
    info = item["vcs"]
    base = f"https://raw.githubusercontent.com/{info['repo']}/{info['commit']}/"
    manifest = base + (info["path"] + "/" if info["path"] else "") + "Cargo.toml"
    info["manifest_url"] = manifest
    info["manifest_matches"] = _digest(_public(manifest, context)) == info["original_manifest_sha256"]
    info["reference_origins"] = {}
    if not info["manifest_matches"]:
        return
    for name in ROOTS[info["repo"]]:
        raw = _public(base + name, context)
        if not raw.strip() or b"\0" in raw:
            continue
        raw.decode("utf-8")
        path = f"references/{_digest(raw)}.txt"
        info["reference_origins"][base + name] = path
        files[path] = raw
    item["references"] = sorted(set(info["reference_origins"].values()))


def _download(pin, context):
    for attempt in range(2):
        try:
            item, files = _parse(pin, _fetch(_url(pin), context))
            if "vcs" in item:
                _references(item, files, context)
            return item, files
        except _TooLarge:
            reason = "over-limit"
            break
        except (OSError, HTTPException):
            reason = "unavailable"
            if not attempt:
                time.sleep(0.75)
        except (KeyError, TypeError, ValueError, tarfile.TarError, zlib.error):
            reason = "unverified"
            break
    return dict(**pin, url=_url(pin), license="", files=[], origins={}, references=[], status=reason), {}


def _save(crates, folder):
    _check_lock(crates)
    _require(folder.absolute() == folder.resolve() and not os.path.lexists(folder) and folder.parent.is_dir(),
             "기존 자료와 겹치지 않는 새 폴더를 지정하세요.")
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    index = {}
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "crates"
        (stage / "notices").mkdir(parents=True, mode=0o700)
        (stage / "references").mkdir(mode=0o700)
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = pool.map(lambda pin: _download(pin, context), crates.values())
            for name, (row, files) in zip(crates, jobs, strict=True):
                index[name] = row
                for path, data in files.items():
                    if not (stage / path).exists():
                        (stage / path).write_bytes(data)
        raw = _canonical(index)
        (stage / "index.json").write_bytes(raw)
        _require(not os.path.lexists(folder), "새 경로를 사용하세요.")
        stage.rename(folder)
    return dict(entries=len(index), receipt_sha256=_digest(raw), matches_review=_digest(raw) == RECEIPT,
                counts=dict(Counter(r["status"] for r in index.values())))


def _verified(path, pin):
    _require(path.absolute() == path.resolve() and path.is_file() and path.stat().st_nlink == 1,
             "검토 원본은 일반 파일이어야 합니다.")
    with path.open("rb") as stream:
        data = stream.read(MIB + 1)
    _require(0 < len(data) <= MIB and _digest(data) == pin, "crate 첨부 원본 해시가 다릅니다.")
    return data


def collect(crates: dict, source: Path) -> tuple[dict, dict[str, bytes]]:
    """Verify the fixed receipt before using any path. Never fall back to the network."""
    _check_lock(crates)
    index = json.loads(_verified(source / "index.json", RECEIPT))
    _require(index.keys() == crates.keys(), "crate 검토 항목이 다릅니다.")
    files = {}
    for key, row in index.items():
        _require(all(row[k] == val for k, val in crates[key].items()) and row["url"] == _url(crates[key]),
                 "crate 원본과 검토 기록이 다릅니다.")
        _require(row["files"] == sorted(set(row["origins"].values())) and
                 row["references"] == sorted(set(row.get("vcs", {}).get("reference_origins", {}).values())),
                 "crate 원문과 저장소 참조의 대응 관계를 확인하세요.")
        for group, code in (("notices", "files"), ("references", "references")):
            for name in row[code]:
                match = re.fullmatch(group + r"/([a-f0-9]{64})\.txt", name)
                _require(match, "crate 원문 위치를 확인하세요.")
                if name not in files:
                    files[name] = _verified(source / name, match[1])
    return index, files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crates", type=Path, required=True)
    parser.add_argument("--collect-inputs", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(_save(json.loads(args.crates.read_bytes()), args.collect_inputs), sort_keys=True))
