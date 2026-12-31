"""Reproduce the partial CycloneDX and notice supplement for an institution web build.

  python3.12 -ISB scripts/institution_semver_inventory.py --offline DEPENDENCIES.zip \
    --candidate CANDIDATE [--kit INSTITUTION.tar.gz] [--web INSTALLED_WEB] \
    --output NEW.zip

Use --check instead of --output to regenerate and compare. Inputs are read
without extraction, package hooks, network or mutation. With --web, compare
every installed next and standalone semver file to the expected tree too.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import institution_inventory as inventory
from scripts import next_semver_rebuild as rebuild
from scripts import prepare_offline_classroom as offline
from scripts.classroom_maintenance import FEEDBACK, PORTAL, RECEIPT
from scripts.classroom_web_policy import PRACTICE
from scripts.classroom_coaching_policy import COACHING
from scripts.prepare_python_feedback_update import OPENING
from scripts.prepare_python_readiness_update import DELIVERY, READINESS
from scripts.institution_babel_addendum import NEXT_SHA256, TARBALL
from scripts.institution_inventory import checksums, encode
from scripts.maintenance_notices import PACKS
from scripts.next_semver_rebuild import digest, require


EMBEDDED = "next/dist/compiled/semver"
STANDALONE = "npm/semver/semver-7.8.6.tgz"
LOCK = offline.LOCK_4918
NOTICES = ("next/license.md", "semver/LICENSE", EMBEDDED + "/LICENSE")
STANDALONE_KITS = {"R10.49.21": OPENING, "R10.49.22": READINESS, "R10.49.23": DELIVERY,
                   "R10.49.28": RECEIPT, "R10.49.29": PORTAL, "R10.49.30": FEEDBACK,
                   "R10.49.31": PRACTICE, "R10.49.32": COACHING}
SOURCES = {
    "next": (TARBALL, NEXT_SHA256, rebuild.NEXT_SRI, "16.4.6", "MIT"),
    "semver": (STANDALONE, rebuild.INPUTS[rebuild.NPM + "semver/-/semver-7.8.6.tgz"],
               rebuild.SEMVER_SRI, "7.8.6", "ISC"),
}


def _inspect(name, data, hashes, notices):
    """Only pinned registry bytes reach the tar reader. No archive paths are written."""
    _, pin, sri, version, declared = SOURCES[name]
    require(digest(data) == pin and sri == "sha512-" + b64encode(sha512(data).digest()).decode(),
            "공식 npm 원본과 무결성 값이 다릅니다.")
    manifest = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as archive:
        for entry in archive:
            root, _, file = entry.name.partition("/")
            key = name + "/" + file
            require(root == "package" and entry.isfile() and not entry.issparse()
                    and 0 <= entry.size <= 8 << 20 and key not in hashes and "\\" not in file
                    and all(p not in ("", ".", "..") for p in file.split("/")), "npm 파일 목록을 확인하세요.")
            raw = archive.extractfile(entry).read()
            hashes[key] = digest(raw)
            if key in NOTICES:
                notices[key] = raw
            if file == "package.json":
                manifest = json.loads(raw)
    require(manifest["name"] == name and manifest["version"] == version and manifest["license"] == declared,
            "npm 이름, 버전 또는 라이선스 선언을 확인하세요.")


def inputs(bundle, candidate, pin=None):
    files = rebuild.candidate(candidate)
    raw = offline.local(bundle, offline.MAX_BUNDLE)
    fingerprint = digest(raw)
    allowed = {v for k, v in PACKS.items() if k.startswith("R10.49.18-")}
    require(fingerprint == pin if pin is not None else fingerprint in allowed, "의존성 ZIP 지문이 다릅니다.")
    original, notices = {}, {}
    with ZipFile(BytesIO(raw)) as archive:
        manifest = json.loads(offline._read_manifest(archive))
        label, target = manifest["release"], manifest["target"]
        require(manifest["schema"] == "autograde.python.offline-dependencies.v1"
                and re.fullmatch(r"R[0-9]+(?:\.[0-9]+){2}-(?:standard|google)", label)
                and target in offline.TARGETS and manifest["production_approved"] is False,
                "의존성 판과 장비 정보를 확인하세요.")
        if fingerprint in allowed:
            require(PACKS.get(label + "/" + target) == fingerprint, "의존성 판과 장비 조합이 다릅니다.")
        for name, (path, _, _, _, _) in SOURCES.items():
            require(archive.getinfo(path).file_size <= 45 << 20, "npm 원본의 크기가 다릅니다.")
            data = archive.read(path)
            require(manifest["files"][path] == "sha512:" + sha512(data).hexdigest(), "npm 기록이 다릅니다.")
            _inspect(name, data, original, notices)
    embedded = {k.removeprefix(EMBEDDED + "/"): v for k, v in original.items() if k.startswith(EMBEDDED + "/")}
    require(original["next/package.json"] == rebuild.NEXT_MANIFEST and embedded == rebuild.ORIGINAL,
            "공급 원본의 내장 semver 파일이 다릅니다.")
    require(notices.keys() == set(NOTICES) and notices["semver/LICENSE"] == notices[EMBEDDED + "/LICENSE"]
            == files["LICENSE"], "내장 semver 고지 원문이 다릅니다.")
    derived = {**original, **{EMBEDDED + "/" + k: digest(v) for k, v in files.items()}}
    return label, target, fingerprint, original, derived, notices


def inspect_install(web, expected):
    """Do not silently ignore extra code, links, or a different non-embedded semver."""
    web = offline._location(web)
    require(digest(offline.local(web / "package-lock.json", 2 << 20)) == LOCK, "웹 잠금 파일이 다릅니다.")
    seen = set()
    for name in SOURCES:
        package = rebuild.directory(web / "node_modules" / name)
        for path in package.rglob("*"):
            require(not path.is_symlink(), "패키지 안에 연결 경로가 있습니다.")
            if path.is_dir():
                continue
            key = path.relative_to(package.parent).as_posix()
            require(key in expected and digest(rebuild.read_file(path, 8 << 20)) == expected[key],
                    "설치한 웹 패키지에 다른 파일이 있습니다.")
            seen.add(key)
    require(seen == expected.keys(), "설치한 웹 패키지에 누락된 파일이 있습니다.")


def kit_record(kit, pin, baseline, *, expected_release=None):
    """Authenticate the kit before reading it. One lock baseline can span several server releases."""
    payload = offline.local(kit, 16 << 20)
    fingerprint = digest(payload)
    release = next((name for name, row in offline.WEB_RELEASES.items() if row.kit == fingerprint), None)
    # Standalone institution kits do not ship Web-Class.pyz. Their
    # identities belong in this inventory, not the paired offline installer.
    if release is None:
        release = next((f"{version}-{edition}" for version, kits in STANDALONE_KITS.items()
                        for edition, value in kits.items() if value == fingerprint), None)
    require(fingerprint == pin if pin is not None else bool(release),
            "등록된 기관 설치본 또는 별도로 확인한 --kit-sha256 지문이 필요합니다.")
    google = baseline.endswith("-google")
    if expected_release:
        edition = "google" if google else "standard"
        require(release == f"{expected_release}-{edition}", "선택한 버전과 설치판이 다릅니다.")
    requirements = offline.GOOGLE_REQUIREMENTS if google else offline.LOCK_PINS["server-requirements.txt"]
    vendor = "scripts/deploy/web_vendor/"
    expected = {
        "scripts/next_semver_rebuild.py": digest(offline.local(Path(rebuild.__file__), 128 << 10)),
        "release/server-requirements.txt": requirements, "web/package-lock.json": LOCK,
        vendor + "provenance.json": digest(rebuild.receipt()),
        **{vendor + "semver/" + k: v for k, v in rebuild.UPDATED.items()},
    }
    found = {}
    with tarfile.open(fileobj=BytesIO(payload), mode="r|gz") as archive:
        for item in archive:
            name = item.name.removeprefix("Autograde-Institution-Python/source/")
            if name not in expected and not name.startswith(vendor):
                continue
            require(item.name == "Autograde-Institution-Python/source/" + name and name in expected
                    and name not in found and item.isfile() and not item.issparse() and 0 < item.size <= 2 << 20,
                    "기관 설치본에 예기치 않은 웹 교체 파일이 있습니다.")
            found[name] = digest(archive.extractfile(item).read())
    require(found == expected, "설치판·웹 잠금 파일·교체 파일 지문을 확인하세요.")
    if release:
        require(release.endswith("-google") == google, "기관 설치본과 의존성 판이 다릅니다.")
    return dict(kit_sha256=fingerprint, release=release, embedded_files_sha256=found)


def _report(label, target, pin, tree, notices, *, original, kit):
    version = "7.3.2" if original else "7.8.6"
    variant = "upstream" if original else "derivative"
    components = []
    for name, ver, location, license_file, declared in (
            ("next", "16.4.6", "next", NOTICES[0], "MIT"),
            ("semver", "7.8.6", "semver", NOTICES[1], "ISC"),
            ("semver", version, EMBEDDED, NOTICES[2], "ISC")):
        group = "npm-nested" if location == EMBEDDED else "npm"
        files = {k: v for k, v in tree.items() if k.startswith(location + "/")}
        components.append(dict(group=group, name=name, version=ver, declared=declared,
                               targets=[label + "/" + target], origin=location + "/package.json",
                               evidence=files[location + "/package.json"], files=len(files),
                               tree_sha256=digest(encode(files)), notices=[inventory._text(notices[license_file])],
                               issues=["배포 전 사용 조건과 적용 범위를 검토하세요."]))
    release = (kit.get("release") or "unregistered-" + kit["kit_sha256"][:16]) if kit else label
    return dict(schema="autograde.web.semver-supplement.v1", release=release,
                dependency_baseline=label, kit=kit, target=target,
                variant=variant, offline_zip_sha256=pin, sha256sums=digest(encode(tree)),
                provenance_sha256=digest(rebuild.receipt()), components=components,
                full_sbom=False, production_approved=False, license_review_complete=False, signed=False)


def _cyclonedx(report):
    document = inventory.sbom(report)
    variant = report["variant"]
    metadata = document["metadata"]
    metadata["component"]["name"] += " · " + variant
    for prop in metadata["properties"]:
        if prop["name"] == "autograde:scope":
            prop["value"] = "partial web inventory · " + variant + " · next, standalone and bundled semver"
    metadata["properties"] += inventory._properties(
        signed="false", offline_zip_sha256=report["offline_zip_sha256"],
        provenance_sha256=report["provenance_sha256"], variant=variant)
    for row, part in zip(report["components"], document["components"], strict=True):
        part["bom-ref"] = variant + "-" + part["bom-ref"]
        part["properties"] += inventory._properties(tree_sha256=row["tree_sha256"], file_count=row["files"])
        if variant == "derivative" and row["name"] == "next":
            # The upstream npm URL identifies only the ancestor of this modified copy.
            part["pedigree"] = {"ancestors": [{"type": "library", "name": "next",
                                                "version": row["version"], "purl": part.pop("purl")}]}
            part["modified"] = True
    return encode(document)


def build(bundle, candidate, *, web=None, pin=None, kit=None, kit_pin=None, expected_release=None):
    require(kit is not None or expected_release is None, "버전 검토에는 --kit이 필요합니다.")
    label, target, fingerprint, original, derived, notices = inputs(bundle, candidate, pin)
    require(kit is not None or kit_pin is None, "--kit-sha256과 함께 --kit을 지정하세요.")
    source_kit = kit_record(kit, kit_pin, label, expected_release=expected_release) if kit else {}
    if web is not None:
        inspect_install(web, derived)
    changed = {key: {"before": original[key], "after": value}
               for key, value in derived.items() if value != original[key]}
    require(set(changed) == {EMBEDDED + "/package.json", EMBEDDED + "/index.js"}, "교체 범위가 다릅니다.")
    files = {inventory._text(raw): raw for raw in notices.values()}
    files["provenance.json"] = rebuild.receipt()
    for source, tree, prefix in ((True, original, "upstream"), (False, derived, "software")):
        report = _report(label, target, fingerprint, tree, notices, original=source, kit=source_kit)
        name = "upstream.json" if source else "report.json"
        files[name] = encode(report)
        files[prefix + ".cdx.json"] = _cyclonedx(report)
    files["changes.json"] = encode(dict(files=changed, sources={k: v[1] for k, v in SOURCES.items()},
                                       notices={k: inventory._text(v) for k, v in notices.items()}))
    files["README.md"] = f"""# Autograde Python 웹 구성 변경 검토

