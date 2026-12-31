"""Static inspection of undici, libvips and the native Next compiler.

Normal builds use the fixed archive receipts below and two non-executable
lockfiles. --collect-inputs independently checks those receipts upstream.
No npm scripts, native code or WASM are run.
"""
import argparse
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tarfile
import tomllib
from urllib.request import urlopen
from zipfile import ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import institution_evidence_pins as pins
from scripts.institution_inventory import encode
from scripts.institution_packages import EDITIONS, MIB, SYSTEMS, digest, require
from scripts.prepare_offline_classroom import local

NEXT = "54b876b6b161b0ecda19562eb264bec637e60d6d"
SHARP = "ebb95f8add54eee8bed840e3fb587e4cbec857d7"
UNDICI = "ff9cc5e8556f488c045c884b4de367c5faed8522"
RAW = "https://raw.githubusercontent.com/"
LOCKS = {
    "Cargo.lock.txt": (f"{RAW}vercel/next.js/{NEXT}/Cargo.lock",
                       "2c9d1258bc518f6ab2c49b3b7530f6871a816a804934fb9ad009fd1ea0bf7489"),
    "versions.properties.txt": (f"{RAW}lovell/sharp-libvips/{SHARP}/versions.properties",
                                "c0ad634f7c2ac8994f831dd0bcb5c60043db7ba4ddd9cc2dbc3703b15f4ec7e5"),
}
MILO = "@perseveranza-pets/milo-cjs"
REF = {
    MILO: ("0.9.0", "46b9295842f810ac194730744ba496929281f70d0e150c4381a407e0fc40c086", {
        "src/simd/index.js": "3bc5b7120aa8732d6a1fb2692714d549d4025aa27482ba3b47e7b80ff74f23cc",
        "src/no-simd/index.js": "ece090d1e2e962e0de7428bf542b900b373876e5cf1d7eda43e5cd08a92bf9b7",
        "binary/simd.wasm": "2833147ba0f82efd36ac313fad192510a9a0e3342ecf17a139b383ea82afc03a",
        "binary/no-simd.wasm": "ac63077966ddb6f0037e8f9d63981d0234b2ae6358035d1a4a896d2a6cb9030b",
        "LICENSE.md": "ca5cc852fbcbe4598fe1f8b04c103c8073a64fa9cbb14b358bfdd87232ae8bd9",
    }),
    "undici-fetch": ("1.0.0-rc.4", "953a154ff47ca81e72cd38232dab4175f64d4eeb76a1c0d0f0903c9354397eb1", {
        "index.js": "606ad9dffc60fbfcdb4783960cb540b7cd09d75b1a6962a26b74385a71d97868",
        "src/fetch.js": "21840e66ac432d97976f2a7a6ad0f002cd6d2b2d737e8311d7e85ad181369080",
        "LICENSE": "a21d6c8d3fc631198b97e57584697f7f9c37805c71c6cf9a12e4442b40394b88",
    }),
}
CRATES = re.compile(rb"registry/src/index\.crates\.io-[0-9a-f]+/([a-zA-Z0-9_.+-]+)/")
PLATFORMS = {"macos-arm64": ("darwin-arm64", "darwin-arm64", 256),
             "ubuntu-amd64": ("linux-x64-gnu", "linux-x64", 262)}


