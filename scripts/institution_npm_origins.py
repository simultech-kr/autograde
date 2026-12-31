"""Offline supplemental texts for seven npm artifacts missing a direct notice.

Build from hash-pinned cached upstream sources and actual npm tarballs. The
reviewed input is the dependency lock, not the approval of a previous release.
Callers join exclusively on (name, version, integrity). Empty texts for
client-only are intentional. No download, npm execution or signature approval.
"""
from __future__ import annotations

import argparse
from base64 import b64decode, b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

if __package__:
    from . import build_portal_package_review as portal
    from .installation_review.kit import _read
    from .prepare_offline_classroom import LOCK_PINS
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from scripts import build_portal_package_review as portal
        from scripts.installation_review.kit import _read
        from scripts.prepare_offline_classroom import LOCK_PINS
    finally:
        sys.path.pop(0)


NAME = "Autograde-Npm-Origins.zip"
PIN = "21eaea949cad51c269612ff0212a43af02b9ee6169c6ee9330eb83312ad8c606"
LOCK = Path(__file__).resolve().parents[1] / "web/package-lock.json"
_PLATFORMS = {
    "mac": ("macos-arm64.zip", "ad930763b119d9cdbce7cc2d75916218b66ae71187cb26726a0756864d4db3cc"),
    "linux-x64": ("ubuntu-amd64.zip", "81df05d92112b8e20146d68c7b6a346adbace2110f53fd080d4d9918c0335a2c"),
}
_ORIGINS = portal.origins
_require = _ORIGINS._require
# A version list is evidence for the comparison, never a notice.
_TEXTS = {k: {file: title for file, title in texts if file != "vips-versions"}
          for k, texts in _ORIGINS.PUBLISH.items()}


def _json(raw):
    return json.loads(raw, object_pairs_hook=_ORIGINS._unique)


def _publication(key, name, spec, sources):
    info = _json(sources[key + ".json"])
    dist = info["dist"]
    _require((info["name"], info["version"], info["license"], dist["integrity"], dist["tarball"]) ==
             (name, spec["version"], spec["license"], spec["integrity"], spec["resolved"]),
             "공개된 npm 정보와 설치 잠금 파일이 다릅니다.")
    if key in ("sx", "vips"):
        _require(info.get("gitHead") == _ORIGINS.COMMITS[key], "공개 소스와 배포 버전이 다릅니다.")
    if key in portal.SIGNED:
        # Compare the archived subject to these bytes. No live Sigstore check.
        attestation, = [a for a in _json(sources[key + ".att"])["attestations"]
                        if a["predicateType"] == "https://slsa.dev/provenance/v1"]
        statement = _json(b64decode(attestation["bundle"]["dsseEnvelope"]["payload"], validate=True))
        subject, = statement["subject"]
        _require(subject["digest"]["sha512"] == b64decode(spec["integrity"][7:], validate=True).hex(),
                 "보관된 배포 기록의 npm 파일과 다릅니다.")


def _package(bundle, name, spec):
    filename = f"npm/{name}/{name.split('/')[-1]}-{spec['version']}.tgz"
    _require(bundle.namelist().count(filename) == 1 and 0 < bundle.getinfo(filename).file_size <= 48 << 20,
             "오프라인 npm 파일 구성과 크기를 확인하세요.")
    data = bundle.read(filename)
    _require("sha512-" + b64encode(sha512(data).digest()).decode() == spec["integrity"],
             "오프라인 npm 파일의 SHA-512가 다릅니다.")
    return data


def _bundle(files):
    # Stored, ordered entries avoid zlib-version-dependent output.
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, data)
    return output.getvalue()