기관 설치본 · {source_kit.get("release") or "등록 버전 미지정"} · {source_kit.get("kit_sha256") or "별도 설치본 미대조"}

의존성 기준 · {label} · {target} · 원본 의존성 ZIP SHA-256 `{fingerprint}`

| 구성 | [공급 원본](upstream.cdx.json) | [교체 후 예상 구성](software.cdx.json) | 고지 원문 |
| --- | --- | --- | --- |
| Next.js | 16.4.6 | 16.4.6 기반 내부 변경본 | [MIT]({inventory._text(notices[NOTICES[0]])}) |
| Next.js에 포함된 semver | 7.3.2 | 7.8.6 | [ISC]({inventory._text(notices[NOTICES[2]])}) |
| 별도 npm 패키지 semver | 7.8.6 | 7.8.6 | [ISC]({inventory._text(notices[NOTICES[1]])}) |

[변경한 파일](changes.json)과 [재현 근거](provenance.json)를 함께 확인하세요. 내장 버전은 컴파일 결과를 대조해 식별했습니다.
원본 ZIP은 그대로이며 npm 재설치 시 내장 사본은 원래 상태로 돌아갑니다. 설치 후에는 --web으로 실제 경로를 다시 검사하세요.

[공급 원본 자료](upstream.json)와 [교체 후 자료](report.json)의 각 tree_sha256은 node_modules 기준의 상대 경로와 파일별 SHA-256을
키 순서로 정렬한 UTF-8 JSON의 SHA-256입니다. 들여쓰기는 공백 두 칸이고 끝에 줄 바꿈 한 개가 있습니다.
이 자료는 두 웹 패키지와 내장 semver를 대상으로 합니다. 다른 의존성, 실제 설치 여부, 제품 서명, 사용 조건 검토와 출고 승인을 보증하지 않습니다.
""".encode()
    files["SHA256SUMS"] = checksums(files)
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        for name, blob in sorted(files.items()):
            offline.write_member(archive, name, blob)
    return result.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    # Normalise ordinary ../ paths before the shared input guards reject aliases.
    def path(value):
        absolute = Path(os.path.abspath(value))
        if Path(value).resolve() != absolute:
            raise argparse.ArgumentTypeError("연결 경로 대신 실제 경로를 지정하세요.")
        return absolute

    parser.add_argument("--offline", type=path, required=True)
    parser.add_argument("--offline-sha256", help="사전에 전달받은 새 의존성 ZIP의 SHA-256")
    parser.add_argument("--candidate", type=path, required=True)
    parser.add_argument("--kit", type=path)
    parser.add_argument("--kit-sha256", help="사전에 전달받은 새 기관 설치본의 SHA-256")
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--readiness", dest="release", action="store_const", const="R10.49.22",
                          help="R10.49.22 설치판만 허용")
    versions.add_argument("--delivery", dest="release", action="store_const", const="R10.49.23",
                          help="R10.49.23 설치판만 허용")
    versions.add_argument("--receipt", dest="release", action="store_const", const="R10.49.28",
                          help="R10.49.28 설치판만 허용")
    versions.add_argument("--portal", dest="release", action="store_const", const="R10.49.29",
                          help="R10.49.29 설치판만 허용")
    for flag, release in (("feedback", "R10.49.30"), ("practice", "R10.49.31"), ("coaching", "R10.49.32")):
        versions.add_argument("--" + flag, dest="release", action="store_const", const=release,
                              help=f"{release} 설치판만 허용")
    parser.add_argument("--web", type=path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=path)
    mode.add_argument("--check", type=path)
    args = parser.parse_args(argv)
    if args.release and not args.kit:
        parser.error("버전 검토에는 --kit이 필요합니다.")
    try:
        target = offline._location(args.check or args.output)
        for folder in (args.candidate, args.web):
            require(folder is None or not target.is_relative_to(offline._location(folder)),
                    "출력 경로를 검사 대상 폴더 밖으로 지정하세요.")
        if args.output:
            offline._new(target)
        raw = build(args.offline, args.candidate, web=args.web, pin=args.offline_sha256,
                    kit=args.kit, kit_pin=args.kit_sha256, expected_release=args.release)
        if args.output:
            with TemporaryDirectory(dir=target.parent) as scratch:
                staged = Path(scratch) / "inventory.zip"
                staged.write_bytes(raw)
                staged.chmod(0o600)
                os.link(staged, target)
        else:
            require(offline.local(target, len(raw)) == raw, "재생성한 명세 ZIP이 다릅니다.")
        print(json.dumps(dict(sha256=digest(raw), installed_tree_checked=args.web is not None,
                              production_approved=False, signed=False), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, offline.Stop, tarfile.TarError, BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
