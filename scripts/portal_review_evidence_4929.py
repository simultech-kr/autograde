"""Compare the nested GIF source in libvips with a NetSurf source distribution.

Only fetch-sources accesses the network. Inspection uses fixed public inputs and
in-memory archive members. No upstream command or native code is run.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
import os
from pathlib import Path
import ssl
import sys
import tarfile
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import institution_node_lineage as node, prepare_offline_classroom as offline
from scripts.classroom_maintenance import PORTAL
from scripts.institution_inventory import encode
from scripts.institution_packages import EDITIONS, MIB, SYSTEMS, digest, require
from scripts.institution_semver_inventory import PACKS

RELEASE = "R10.49.29"
VIPS = "vips-8.18.7.tar.xz"
GIF = "libnsgif-1.0.0-src.tar.gz"
PROPS = "versions.properties"
BUILD = "posix.sh"
SOURCES = {
    VIPS: (f"https://github.com/libvips/libvips/releases/download/v8.18.7/{VIPS}",
           "5baaead3b0bb20ffdb9e9ff09aa9fda08620923df77b63b436654cb5e0b3bf94", 26 * MIB),
    GIF: (f"https://download.netsurf-browser.org/libs/releases/{GIF}",
          "6014c842f61454d2f5a0f8243d7a8d7bde9b7da3ccfdca2d346c7c0b2c4c061b", MIB),
    PROPS: (*node.LOCKS["versions.properties.txt"], MIB),
    BUILD: (f"{node.RAW}lovell/sharp-libvips/{node.SHARP}/build/posix.sh",
            "333031b3b49bf1a16d0b9d6812d98f67c404218932ef8c0b389388524a524b36", MIB),
}
COPYING = "1469b759cf18e43c6e1b4ff892307d3962cbbb337ac497620d6690a219fad10c"
PREFIX = "libvips/foreign/libnsgif/"
# Check every path copied by the fixed upstream update.sh, including files
# that do not enter the native library. Do not normalise whitespace or text.
COMPILED = {"nsgif.h": "include/nsgif.h", "gif.c": "src/gif.c",
            "lzw.c": "src/lzw.c", "lzw.h": "src/lzw.h"}
PAIRS = {**COMPILED, "test/cli.c": "test/cli.c", "test/cli.h": "test/cli.h",
         "test/nsgif.c": "test/nsgif.c", "COPYING": "COPYING", "README-ns.md": "README.md"}
BUILD_FILES = ("meson.build", "meson_options.txt", "libvips/foreign/meson.build",
               PREFIX + "meson.build", PREFIX + "update.sh")


def _checked(name, raw):
    _, expected, limit = SOURCES[name]
    require(len(raw) <= limit and digest(raw) == expected, f"공개 원본을 확인하세요. {name}")
    return raw


def _read_files(raw, prefix, names):
    """Select only the required regular files. Paths are never extracted."""
    selected = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|*") as tar:
        for member in tar:
            if not member.name.startswith(prefix):
                continue
            key = member.name[len(prefix):]
            if key in names:
                require(key not in selected and member.isfile() and not member.issparse()
                        and 0 < member.size <= MIB, f"공개 소스 파일을 확인하세요. {key}")
                selected[key] = tar.extractfile(member).read()
    require(selected.keys() == set(names), "공개 소스 비교에 필요한 파일이 없습니다.")
    return selected


def _compare(vips, donor):
    require(b"COMPONENT_VERSION := 1.0.0" in donor["Makefile"].splitlines()
            and digest(donor["COPYING"]) == COPYING, "NetSurf 원문과 버전을 확인하세요.")
    pairs = []
    for target, original in PAIRS.items():
        data = vips[PREFIX + target]
        require(data == donor[original], f"내장 사본이 공개 소스와 다릅니다. {target}")
        pairs.append(dict(embedded=PREFIX + target, upstream=original, sha256=digest(data),
                          bytes=len(data), build_input=target in COMPILED))
    return pairs


def _inspect_sources(inputs):
    vips = _read_files(inputs[VIPS], "vips-8.18.7/",
                       {*BUILD_FILES, *(PREFIX + name for name in PAIRS)})
    donor = _read_files(inputs[GIF], "libnsgif-1.0.0/", {"Makefile", *PAIRS.values()})
    script = inputs[BUILD]
    require(b"VERSION_VIPS=8.18.7" in inputs[PROPS].splitlines()
            and b"libvips/releases/download/v${VERSION_VIPS}/vips-$(without_prerelease $VERSION_VIPS).tar.xz" in script
            and b"-Dnsgif=false" not in script and b"version: '8.18.7'," in vips["meson.build"]
            and b"option('nsgif',\n  type: 'boolean',\n  value: true," in vips["meson_options.txt"]
            and b"if get_option('nsgif')\n    subdir('libnsgif')" in vips["libvips/foreign/meson.build"]
            and all(f"'{name}'".encode() in vips[PREFIX + "meson.build"] for name in COMPILED),
            "빌드 설정과 소스 경로를 확인하세요.")
    return dict(comparison_release="1.0.0", files=_compare(vips, donor),
                build_files={name: digest(vips[name]) for name in BUILD_FILES},
                makefile_sha256=digest(donor["Makefile"]), default_nsgif=True)


def _package(raw, name, lock, props, system):
    integrity = "sha512-" + b64encode(sha512(raw).digest()).decode()
    require(lock["integrity"] == integrity and lock["version"] == "1.3.4", "npm 원본과 설치 명세가 다릅니다.")
    files = node._tar(raw)
    meta = json.loads(files["package.json"])
    require((meta["name"], meta["version"]) == (name, lock["version"]), "플랫폼별 패키지 명세가 다릅니다.")
    info = node._vips(files, props, system, digest(raw))
    # Corroborating public diagnostics only, never used for version attribution.
    markers = (b"Unexpected end of GIF source data", b"VipsForeignLoadNsgif")
    binary = files[info["native"]]
    require(all(k in binary for k in markers), "예정한 라이브러리의 GIF 처리 표기를 확인하세요.")
    return dict(package=name, version=meta["version"], sha256=info["evidence"], integrity=integrity,
                binary=info["native"], binary_sha256=info["native_sha256"], readme_sha256=info["readme_sha256"],
                versions_sha256=info["versions_sha256"], listed_versions=28, listed_libraries=29,
                nsgif_version_in_package=None, gif_marker_count=len(markers))


def _installations(servers, dependencies, props):
    evidence = {}
    per_platform = {}
    for edition in EDITIONS:
        kit = offline.local(servers / f"{edition}.tar.gz", 16 * MIB)
        require(digest(kit) == PORTAL[edition], "R10.49.29 동일판 서버 원본을 사용하세요.")
        lock = offline._server_locks(kit)["package-lock.json"]
        require(digest(lock) == offline.LOCK_4918, "웹 설치 기준이 다릅니다.")
        packages = json.loads(lock)["packages"]
        for system in SYSTEMS:
            pin = PACKS[f"R10.49.18-{edition}/{system}"]
            transfer = offline.local(dependencies / edition / f"{system}.zip", 160 * MIB)
            require(digest(transfer) == pin, "설치판과 CPU별 의존성 ZIP을 확인하세요.")
            suffix = node.PLATFORMS[system][1]
            name = "@img/sharp-libvips-" + suffix
            path = f"npm/{name}/sharp-libvips-{suffix}-1.3.4.tgz"
            with ZipFile(BytesIO(transfer)) as z:
                require(z.namelist().count(path) == 1, "패키지 중복 및 누락을 확인하세요.")
                payload = z.read(path)
            del transfer
            item = _package(payload, name, packages["node_modules/" + name], props, system)
            require(item == per_platform.setdefault(system, item), "같은 CPU의 설치판별 원본이 다릅니다.")
            evidence[f"{edition}/{system}"] = dict(server_sha256=PORTAL[edition], lock_sha256=digest(lock),
                                                    dependency_sha256=pin, **item)
    return evidence


def collect(servers, dependencies, sources):
    inputs = {n: _checked(n, offline.local(sources / n, limit)) for n, (_, _, limit) in SOURCES.items()}
    report = dict(schema="autograde.libnsgif-source-comparison.v1", release=RELEASE,
                  inputs={n: dict(url=url, sha256=pin) for n, (url, pin, _) in SOURCES.items()},
                  comparison=_inspect_sources(inputs),
                  targets=_installations(servers, dependencies, inputs[PROPS]),
                  build_reproduced=False, binary_version_confirmed=False, live_host_inspected=False,
                  review_required=True, license_review_complete=False, production_approved=False)
    return {"libnsgif.json": encode(report), "libnsgif.md": notes(report).encode()}


def notes(report):
    links = "\n".join(f"- [{name}]({row['url']})" for name, row in report["inputs"].items())
    rows = "\n".join(f"| {key} | {row['package']} | `{row['sha256']}` |" for key, row in report["targets"].items())
    return f"""# R10.49.29 · GIF 처리 라이브러리의 내장 소스 대조