def _source(name):
    version, pin, records = REF[name]
    return dict(package=name, version=version, sha256=pin, digests=records,
                url=f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz")


def _tar(data):
    files = {}
    with tarfile.open(mode="r|gz", fileobj=BytesIO(data)) as tar:
        for entry in tar:
            name = entry.name.removeprefix("package/")
            require(name != entry.name and entry.isfile() and not entry.issparse() and name not in files
                    and 0 <= entry.size <= 112 * MIB and len(files) < 512, "예상한 npm 파일 구성이 아닙니다.")
            files[name] = tar.extractfile(entry).read()
    return files


def _download(url, pin):
    with urlopen(url, timeout=25) as response:
        raw = response.read(MIB + 1)
    require(len(raw) <= MIB and digest(raw) == pin, "공개 원본의 검증값이 다릅니다.")
    return raw


def collect_inputs(folder):
    require(folder.absolute().parent == folder.parent.resolve(strict=True) and not folder.exists(),
            "원본을 확인할 새 폴더를 선택하세요.")
    rows = {key: _download(*spec) for key, spec in LOCKS.items()}
    for name in REF:
        reference = _source(name)
        inputs = _tar(_download(reference["url"], reference["sha256"]))
        package = json.loads(inputs["package.json"])
        require((package["name"], package["version"]) == (name, reference["version"])
                and all(digest(inputs[n]) == pin for n, pin in reference["digests"].items()),
                "공개 패키지의 파일과 기록이 다릅니다.")
    parser = _download(f"{RAW}nodejs/undici/{UNDICI}/deps/milo/parser/Cargo.toml",
                       "09a8950b6835c602a81f366b82282f8b3cf58cc5bd35cf5788266d783513ce59")
    require(tomllib.loads(parser.decode())["package"]["version"] == REF[MILO][0],
            "Milo의 내장 소스 버전과 패키지가 다릅니다.")
    folder.mkdir(mode=0o700)
    for name, raw in rows.items():
        (folder / name).write_bytes(raw)


def _undici(files, pending, parent):
    subset = {n.removeprefix("lib/milo/"): data for n, data in files.items() if n.startswith("lib/milo/")}
    require(set(subset) == {"no-simd.js", "simd.js", "LICENSE.md"}, "Milo 배포 구조가 다릅니다.")
    evidence = {"LICENSE.md": digest(subset["LICENSE.md"])}
    for variant in ("simd", "no-simd"):
        js = subset[variant + ".js"]
        matches = re.findall(rb"AGFzbQ[A-Za-z0-9+/=]+", js)
        require(len(matches) == 1, "각 Milo 파일에는 WASM 원본 하나가 필요합니다.")
        wasm = base64.b64decode(matches[0], validate=True)
        evidence["src/" + variant + "/index.js"] = digest(js)
        evidence["binary/" + variant + ".wasm"] = digest(wasm)
    fetch = files["lib/web/fetch/index.js"]
    source = _source("undici-fetch")
    require(evidence == REF[MILO][2] and evidence["LICENSE.md"] == pending["undici/lib/milo"]
            and digest(files["lib/web/fetch/LICENSE"]) == pending["undici/lib/web/fetch"] == source["digests"]["LICENSE"]
            and fetch.startswith(b"// https://github.com/Ethan-Arrowood/undici-fetch\n")
            and digest(fetch) not in source["digests"].values(), "undici에 포함된 원본 비교 결과가 바뀌었습니다.")
    return [
        dict(evidence=evidence["LICENSE.md"], parent=parent, comparison=_source(MILO),
             resolved_version=REF[MILO][0], parser_source=f"{RAW}nodejs/undici/{UNDICI}/deps/milo/parser/Cargo.toml",
             summary="Milo 0.9.0의 JavaScript 두 파일과 내장 WASM 두 개, 고지문이 공개 패키지와 모두 일치합니다.",
             remaining="해당 배포 파일의 버전을 확인했습니다. 상위 undici와 별도로 고지문을 유지하세요."),
        dict(evidence=pending["undici/lib/web/fetch"], parent=parent, comparison=source, fetch_sha256=digest(fetch),
             summary="undici 8.12.3의 fetch 소스가 원저장소를 가리킵니다. 고지문은 1.0.0-rc.4와 같지만 코드가 다릅니다.",
             remaining="비교용 패키지 버전을 기입하지 않았습니다. 내장 소스의 변경 이력과 적용할 고지 범위를 검토하세요."),
    ]



def _vips(files, spec, os_key, parent):
    versions = json.loads(files["versions.json"])
    expected = {k.removeprefix("VERSION_").replace("_", "-").lower(): v
                for k, v in (s.split("=") for s in spec.decode().splitlines())}
    require(len(expected) == 28 and expected == versions, "libvips 제작 명세와 버전이 다릅니다.")
    names = {k: k for k in versions}
    for k in ("archive", "exif", "ffi", "heif", "imagequant", "png", "rsvg", "tiff", "vips", "webp", "xml2"):
        names[k] = "lib" + k
    names["uhdr"] = "libultrahdr"
    licenses = {n.strip(): value.strip() for n, value in
                re.findall(r"^\| ([-\w]+) +\| (.*?)\|$", files["README.md"].decode(), re.M) if n != "Library"}
    require(set(licenses) == set(names.values()) | {"libnsgif"}, "libvips 저작권 표기 대상이 다릅니다.")
    rows = [dict(name=names[k], key=k, version=v, declaration=licenses[names[k]]) for k, v in versions.items()]
    rows.append(dict(name="libnsgif", version="", key="", declaration=licenses["libnsgif"]))
    binary, = (n for n in files if n.startswith("lib/libvips-cpp."))
    require(versions["vips"] in binary, "libvips 파일 이름과 버전이 다릅니다.")
    return dict(evidence=parent, platform=os_key, native=binary, native_sha256=digest(files[binary]),
                versions_sha256=digest(files["versions.json"]), readme_sha256=digest(files["README.md"]),
                libraries=rows, files=["versions.properties.txt"], source=LOCKS["versions.properties.txt"][0],
                summary="libvips 8.18.7 배포본의 28개 버전 표기가 원본 빌드 설정과 일치합니다. README에는 libnsgif도 있습니다.",
                remaining="29개 라이브러리의 적용 범위와 제공할 소스, libnsgif의 별도 버전 여부를 확인하세요.")


def _swc(data, lock, count):
    markers = [k.decode("ascii") for k in CRATES.findall(data)]
    keys = sorted(set(markers))
    require(len(keys) == count and set(keys) <= lock.keys() and data.count(b"registry/src/") == len(markers),
            "SWC 파일의 Cargo 경로와 고정된 소스가 일치하지 않습니다.")
    return keys


def _crate_records(source):
    lock = tomllib.loads(source.decode())
    result = {}
    for item in lock["package"]:
        if item.get("source") != "registry+https://github.com/rust-lang/crates.io-index":
            continue
        name = item["name"] + "-" + item["version"]
        require(name not in result and re.fullmatch("[0-9a-f]{64}", item["checksum"]), "Cargo 명세가 다릅니다.")
        result[name] = {key: item[key] for key in ("name", "version", "checksum")}
    return result


def _inspect_os(system, archives, items, inputs, lock):
    swc, sharp, count = PLATFORMS[system]
    names = ("undici", "@img/sharp-libvips-" + sharp, "@next/swc-" + swc)
    samples = {}
    for edition in EDITIONS:
        key = f"{edition}/{system}.zip"
        raw = local(archives[0] / key, 160 * MIB)
        require(digest(raw) == archives[1][key], "설치판별 원본 일치 여부를 확인하세요.")
        with ZipFile(BytesIO(raw)) as transfer:
            for name in names:
                row = items[name]
                path = f"npm/{name}/{name.split('/')[-1]}-{row['version']}.tgz"
                require(transfer.namelist().count(path) == 1, "npm 패키지가 없거나 중복되었습니다.")
                source = transfer.read(path)
                require(digest(source) == row["evidence"] and
                        "sha512-" + base64.b64encode(hashlib.sha512(source).digest()).decode() == row["integrity"],
                        "npm 패키지와 고정한 근거가 다릅니다.")
                samples[name] = source
        del raw
    result = []
    common = _tar(samples.pop(names[0]))
    require(json.loads(common["package.json"])["version"] == "8.12.3", "undici 버전을 확인하세요.")
    pending = {name: item["evidence"] for name, item in items.items() if name.startswith("undici/lib/")}
    http = _undici(common, pending, items["undici"]["evidence"])
    for name, package in samples.items():
        source = _tar(package)
        meta = json.loads(source["package.json"])
        require((meta["name"], meta["version"]) == (name, items[name]["version"]), "npm 패키지 정보가 다릅니다.")
        sha = items[name]["evidence"]
        if name == names[1]:
            result.append(_vips(source, inputs["versions.properties.txt"], system, sha))
        else:
            native = "next-swc." + swc + ".node"
            keys = _swc(source[native], lock, count)
            result.append(dict(evidence=sha, platform=system, native=native, native_sha256=digest(source[native]),
                               files=["Cargo.lock.txt"], crates=keys, source=LOCKS["Cargo.lock.txt"][0],
                               summary=f"컴파일러 파일의 경로에서 확인한 Rust 패키지 {count}개가 소스 잠금 파일과 일치합니다.",
                               remaining="경로가 남지 않은 코드도 있을 수 있습니다. 실제 빌드 내역, 제공 소스와 고지 범위를 확인하세요."))
    return http, result


def collect(review: Path, offline: Path, source: Path, *, release=pins.DEFAULT):
    raw = local(review / "report.json", 2 * MIB)
    require(digest(raw) == pins.report_pin(release), f"{release} 원본 명세를 확인하세요.")
    report = json.loads(raw)
    require(report["release"] == release, "원본 명세의 배포판이 다릅니다.")
    items = {r["name"]: r for r in report["components"] if r["name"] == "undici" or
             r["name"].startswith(("undici/lib/", "@img/sharp-libvips-", "@next/swc-"))}
    inputs = {k: local(source / k, MIB) for k in LOCKS}
    require(all(digest(v) == LOCKS[k][1] for k, v in inputs.items()), "빌드 원본 파일이 다릅니다.")
    lock = _crate_records(inputs["Cargo.lock.txt"])
    common, rows = None, []
    for system in SYSTEMS:
        http, records = _inspect_os(system, (offline, report["dependency_archives"]), items, inputs, lock)
        require(common is None or http == common, "플랫폼별 undici 패키지가 다릅니다.")
        common = http
        rows.extend(records)
    selected = sorted({key for row in rows for key in row.get("crates", [])})
    require(len(selected) == 265, "컴파일러 대조 범위가 다릅니다.")
    return common + rows, inputs, {key: lock[key] for key in selected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Recheck Milo and undici-fetch references, download two fixed lockfiles.")
    parser.add_argument("--collect-inputs", required=True, type=Path)
    collect_inputs(parser.parse_args().collect_inputs)

