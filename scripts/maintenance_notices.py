"""Reproduce the Python R10.49.17 → R10.49.18 npm delta entirely offline."""
from __future__ import annotations

import argparse
from hashlib import sha256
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

from scripts import prepare_offline_classroom as offline
from scripts.prepare_offline_classroom import check


PREVIOUS = "R10.49.17"
CURRENT = "R10.49.18"
PREVIOUS_SBOM = "83579098d53496e1b402fbc8c2bd3978708d815235b465973f914e457e257488"
PACKS = {
    "R10.49.17-standard/ubuntu-amd64": "9d1b427581b3ae79dd65729a079fb3100d98964880855cb6f3c6468b9a85a728",
    "R10.49.17-standard/macos-arm64": "e4e6e41e5d13244e3c4885ee06e2dfda609ae1fd7a8f673a9365b2a8f6cf52e7",
    "R10.49.17-google/ubuntu-amd64": "81df05d92112b8e20146d68c7b6a346adbace2110f53fd080d4d9918c0335a2c",
    "R10.49.17-google/macos-arm64": "ad930763b119d9cdbce7cc2d75916218b66ae71187cb26726a0756864d4db3cc",
    "R10.49.18-standard/ubuntu-amd64": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "R10.49.18-standard/macos-arm64": "2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792",
    "R10.49.18-google/ubuntu-amd64": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
    "R10.49.18-google/macos-arm64": "0499cd2cfc02a2400d42e6fdd865e03d9470fe13f054a819c91651b7f657856a",
}
NAMES = ("semver", "parse5", "entities", "undici")
COMPILED = "next/dist/compiled/semver/"
FETCH = "undici/lib/web/fetch/"
MILO = "undici/lib/milo/"
LLHTTP = "undici/lib/llhttp/"
NOTICES = {name + "/LICENSE" for name in NAMES} | {
    COMPILED + "LICENSE", FETCH + "LICENSE", MILO + "LICENSE.md"}
NOTICE = re.compile(r"(?:licen[cs]e|notice|copyright|copying|third[-_ ]?party)(?:[._ -].*)?", re.I)


def digest(data):
    return sha256(data).hexdigest()


def delta(before, after):
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def inspect_npm(data, name, spec, notices, embedded):
    """Read only the four updated tarballs and the distinct, compiled semver copy."""
    manifest = None
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as tar:
        for entry in tar:
            if entry.isdir():
                continue
            root, _, path = entry.name.partition("/")
            if name == "next" and not path.startswith("dist/compiled/semver/"):
                continue
            check(root == "package" and entry.isfile() and not entry.issparse()
                  and all(part not in ("", ".", "..") for part in path.split("/")), "npm 원본 경로가 다릅니다.")
            location = name + "/" + path
            notice = NOTICE.fullmatch(path.rsplit("/", 1)[-1])
            nested = location.startswith((COMPILED, FETCH, MILO, LLHTTP))
            if not (notice or nested or path == "package.json"):
                continue
            check(0 < entry.size <= 2 << 20, "명세, 내장 코드 또는 고지문의 크기가 다릅니다.")
            raw = tar.extractfile(entry).read()
            if path == "package.json":
                check(manifest is None, "중복 npm 명세입니다.")
                manifest = json.loads(raw)
            if notice:
                check(location in NOTICES and location not in notices and raw.decode().strip()
                      and b"\0" not in raw, "고지문 범위나 본문이 다릅니다.")
                notices[location] = raw
            if nested:
                check(location not in embedded, "중복 내장 파일입니다.")
                embedded[location] = digest(raw)
    if name != "next":
        check(manifest and manifest["name"] == name and manifest["version"] == spec["version"]
              and manifest["license"] == spec["license"], "잠금 파일과 npm 명세가 다릅니다.")