표준판과 Google 선택판에서 Mac arm64와 Ubuntu x86-64의 웹 설치 명세 및 의존성 ZIP을 대조했습니다.
두 패키지의 README에는 libnsgif가 표시되고 versions.json의 버전 28개에는 해당 항목이 없습니다.

**libvips 8.18.7 소스에 들어 있는 C 소스·헤더 4개와 시험 파일 3개, 설명서와 고지 파일이
NetSurf libnsgif 1.0.0 소스 배포본의 해당 파일과 바이트 단위로 일치합니다.**
기존 검토 목록의 고지 SHA-256은 `{COPYING}`으로 두 소스의 COPYING과 같습니다.
[실제 대조 기록](libnsgif.json)에서 파일별 원본 경로와 지문, 빌드 입력 여부를 확인하세요.

| 적용 환경 | npm 패키지 1.3.4 | 패키지 SHA-256 |
|---|---|---|
{rows}

## 판단 범위

고정한 sharp-libvips 빌드 절차는 libvips 소스 배포본을 사용합니다.
libvips는 기본 설정에서 이 소스 네 개를 빌드에 포함합니다.
두 네이티브 파일에서도 GIF 읽기 기능 관련 표기를 확인했습니다. 이 표기만으로 버전을 결정할 수는 없습니다.
비교한 소스가 동일해도 실제 빌드에 사용된 유일한 태그와 커밋은 특정할 수 없습니다.
별도 설치된 libnsgif의 버전, 바이너리 재현 및 배포 승인 여부는 확인되지 않았습니다.
두 패키지에 대한 고지·소스 제공 검토는 계속 필요합니다. 기존 검토 건수에 항목을 추가하거나 완료 처리하지 않습니다.

