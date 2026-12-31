"""Correlate released image dependencies with fixed upstream inputs and isolated Linux loads."""

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.institution_node_lineage import _tar, _vips
from scripts.institution_packages import digest, require
from scripts.portal_components.evidence import _dependencies
from scripts.portal_intake import catalog
from scripts.portal_provenance import scope

INDEX = "f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588"
LOCK = "7a8e6adda867ec132fc2d56bc02e74f54deec68459060e477e01c902a3105b49"
PLATFORMS = {"ubuntu-arm64": "linux-arm64", "ubuntu-amd64": "linux-x64", "macos-arm64": "darwin-arm64"}
PATCHES = {
    "vips": "libvips-cpp-soversion.patch",
    "uhdr": "383.patch",
    "glib": "glib-without-gregex.patch",
    "jpeg": "f90668e0e4fb79c81e1f24a0ccc0e2090af761bf.patch",
    "rsvg": "9106011db93d701728ac2c9da50c9ab2c1bb5dc6.patch",
}
RUNTIME = {
    "ubuntu-arm64": {
        "node": "62ef2e996f2243b00e542354359321a1fad6325906847ae49f6df1db3c2b5f5b",
        "libatomic.so.1": "624af9adba159d28a04ea01331ccd26f73971c536585d1ecedca3c16872c9903",
    },
    "ubuntu-amd64": {
        "node": "6ed25b3b5f44fc7cc4802bd4e71535b0a55a0b693f4d60c7f134b0ee06042a33",
        "libatomic.so.1": "9bd2dc39e733d8c43d3175e5737b8c4cb14436955ebd2bc32478181aee101323",
    },
}
IMAGE = "ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2"
PROBE = b"""
const fs = require('node:fs');
const crypto = require('node:crypto');
const binding = require('./' + process.argv[2]);
const paths = process.report.getReport().sharedObjects.filter(p => p.includes('libvips'));
const real = paths.map(p => fs.realpathSync(p));
const sha256 = real.map(p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex'));
const gif = binding.format().gif;
console.log(JSON.stringify({real, sha256, version: binding.libvipsVersion(), node: process.version,
    cpu: process.arch, gif_input: gif.input.buffer, gif_output: gif.output.buffer}));
"""


def read(path, pin, limit):
    require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit, "잘못된 자료 경로")
    data = path.read_bytes()
    require(digest(data) == pin, f"{path.name} 원본 지문 불일치")
    return data


def inputs():
    path = Path(__file__).with_suffix("") / "sources.json"
    return json.loads(read(path, LOCK, 30000))


def acquire(cache):
    cache.mkdir(parents=True, exist_ok=True)
    require(not cache.is_symlink(), "원본 폴더가 링크입니다.")

    def download(item):
        key, row = item
        path = cache / key
        if not path.exists():
            result = subprocess.run(
                [
                    "curl",
                    "-q",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--max-filesize",
                    str(row["size"]),
                    "--max-time",
                    "120",
                    "--retry",
                    "2",
                    row["url"],
                ],
                capture_output=True,
                check=True,
            )
            require(digest(result.stdout) == row["sha256"], f"{key} 원본 변경")
            with path.open("xb") as stream:
                stream.write(result.stdout)
        read(path, row["sha256"], row["size"])

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, inputs().items()))


def resolve(recipe, properties):
    """Expand only the fixed URL placeholders. Never source or run a build script."""
    versions = dict(line.split("=") for line in properties.decode().splitlines())
    urls = {}
    for num, line in enumerate(recipe.decode().splitlines(), 1):
        if not line.strip().startswith("$CURL https://"):
            continue
        url = line.strip()[6:].split(" |")[0]
        key = url.split("/")[-1] if "patch -p1" in line else line.split("${DEPS}/")[1].split()[0]
        for prop, val in versions.items():
            url = url.replace("$(without_patch $" + prop + ")", val.rsplit(".", 1)[0])
            url = url.replace("$(without_prerelease $" + prop + ")", val)
            for suffix, replacement in [
                ("", val),
                ("//./-", val.replace(".", "-")),
                ("//./_", val.replace(".", "_")),
            ]:
                url = url.replace("${" + prop + suffix + "}", replacement)
        require(key not in urls and "$" not in url, "출처 URL이 중복되거나 미확정")
        urls[key] = (num, url)
    return urls