def edition_inputs(release, kits, packs):
    receipts, members, sources = {}, {}, {}
    lock = None
    for edition in ("standard", "google"):
        label, files = offline.reviewed_release(kits / edition)
        check(label == release + "-" + edition, "설치본의 버전 또는 판이 다릅니다.")
        receipt = offline.WEB_RELEASES[label]
        if lock is None:
            lock = files["package-lock.json"]
        check(lock == files["package-lock.json"], "표준판과 Google 선택판의 웹 잠금 파일이 다릅니다.")
        for target in ("ubuntu-amd64", "macos-arm64"):
            origin = label + "/" + target
            path = packs / edition / (target + ".zip")
            result = offline.verify(files, path)
            check(result["target"] == target and result["sha256"] == PACKS[origin], "오프라인 ZIP 지문이 다릅니다.")
            # Use the verified lock's SHA-512 again at read time. Never unpack to disk.
            packages, npm = offline.dependencies(files, target)
            with offline._input(path, offline.MAX_BUNDLE) as handle, ZipFile(handle) as archive:
                raw = offline._read_manifest(archive)
                check(raw == offline.manifest(target, packages, origin=offline.baseline(files)),
                      "설치 명세가 바뀌었습니다.")
                members[edition + "/" + target] = json.loads(raw)["files"]
                receipts[origin] = dict(kit_sha256=receipt.kit, web_class_sha256=receipt.wrapper,
                                        zip_sha256=result["sha256"], manifest_sha256=digest(raw),
                                        package_lock_sha256=digest(lock))
                if sources:
                    # Each selected integrity must match the same cross-platform lock entry.
                    # verify() has already checked all bytes, including other dependencies.
                    for name, data in sources.items():
                        npm["node_modules/" + name].verify(data)
                    continue
                for name in (*NAMES, "next"):
                    package = npm["node_modules/" + name]
                    data = archive.read(package.member)
                    package.verify(data)
                    sources[name] = data
    packages = json.loads(lock)["packages"]
    notices, embedded, components = {}, {}, {}
    for name, data in sources.items():
        key = "node_modules/" + name
        spec = packages[key]
        inspect_npm(data, name, spec, notices, embedded)
        components[name] = dict(version=spec["version"], declared=spec["license"], dev=spec.get("dev", False),
                                tarball=spec["resolved"], integrity=spec["integrity"], sha256=digest(data),
                                parents=sorted(k for k, row in packages.items() if name in row.get("dependencies", {})))
    check(notices.keys() == NOTICES, "원문이 누락되었습니다.")
    return dict(packages=packages, components=components, embedded=embedded, notices=notices,
                targets=members, receipts=receipts)


def compare(before, after):
    check(delta(before["packages"], after["packages"]) == sorted("node_modules/" + n for n in NAMES),
          "npm 잠금 파일 변경 범위가 다릅니다.")
    check(before["notices"] == after["notices"], "고지 원문이 달라졌습니다. 다시 검토하세요.")
    changed = delta(before["embedded"], after["embedded"])
    check(changed == sorted(FETCH + n + ".js" for n in ("body", "formdata", "index", "request", "util")),
          "내장 파일 변경 범위가 다릅니다.")
    check(before["targets"].keys() == after["targets"].keys() and len(after["targets"]) == 4,
          "판과 운영체제 조합이 다릅니다.")
    for key, files in before["targets"].items():
        expected = [f"npm/{n}/{n}-{info['components'][n]['version']}.tgz" for n in NAMES
                    for info in (before, after)]
        check(delta(files, after["targets"][key]) == sorted(expected), "오프라인 패키지 변경 범위가 다릅니다.")
    return changed


def reference(review, before):
    data = offline.local(review / "software.cdx.json", 1 << 20)
    check(digest(data) == PREVIOUS_SBOM, "이전 판의 검토 명세 지문이 다릅니다.")
    item, = [row for row in json.loads(data)["components"] if row["bom-ref"] == "component-0432"]
    properties = {record["name"]: record["value"] for record in item["properties"]}
    origin = COMPILED + "package.json"
    check(item["name"] == "semver" and item["version"] == "7.3.2"
          and properties["autograde:origin"] == origin
          and properties["autograde:evidence-sha256"] == before["embedded"][origin],
          "이전 명세의 별도 내장 semver 항목이 다릅니다.")
    return dict(previous_inventory_sha256=PREVIOUS_SBOM, previous_component=item["bom-ref"],
                previously_reported_version=item["version"], origin=origin)