## 대조 원본

{links}
"""


def fetch():
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    sources = {}
    for name, (url, _, limit) in SOURCES.items():
        with urlopen(url, timeout=45, context=context) as response:
            require(response.geturl().startswith("https://"), "공개 자료 전송 경로를 확인하세요.")
            sources[name] = _checked(name, response.read(limit + 1))
    return sources


def publish(files, output, *, check=False):
    if check:
        require({path.name for path in offline._location(output).iterdir()} == files.keys(), "증빙 파일 구성이 다릅니다.")
        for name, data in files.items():
            require(offline.local(output / name, len(data)) == data, f"증빙이 다릅니다. {name}")
        return
    offline._new(output).mkdir(mode=0o700)
    for name, data in files.items():
        with (output / name).open("xb") as f:
            f.write(data)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    grab = actions.add_parser("fetch-sources")
    grab.add_argument("--output", type=Path, required=True)
    review = actions.add_parser("inspect")
    for key in ("servers", "dependencies", "sources", "output"):
        review.add_argument("--" + key, type=Path, required=True)
    review.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "fetch-sources":
            publish(fetch(), offline._new(args.output))
        else:
            publish(collect(args.servers, args.dependencies, args.sources), args.output, check=args.check)
    except (ValueError, OSError, offline.Stop, BadZipFile, tarfile.TarError, KeyError) as error:
        parser.error(str(error))