def apply_patch(raw, original):
    """Use the original preimages in an empty directory. No checkout or recipe execution."""
    require(
        original
        and all(
            re.fullmatch(r"[A-Za-z0-9_./-]+", name) and not name.startswith(("/", ".")) and ".." not in name
            for name in original
        ),
        "잘못된 패치 경로",
    )
    require(
        set(re.findall(r"^\+\+\+ b/(\S+)", raw.decode(), re.MULTILINE)) == set(original), "패치 대상 불일치"
    )
    with TemporaryDirectory() as temp:
        root = Path(temp)
        for name, data in original.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        ended = raw.endswith(b"\n")
        result = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=temp,
            input=raw if ended else raw + b"\n",
            capture_output=True,
            env={
                "PATH": os.environ["PATH"],
                "HOME": temp,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CEILING_DIRECTORIES": temp,
            },
            timeout=20,
            check=False,
        )
        require(result.returncode == 0, "패치 적용 불가")
        files = {
            k: {"before": digest(v), "after": digest((root / k).read_bytes())} for k, v in original.items()
        }
        require(all(v["before"] != v["after"] for v in files.values()), "변경되지 않은 패치 대상")
        return {"added_final_lf_for_git": not ended, "files": files}


GIF = {
    "nsgif.h": "include/nsgif.h",
    "gif.c": "src/gif.c",
    "lzw.h": "src/lzw.h",
    "lzw.c": "src/lzw.c",
    "COPYING": "COPYING",
}


def inventory(data, key, patch):
    wanted = {}
    if key == "vips":
        wanted = {"libvips/foreign/libnsgif/" + name: name for name in GIF}
    elif key == "nsgif-release":
        wanted = {path: name for name, path in GIF.items()}
    before = set(re.findall(r"^--- a/(\S+)", patch.decode(), re.MULTILINE)) if patch else set()
    original, notices, gif = {}, {}, {}
    with tarfile.open(fileobj=BytesIO(data)) as tf:
        for t in tf:
            if not t.isfile():
                continue
            name = t.name.partition("/")[2]
            if name in before:
                require(name not in original, "패치 원본 중복")
                original[name] = tf.extractfile(t).read()
            if name in wanted:
                require(wanted[name] not in gif, "GIF 파일 중복")
                gif[wanted[name]] = digest(tf.extractfile(t).read())
            if re.fullmatch(
                r"(?i)(?:(?:COPY|LICENSE|LICENCE|NOTICE|PATENT|LEGAL|TERMS)[^/]*|LICENSES/[^/]+)", name
            ):
                require(name not in notices, "고지 중복")
                notices[name] = digest(tf.extractfile(t).read())
    require(original.keys() == before and notices and gif.keys() == set(wanted.values()), f"{key} 근거 누락")
    return {
        "notice_candidates": notices,
        "gif_inputs": gif,
        "patch_check": apply_patch(patch, original) if patch else None,
    }


def source_report(cache, versions):
    lock = inputs()

    def get(k):
        return read(cache / k, lock[k]["sha256"], lock[k]["size"])

    resolved = resolve(get("recipe"), versions)
    require(
        {k: v[1] for k, v in resolved.items()}
        == {k: v["url"] for k, v in lock.items() if k not in ("recipe", "nsgif-release")},
        "빌드 명세의 소스 또는 패치 경로가 다릅니다.",
    )
    rows = {}
    for key in sorted(lock.keys() - {"recipe"} - set(PATCHES.values())):
        patch = PATCHES.get(key)
        item = inventory(get(key), key, get(patch) if patch else None)
        rows[key] = dict(item, patch=patch, line=resolved[key][0] if key in resolved else None)
    require(
        len(rows) == 29 and rows["nsgif-release"]["gif_inputs"] == rows["vips"]["gif_inputs"],
        "libvips의 libnsgif 빌드 입력과 고지 불일치",
    )
    return rows


def validate_load(actual, target, path, sha):
    expected = {
        "real": ["/tmp/run/" + path],
        "sha256": [sha],
        "version": {"semver": "8.18.7", "isGlobal": False, "isWasm": False},
        "node": "v26.15.1",
        "cpu": PLATFORMS[target].split("-")[1],
        "gif_input": True,
        "gif_output": True,
    }
    require(
        json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "로드 경로·내용·기능 불일치",
    )