def prepare(cache: Path, offline: Path, *, lock: Path | None = None) -> bytes:
    """Rebuild from the reviewed lock, notice-r146/rebuild and python-offline-1049-3/google."""
    lock_hash = LOCK_PINS["package-lock.json"]
    try:
        reviewed = _ORIGINS._pinned(LOCK if lock is None else lock, lock_hash)
    except (OSError, ValueError) as exc:
        raise ValueError(f"--lock으로 검토 당시의 package-lock.json 원본을 지정하세요. SHA-256 {lock_hash}") from exc
    specs = _json(reviewed)["packages"]
    files, rows, references = {}, {}, {}
    for host, (filename, pin) in _PLATFORMS.items():
        catalog = portal._catalog(host)
        sources = {k: _ORIGINS._pinned(cache / host / k, ref["sha256"]) for k, ref in catalog.items()}
        references[host] = catalog
        packages = {}
        with ZipFile(BytesIO(_ORIGINS.base._pinned(offline / filename, pin, 112 << 20))) as archive:
            for key, name in portal._names(host).items():
                spec = specs["node_modules/" + name]
                _publication(key, name, spec, sources)
                raw = _package(archive, name, spec)
                packages[key] = _ORIGINS._members(raw, key)
                if key == "next":
                    continue  # Used only to compare the monorepo text and client-only copy.
                row = dict(name=name, version=spec["version"], integrity=spec["integrity"],
                           tarball=spec["resolved"], sha256=sha256(raw).hexdigest(), sources=sorted(_TEXTS[key]))
                _require(rows.setdefault(name, row) == row, "두 환경의 공통 npm 파일이 다릅니다.")
        _ORIGINS._check_packages(packages, sources)
        for texts in _TEXTS.values():
            for key in texts:
                _require(files.setdefault(f"{key}.txt", sources[key]) == sources[key], "환경별 고지 원문이 다릅니다.")
    meta = dict(schema="autograde.npm-origins.v1", package_lock_sha256=lock_hash, platforms=_PLATFORMS,
                catalog=references, packages=rows, production_approved=False, license_review_complete=False,
                signature_checked=False, notes=[
                    "현재 npm 잠금 파일과 두 운영체제용 패키지의 SHA-512를 대조했습니다. 보충 원문은 개별 검토용입니다.",
                    "Next.js 저장소 고지는 env와 SWC 패키지의 직접 고지가 아닙니다. 참조 문서와 적용 범위를 검토하세요.",
                    "client-only는 Next.js 내 사본과 파일 3개가 같지만 저작권 고지 원문을 확인하지 못했습니다.",
                    "과거의 서명 또는 배포 승인을 승계하지 않습니다."])
    files["origins.json"] = (json.dumps(meta, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    return _bundle(files)


def collect(source: Path) -> dict[tuple[str, str, str], dict[str, bytes]]:
    """Authenticate before parsing. Return exact texts, never check sheets or manifests."""
    raw = _read(source, 256 << 10)
    _require(sha256(raw).hexdigest() == PIN, "npm 보충 원문 ZIP의 검증값이 다릅니다.")
    result = {}
    with ZipFile(BytesIO(raw)) as bundle:
        wanted = {"origins.json"} | {key + ".txt" for items in _TEXTS.values() for key in items}
        _require(sorted(bundle.namelist()) == sorted(wanted) and all(0 < e.file_size <= 64 << 10
                 for e in bundle.infolist()), "npm 보충 원문 파일 구성을 확인하세요.")
        meta = _json(bundle.read("origins.json"))
        _require(meta["schema"] == "autograde.npm-origins.v1" and meta["signature_checked"] is False
                 and meta["platforms"] == {host: list(pair) for host, pair in _PLATFORMS.items()}
                 and meta["package_lock_sha256"] == LOCK_PINS["package-lock.json"]
                 and meta["license_review_complete"] is False and meta["production_approved"] is False,
                 "npm 보충 자료의 대상과 검토 범위를 확인하세요.")
        for host in _PLATFORMS:
            catalog = portal._catalog(host)
            _require(meta["catalog"][host] == catalog, "보충 원문 출처가 다릅니다.")
            for key, name in portal._names(host).items():
                if key == "next":
                    continue
                item = meta["packages"][name]
                version = catalog[key + ".json"]["url"].rsplit("/", 1)[-1]
                ref = _reference(item, name, version, key)
                notices = {}
                for file, title in _TEXTS[key].items():
                    data = bundle.read(file + ".txt")
                    _require(sha256(data).hexdigest() == catalog[file]["sha256"], "npm 고지 원문이 다릅니다.")
                    notices[title] = data
                result[ref] = notices
        _require(len(result) == len(meta["packages"]) == 7, "보충 자료의 대상 패키지를 확인하세요.")
    return result


def _reference(item, name, version, key):
    _require(item["name"] == name and item["version"] == version and item["sources"] == sorted(_TEXTS[key])
             and item["integrity"].startswith("sha512-")
             and len(b64decode(item["integrity"][7:], validate=True)) == 64,
             "패키지 이름·검증값·원문 연결을 확인하세요.")
    return name, version, item["integrity"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("cache", "offline", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--lock", type=Path, help="검토 당시의 package-lock.json 원본 (기본값 web/package-lock.json)")
    args = parser.parse_args(argv)
    try:
        data = prepare(args.cache, args.offline, lock=args.lock)
        if sha256(data).hexdigest() != PIN:
            parser.error("재생성한 npm 보충 자료의 SHA-256이 다릅니다.")
        with args.output.open("xb") as stream:
            stream.write(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(PIN, args.output.name)


if __name__ == "__main__":
    main()
