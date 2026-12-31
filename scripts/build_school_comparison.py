"""Reconstruct the four R10.49.23 installed file sets without trusting a live server.

Only the release desk runs this builder. A school needs the resulting pyz and
a separately verified reference hash. No distribution files are embedded.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_opening_inventory as opening
from scripts import build_readiness_evidence as evidence
from scripts import prepare_offline_classroom as offline
from scripts.installation_review import python_env
from scripts.institution_packages import digest, require
from scripts.institution_semver_inventory import EMBEDDED, PACKS

SOURCE = "source"
PYTHON = ".venv/lib/python3.12/site-packages"
WEB = "source/web/node_modules"
LAB = "release/Autograde-Python-Lab.zip"
MANIFEST = ".autograde-source-manifest.json"
ROOT = Path(__file__).resolve().parent


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def put(tree, path, content, owner):
    require(path not in tree and "\\" not in path and all(p not in ("", ".", "..") for p in path.split("/")),
            "중복되거나 잘못된 배포 경로입니다.")
    tree[path] = [owner, len(content), digest(content)]


def source_files(raw):
    table = {}
    package = {}
    prefix = "Autograde-Institution-Python/source/"
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as t:
        for member in t:
            if not member.name.startswith(prefix) or member.isdir():
                continue
            require(member.isreg() and member.size <= 16 << 20, "서버 파일 종류를 확인하세요.")
            path = member.name[len(prefix):]
            data = t.extractfile(member).read()
            put(table, path, data, "browser" if path == LAB else "source")
            if path == MANIFEST or path.endswith(".whl") or path.startswith("scripts/deploy/web_vendor/semver/"):
                package[path] = data
    manifest = json.loads(package[MANIFEST])
    require(all(k in table and table[k][2] == v for k, v in manifest.items()) and LAB in manifest,
            "설치 원본 목록이 일치하지 않습니다.")
    require(package.keys() - {MANIFEST} <= manifest.keys(), "명세에 없는 설치 구성요소입니다.")
    # Deployment copies only the manifest entries, not the companion manuals.
    table = {k: v for k, v in table.items() if k == MANIFEST or k in manifest}
    # The installer's snapshot can reorder keys. Match the complete mapping.
    table[MANIFEST][2] = digest(encode(manifest))
    wheel, = (v for k, v in package.items() if k.endswith(".whl"))
    prefix = "scripts/deploy/web_vendor/semver/"
    vendor = {k.removeprefix(prefix): v for k, v in package.items() if k.startswith(prefix)}
    require(set(vendor) == {"LICENSE", "index.js", "package.json"}, "웹 갱신 파일을 확인하세요.")
    return table, wheel, vendor


def wheel_files(tree, data, selected):
    with ZipFile(BytesIO(data)) as wheel:
        info, = (n for n in wheel.namelist() if n.endswith(".dist-info/METADATA"))
        name, version, _ = python_env._metadata(wheel.read(info))
        if name not in selected:  # transfer includes five QA-only wheels
            return None
        require(selected[name] == version, "Python 구성요소 버전이 다릅니다.")
        for item in wheel.infolist():
            if item.is_dir() or item.filename.endswith(".dist-info/RECORD"):
                continue  # pip regenerates RECORD on the target
            if ".data/scripts/" in item.filename:
                continue  # installed outside site-packages with a rewritten shebang
            require(".data/" not in item.filename and item.file_size <= 32 << 20, "wheel 설치 경로를 확인하세요.")
            put(tree, item.filename, wheel.read(item), name)
    return name


def npm_files(tree, data, folder, binaries):
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as npm:
        for entry in npm:
            if entry.isdir():
                continue
            prefix, sep, path = entry.name.partition("/")
            require(prefix and sep and entry.isreg() and not entry.issparse() and entry.size <= 160 << 20,
                    "npm 구성요소 파일이 잘못되었습니다.")
            body = npm.extractfile(entry).read()
            put(tree, folder + "/" + path, body, folder)
            if path == "package.json":
                commands = json.loads(body).get("bin", {})
                if isinstance(commands, str):
                    commands = {folder.split("/")[-1]: commands}
                require(isinstance(commands, dict), "실행 파일 형식을 확인하세요.")
                for cmd, dest in commands.items():
                    key = ".bin/" + cmd
                    require(key not in binaries and cmd not in {"", ".", ".."} and not {"/", "\\", "\x00"}.intersection(cmd)
                            and "/node_modules/" not in folder and isinstance(dest, str),
                            "실행 파일 연결을 확인하세요.")
                    target = folder + "/" + dest.removeprefix("./")
                    require("\\" not in target and "\x00" not in target
                            and all(p not in ("", ".", "..") for p in target.split("/")), "실행 경로를 확인하세요.")
                    binaries[key] = "../" + target


def patched(tree, vendor):
    # The reviewed transfer is the upstream tree. Only replace the three
    # entries that the kit deliberately installs before the Next.js build.
    expected = {EMBEDDED + "/" + k for k in vendor}
    require({p for p in tree if p.startswith(EMBEDDED + "/")} == expected, "내장 semver 원본이 다릅니다.")
    for path in sorted(expected):
        del tree[path]
        put(tree, path, vendor[Path(path).name], "next")


def dependencies(raw, edition, target, bundle):
    source, wheel, vendor = source_files(raw)
    locks = opening._locks(raw, edition)
    origin = offline.baseline(locks)
    pack_pin = PACKS[origin + "/" + target]
    payload = offline.local(bundle, 112 << 20)
    require(digest(payload) == pack_pin, "기관 설치판 또는 장비가 의존성 묶음과 다릅니다.")
    packages, modules = offline.dependencies(locks, target)
    folders = {pkg.member: k.removeprefix("node_modules/") for k, pkg in modules.items()}
    selected = python_env._requirements(locks["server-requirements.txt"], 12)
    selected["school-autograde"] = "0.1.0"
    py, web, bins = {}, {}, {}
    names = {wheel_files(py, wheel, selected)}
    with ZipFile(BytesIO(payload)) as z:
        require(offline._read_manifest(z) == offline.manifest(target, packages, origin=origin),
                "의존성 원본 목록을 확인하세요.")
        for pkg in packages:
            data = z.read(pkg.member)
            pkg.verify(data)
            if pkg.member in folders:
                npm_files(web, data, folders[pkg.member], bins)
            else:
                names.add(wheel_files(py, data, selected))
    require(names - {None} == set(selected), "설치할 Python 패키지가 누락되었습니다.")
    patched(web, vendor)
    require(all(v[3:] in web for v in bins.values()), "웹 실행 파일 대상이 없습니다.")
    return dict(roots={SOURCE: source, PYTHON: py, WEB: web}, bins=bins, kit=digest(raw), transfer=pack_pin)



def review_rows(rows, scope, roots):
    """Map review IDs to exact artifacts, not inferred licenses or running code."""
    result = []
    for item in rows:
        if not item["issues"] or scope not in item["targets"]:
            continue
        group = item["group"]
        name = item["name"]
        if group == "browser":
            root, entry = SOURCE, LAB
        elif group == "npm":
            root, entry = WEB, item["origin"].removeprefix("node_modules/") + "/package.json"
        elif group == "npm-nested":
            root, entry = WEB, item["origin"]
        else:
            require(group in {"python", "server"}, "검토 대상이 아닙니다.")
            root = PYTHON
            entry, = (p for p, (owner, *_) in roots[root].items()
                      if owner == name and p.endswith(".dist-info/METADATA"))
        require(entry in roots[root], f"검토 원본을 찾을 수 없습니다. {name}")
        owner = roots[root][entry][0]
        result.append(dict(name=name, group=group, evidence=item["evidence"], owner=owner, root=root,
                           entry=entry, sha256=roots[root][entry][2]))
    require(len(result) == len({r["evidence"] for r in result}) == 32, "대상별 추가 검토 목록을 확인하세요.")
    return result


def contents(release, offline_dir):
    report, kits, _ = evidence._read_pair(release, delivery=True)
    files = {"__main__.py": (ROOT / "school_comparison.py").read_bytes()}
    identifiers = set()
    for edition, kit in sorted(kits.items()):
        for target in ("macos-arm64", "ubuntu-amd64"):
            scope = edition + "/" + target
            ref = dependencies(kit, edition, target, offline_dir / (scope + ".zip"))
            roots = ref.pop("roots")
            ref["review"] = review_rows(report["components"], scope, roots)
            identifiers.update(r["evidence"] for r in ref["review"])
            # Store shared trees only once. Duplicates must agree byte-for-byte.
            for path, table in ((edition + ".json", roots[SOURCE]), (target + ".json", roots[WEB]),
                                (scope + "-py.json", roots[PYTHON])):
                raw = encode(table)
                require(files.setdefault(path, raw) == raw, "서버 또는 웹 파일 기준이 서로 다릅니다.")
            files[scope + ".json"] = encode(dict(ref, release=report["release"], scope=scope,
                                                report_sha256=evidence.web.DELIVERY_REPORT_SHA256))
    require(len(identifiers) == 36, "근거 목록이 일치하지 않습니다.")
    return files


def build(release, offline_dir, output, check=False):
    return write_tool(contents(release, offline_dir), output, check)


def write_tool(files, output, check=False):
    """Use the same deterministic zipapp encoding for independently pinned releases."""
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for key, raw in sorted(files.items()):
            info = ZipInfo(key)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, raw, compress_type=ZIP_DEFLATED)
    content = data.getvalue()
    output = output.absolute()
    require(output.parent.resolve(strict=True) == output.parent, "출력 폴더는 실제 경로를 사용하세요.")
    if check:
        require(offline.local(output, 8 << 20) == content, "설치 검증 도구를 다시 확인하세요.")
    else:
        with output.open("xb") as stream:
            stream.write(content)
    return sha256(content).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("release", "offline", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    print(build(args.release.absolute(), args.offline.absolute(), args.output, args.check))