def load(runtime, target, node, vips):
    files = {key: read(runtime / target / key, pin, 152 << 20) for key, pin in RUNTIME[target].items()}
    files.update([node, vips, ("probe.js", PROBE)])
    buf = BytesIO()
    with tarfile.open(mode="w", fileobj=buf) as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o500 if name == "node" else 0o400
            archive.addfile(info, BytesIO(data))
    cmd = [
        "docker",
        "run",
        "--pull=never",
        "--rm",
        "--platform",
        "linux/" + target.split("-")[1],
        "--network=none",
        "--cap-drop=ALL",
        "--read-only",
        "--security-opt=no-new-privileges",
        "--memory=640m",
        "--pids-limit=96",
        "--tmpfs",
        "/tmp:exec,size=220m,mode=1777",
        "--user",
        "1000:1000",
        "-i",
        IMAGE,
        "sh",
        "-ec",
        'mkdir /tmp/run; cd /tmp/run; tar x; LD_LIBRARY_PATH=/tmp/run ./node probe.js "$1"',
        "probe",
        node[0],
    ]
    result = subprocess.run(cmd, input=buf.getvalue(), capture_output=True, timeout=60, check=True)
    actual = json.loads(result.stdout)
    validate_load(actual, target, vips[0], digest(vips[1]))
    return dict(actual, environment=IMAGE, runtime=RUNTIME[target], probe_sha256=digest(PROBE))


def archives(media, index, versions, runtime, *, number=56):
    pins = catalog.expected(number)
    bundles = {}
    libraries = None
    for target, platform in PLATFORMS.items():
        names = ["@img/sharp-" + platform, "@img/sharp-libvips-" + platform]
        packages = {r["name"]: r for r in index["packages"] if r["name"] in names}
        require(set(packages) == set(names), "웹 의존성 누락")
        checked = {}
        for edition in ("standard", "google"):
            payload, _ = _dependencies(media, number, pins, edition, target)
            with ZipFile(BytesIO(payload)) as z:
                for name in names:
                    row = packages[name]
                    data = z.read(row["member"])
                    require(digest(data) == row["sha256"], "배포 패키지 지문 불일치")
                    checked[name] = _tar(data)
        binding, core = (checked[k] for k in names)
        facts = _vips(core, versions, target, packages[names[1]]["sha256"])
        require(libraries is None or libraries == facts["libraries"], "배포판별 구성 또는 고지 차이")
        libraries = facts["libraries"]
        (native,) = [n for n in binding if n.endswith(".node")]
        require(
            json.loads(binding["package.json"])["optionalDependencies"] == {names[1]: "1.3.4"},
            "네이티브 종속 버전 불일치",
        )
        addon = (names[0][5:] + "/" + native, binding[native])
        vips = (names[1][5:] + "/" + facts["native"], core[facts["native"]])
        result = load(runtime, target, addon, vips) if target in RUNTIME else None
        if target == "macos-arm64":
            rpath = "@loader_path/../../sharp-libvips-darwin-arm64/lib"
            link = "@rpath/libvips-cpp.8.18.7.dylib"
            require(
                link.encode() + b"\0" in addon[1]
                and link.encode() + b"\0" in vips[1]
                and rpath.encode() + b"\0" in addon[1],
                "Mac 참조 이름 불일치",
            )
        bundles[target] = {
            "sha256": {k: v["sha256"] for k, v in packages.items()},
            "binding_sha256": digest(addon[1]),
            "binary_sha256": digest(vips[1]),
            "runtime_check": result,
            "macos_reference_strings": [rpath, link] if result is None else [],
            "editions": ["standard", "google"],
        }
    return bundles, libraries