def render(before, after, compiled):
    changed = compare(before, after)
    report = dict(schema="autograde.python.web-notice-delta.v1", changed_packages=list(NAMES),
                  releases={label: {k: value[k] for k in ("components", "embedded", "receipts")}
                            for label, value in ((PREVIOUS, before), (CURRENT, after))},
                  changed_embedded_files=changed, compiled_semver_reference=compiled,
                  notices={k: digest(raw) for k, raw in after["notices"].items()},
                  full_sbom=False, license_review_complete=False, production_approved=False, signed=False)
    table = []
    for name in NAMES:
        old, new = before["components"][name], after["components"][name]
        scope = "개발·시험" if new["dev"] else "웹 서버"
        table.append(f'| {name} | {old["version"]} | {new["version"]} | {scope} | '
                     f'[{new["declared"]}](notices/{name}/LICENSE.txt) |')
    guide = """# Python 수업 평가판 · 웹 의존성 변경과 고지 원문

R10.49.17과 R10.49.18의 표준판·Google 선택판 서버 4개와 점검기, Mac arm64·Ubuntu amd64용 오프라인 ZIP 8개를 확인했습니다.
두 판과 두 운영체제에서 아래 네 패키지만 교체됐습니다. 개발·시험 의존성도 전달용 ZIP에 들어 있습니다.
패키지 선언과 원문은 각 배포본에서 직접 대조했습니다. 링크는 설치본의 원문 바이트를 그대로 제공합니다.

| npm 패키지 | R10.49.17 | R10.49.18 | 잠금 파일 분류 | 원문 |
| --- | --- | --- | --- | --- |
""" + "\n".join(table) + """

## 내장 코드와 남은 확인 사항

* **semver**는 sharp가 가져오는 패키지와 Next.js 16.4.6에 내장된 복사본이 별개입니다.
  Next.js의 내장 코드, 명세와 [고지문](notices/next/dist/compiled/semver/LICENSE.txt)은 동일합니다.
  이전 검토 명세의 component-0432는 이 내장본을 7.3.2로 기록합니다. 내장 package.json에는 버전이 없습니다.
  표의 갱신은 내장 코드를 바꾸지 않습니다. 이 복사본의 사용 경로와 보안 업데이트 필요성은 별도로 확인하세요.
* **undici** 안의 [fetch 고지문](notices/undici/lib/web/fetch/LICENSE.txt)은 같지만 JavaScript 파일 11개 중 5개가 달라졌습니다.
  이전 판의 저장소 대조 결과를 재사용하지 마세요. 새 소스 기준과 독립 버전은 검토가 필요합니다.
* [milo 고지문](notices/undici/lib/milo/LICENSE.md.txt)과 milo·llhttp 경로의 파일은 그대로입니다.
  llhttp 경로에는 별도 고지 파일이 없습니다. 내장 실행물의 출처와 필요한 고지 범위를 확인하세요.
  Node.js 런타임 자체에 포함되는 의존성도 별도로 검토합니다.

[changes.json](changes.json)에 서버와 ZIP 지문, 배포 위치, 잠금 파일의 무결성 값, 내장 파일별 SHA-256을 담았습니다.
네 패키지와 별도 내장 경로 세 곳의 고지 7개를 원래 위치별로 보존했습니다. 동일한 원문을 한 번씩 세면 6개입니다.
이 자료의 범위는 npm 변경분입니다. R10.49.17의 검토 35건은 유지됩니다. 현재 판 전체 명세, 서명과 배포 승인 절차가 남아 있습니다.
압축을 풀고 이 폴더에서 `shasum -a 256 -c SHA256SUMS`로 각 파일을 대조하세요.
"""
    files = {"README.md": guide.encode(), "changes.json": (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()}
    files.update({f"notices/{key}.txt": value for key, value in after["notices"].items()})
    files["SHA256SUMS"] = "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        for key, data in sorted(files.items()):
            offline.write_member(archive, key, data)
    return raw.getvalue()


def build(previous, previous_offline, current, current_offline, review):
    before = edition_inputs(PREVIOUS, previous, previous_offline)
    after = edition_inputs(CURRENT, current, current_offline)
    return render(before, after, reference(review, before))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    paths = ("previous", "previous-offline", "current", "current-offline", "review")
    for key in paths:
        parser.add_argument("--" + key, required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    try:
        roots = [offline._location(Path(os.path.abspath(getattr(args, key.replace("-", "_"))))) for key in paths]
        target = offline._location(Path(os.path.abspath(args.check or args.output)))
        check(not any(target.is_relative_to(root) for root in roots), "검토 입력과 다른 위치를 지정하세요.")
        if args.output:
            offline._new(target)
        data = build(*roots)
        if args.output:
            with TemporaryDirectory(dir=target.parent) as scratch:
                staged = Path(scratch) / "changes.zip"
                staged.write_bytes(data)
                staged.chmod(0o600)
                os.link(staged, target)
        else:
            check(offline.local(target, len(data)) == data, "재생성한 변경 검토 ZIP과 일치하지 않습니다.")
        print(digest(data), target.name)
    except (OSError, ValueError, KeyError, offline.Stop, tarfile.TarError, BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