def report(media, work, *, number=56):
    spec, index_pin = scope.selected(number)
    source = media / f"Autograde-Sources-{spec.VERSION}"
    index = json.loads(read(source / "index.json", index_pin, 1 << 20))
    properties = read(
        source / "arm-node/vips/versions.txt",
        "c0ad634f7c2ac8994f831dd0bcb5c60043db7ba4ddd9cc2dbc3703b15f4ec7e5",
        4096,
    )
    bundles, libraries = archives(media, index, properties, work / "runtime", number=number)
    lock = inputs()
    rows = source_report(work / "cache", properties)
    for library in libraries:
        key = library["key"] or "nsgif-release"
        if key == "mozjpeg":
            key = "jpeg"
        rows[key]["notice_name"] = library["name"]
        rows[key]["declared_version"] = library["version"] or None
    require(all(row.get("notice_name") for row in rows.values()), "소스와 29개 고지의 대응 확인 필요")
    shared = [
        "빌드 명세에서 얻은 원본 28개와 별도 비교본 1개에 대해 파일 지문과 고지 후보를 기록했습니다.",
        "libnsgif 빌드 입력 4개와 COPYING은 NetSurf 1.0.0 원본과 같습니다. 바이너리의 별도 버전 표기는 없습니다.",
        "외부 패치 5개를 원본 23개 파일의 임시 사본에 적용했습니다. libvips 패치는 마지막 줄바꿈을 보완했습니다.",
    ]
    r = {v["title"]: v for v in index["cases"] if v["title"].startswith("@img/sharp-")}
    require(len(r) == 4, "설치판의 추가 검토 항목 수가 다릅니다.")
    cases = []
    for name, row in sorted(r.items()):
        platform = next(key for key, v in PLATFORMS.items() if name.endswith(v))
        bundle = bundles[platform]
        require(bundle["sha256"][name] == row["sha256"], "검토 항목의 패키지 불일치")
        vendor = name.startswith("@img/sharp-libvips-")
        runtime = bundle["runtime_check"]
        details = list(shared) if vendor else []
        if runtime:
            arch = "ARM64" if platform == "ubuntu-arm64" else "AMD64 에뮬레이션"
            description = f"Ubuntu 24.04 {arch} 환경에서 동봉된 libvips 8.18.7이 로드됐습니다."
            details.append(
                "Node.js 26.15.1에서 실제 경로와 바이너리 지문을 대조했습니다. GIF 버퍼 입력과 출력을 지원한다고 보고합니다."
            )
            details.append("로드한 경로 " + runtime["real"][0])
            if vendor:
                details.append(
                    "proxy-libintl은 28개 버전 목록에 있지만 빌드 스크립트에서 glibc Linux는 대상에서 제외합니다."
                )
        else:
            description = "macOS ARM64 바이너리의 libvips 8.18.7 참조 이름과 설치 상대 경로를 대조했습니다."
            details.append("Mac의 실제 로드 경로는 측정하지 않았습니다.")
        sources = [{"name": "빌드 명세", "url": lock["recipe"]["url"], "sha256": lock["recipe"]["sha256"]}]
        if vendor:
            for k, title in [("vips", "libvips 8.18.7"), ("nsgif-release", "NetSurf libnsgif 1.0.0")]:
                sources.append({"name": title, "url": lock[k]["url"], "sha256": lock[k]["sha256"]})
        else:
            for k in ("sharp", "vips"):
                meta = next(
                    p
                    for p in index["packages"]
                    if p["name"] == f"@img/{k if k == 'sharp' else 'sharp-libvips'}-linux-arm64"
                )
                pkg = meta["name"]
                sources.append(
                    {
                        "name": pkg,
                        "url": f"https://registry.npmjs.org/{pkg}/-/{pkg.split('/')[1]}-{meta['version']}.tgz",
                        "sha256": meta["sha256"],
                    }
                )
        remaining = (
            "공급자의 실제 빌드 기록, 정적 링크 목록, 대응 소스와 고지 제공 범위를 확인하세요."
            if vendor
            else "기관 서버에서 최종 로드 경로와 시스템 라이브러리 제공 범위를 확인하세요."
        )
        cases.append(
            {
                "id": row["id"],
                "summary": description,
                "checks": details,
                "remaining": remaining,
                "sources": sources,
            }
        )
    return {
        "release": spec.VERSION,
        "index_sha256": index_pin,
        "cases": cases,
        "original_build_reproduced": False,
        "production_approved": False,
        "redistribution_approved": False,
        "library_sources": rows,
        "inputs": lock,
        "bundles": bundles,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Obtain missing source archives over HTTPS")
    parser.add_argument("--output", type=Path, required=True)
    scope.option(parser)
    args = parser.parse_args()
    if args.fetch:
        acquire(args.work / "cache")
    data = report(args.media.resolve(), args.work, number=args.release)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(data, target, sort_keys=True, indent=2, ensure_ascii=False)
        target.write("\n")


if __name__ == "__main__":
    main()
