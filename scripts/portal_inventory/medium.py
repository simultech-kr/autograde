"""Read the released dependency bytes, including Ubuntu ARM64. Never run package code."""
from base64 import b64encode
from collections import Counter
from email.parser import BytesParser
from hashlib import file_digest, sha512
from io import BytesIO
import json
from pathlib import PurePosixPath
import re
import tarfile
from zipfile import ZipFile

from scripts import build_cohort_receiving as kit, maintenance_notices, next_semver_rebuild as replacement
from scripts import ubuntu_room
from scripts.delivery_signature.verify import _regular
from scripts.institution_packages import require, digest

FIELD = "Autograde-Ubuntu-Field-R10.49.49"
FIELD_DIGEST = "9b163b14c93fe27461584386c8e7e2c49b37438ece88fd5acc02569b1f467f4a"
MEDIA = {
    "R10.49.49": (576152364, FIELD_DIGEST),
    "R10.49.50": (576193340, "fd661fcd6a2ed4e644e41222389a2c0020eb6337a79baf21c3fda0516fa51b69"),
}
ORIGIN = "Autograde-Python-R10.49.18/operations/offline"
TEXT = re.compile(r"(licen[sc]e|copyright|copying|notice|third[-_]?party[-_]?notices?)(?:[._-].*)?", re.I)
QA = {
    "iniconfig": "f631c04d2c48c52b84d0d0549c99ff3859c98df65b3101406327ecc7d53fbf12",
    "packaging": "d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c",
    "pluggy": "e920276dd6813095e9377c0bc5566d94c932c33b27a3e3945d8389c374dd4746",
    "pygments": "2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9",
    "pytest": "872f880de3fc3a5bdc88a11b39c9710c3497a547cfa9320bc3c5e62fbf272e79",
}


def packages(folder, version="R10.49.49"):
    """Only consume authenticated sub-ZIPs from the same open file as the field check."""
    require(version in MEDIA, "지원하는 Ubuntu 점검 ZIP 버전을 확인하세요.")
    expected_size, pin = MEDIA[version]
    name = f"Autograde-Ubuntu-Field-{version}"
    with _regular(folder / name / (name + ".zip")) as (source, size):
        require(size == expected_size and file_digest(source, "sha256").hexdigest() == pin,
                f"Ubuntu 점검 ZIP이 {version} 원본과 다릅니다.")
        source.seek(0)
        with ZipFile(source) as archive:
            for cpu in ("amd64", "arm64"):
                for ed, pin in ubuntu_room.BUNDLES[cpu].items():
                    path = f"offline/{ed}/ubuntu-{cpu}.zip"
                    data = archive.read(f"{name}/{path}")
                    require(digest(data) == pin, "Ubuntu 의존성 묶음을 확인하세요.")
                    yield f"{ed}/ubuntu-{cpu}", path, data
    for ed in ("standard", "google"):
        path = f"{ed}/macos-arm64"
        data = kit._read(folder / ORIGIN / (path + ".zip"), 120 << 20)
        require(digest(data) == maintenance_notices.PACKS["R10.49.18-" + path], "macOS 기준 파일이 다릅니다.")
        yield path, f"{ORIGIN}/{path}.zip", data


def _text(notices, raw):
    name = "notices/" + digest(raw) + ".txt"
    raw.decode("utf-8")
    require(0 < len(raw) <= 1 << 20 and b"\0" not in raw, "고지 원문을 확인하세요.")
    notices[name] = raw
    return name


def _npm(data, lock, notices, wanted):
    integrity = "sha512-" + b64encode(sha512(data).digest()).decode()
    require(integrity == lock["integrity"], "설치 잠금 파일과 npm 압축 파일이 다릅니다.")
    selected, texts, native, manifest, seen = {}, {}, {}, None, set()
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as tar:
        for member in tar:
            if not member.isfile():
                continue
            # npm strips the first directory. Some @types archives use the type name.
            root, sep, name = member.name.partition("/")
            require(sep and root not in {"", ".", ".."} and name not in seen
                    and not any(p in {"", ".", ".."} for p in name.split("/")) and "\\" not in name,
                    "npm 파일 경로가 올바르지 않습니다.")
            seen.add(name)
            text = "/" not in name and TEXT.fullmatch(name)
            binary = name.endswith((".node", ".wasm", ".dylib")) or re.search(r"\.so(\.[\d.]+)?$", name)
            if name not in wanted and not text and not binary and name != "package.json":
                continue
            require(member.size <= 200 << 20, "npm 구성요소가 너무 큽니다.")
            raw = tar.extractfile(member).read()
            if name == "package.json":
                manifest = json.loads(raw)
            if text:
                texts[name] = _text(notices, raw)
            if binary:
                native[name] = digest(raw)
            if name in wanted:
                require(name not in selected, "반복된 npm 파일 경로입니다.")
                selected[name] = digest(raw)
    require(manifest and (manifest["name"], manifest["version"]) == (lock["name"], lock["version"]),
            "npm 명세와 설치 버전이 다릅니다.")
    require(selected == wanted, f"웹 구성 파일이 기존 검토 근거와 다릅니다. {lock['name']}")
    return dict(name=lock["name"], version=lock["version"], lock_path=lock["path"],
                role="optional" if lock["optional"] else "build" if lock["dev"] else "web",
                declared=lock["license"], included_notices=texts, native_files=native, matched_files=selected)


def _wheel(data, notices):
    with ZipFile(BytesIO(data)) as whl:
        metadata, = [p for p in whl.namelist() if p.endswith(".dist-info/METADATA")]
        info = BytesParser().parsebytes(whl.read(metadata), headersonly=True)
        name = re.sub(r"[-_.]+", "-", info["Name"]).lower()
        version = info["Version"]
        texts, native = {}, {}
        for path in whl.namelist():
            if path.endswith("/"):
                continue
            if TEXT.fullmatch(PurePosixPath(path).name) or ".dist-info/licenses/" in path:
                texts[path] = _text(notices, whl.read(path))
            if path.endswith((".so", ".dylib", ".pyd")):
                native[path] = digest(whl.read(path))
        return dict(name=name, version=version, role="qa" if name in QA else "python",
                    declared=info.get("License-Expression") or "", included_notices=texts, native_files=native)


def _expected(items):
    expected = {"next": {"package.json": replacement.NEXT_MANIFEST,
                         **{"dist/compiled/semver/" + k: v for k, v in replacement.ORIGINAL.items()}}}
    for item in items:
        if item["group"] == "npm":
            parent, path = item["name"], ""
        else:
            parent, rest = item["entry"].split("/", 1)
            path = rest.rsplit("/", 1)[0] + "/"
        for name, pin in item["installed_files"].items():
            current = expected.setdefault(parent, {})
            require(current.setdefault(path + name, pin) == pin, "서로 다른 웹 파일 검토 기준입니다.")
    return expected


def collect(folder, locks, items, notices, *, version="R10.49.49"):
    """Observe all bytes on the field medium separately from the prior reference selection."""
    require(version in MEDIA and locks.get("release", "R10.49.49") == version,
            "서버 잠금 파일과 Ubuntu 점검 ZIP의 버전이 다릅니다.")
    expected = _expected(items)
    npm = {p["path"]: p for p in locks["npm"]}
    require(len(npm) == len(locks["npm"]), "반복된 npm 잠금 경로입니다.")
    checked, packs = {}, {}
    targets = {f"{ed}/{os}" for ed in ("standard", "google")
               for os in ("ubuntu-arm64", "ubuntu-amd64", "macos-arm64")}
    source = packages(folder) if version == "R10.49.49" else packages(folder, version)
    for target, path, raw in source:
        require(target in targets and target not in packs, "의존성 묶음의 판 또는 환경을 확인하세요.")
        ed = target.split("/")[0]
        requirements = locks["editions"][ed]["python"]
        packs[target] = dict(path=path, sha256=digest(raw), current_media="/ubuntu-" in target)
        seen, names, qa, parents = set(), set(), set(), set()
        with ZipFile(BytesIO(raw)) as z:
            manifest = json.loads(z.read("dependencies.json"))["files"]
            require(sorted(z.namelist()) == sorted([*manifest, "dependencies.json"]), "의존성 파일 목록이 다릅니다.")
            for key, pin in sorted(manifest.items()):
                data = z.read(key)
                is_npm = key.startswith("npm/")
                actual = "sha512:" + sha512(data).hexdigest() if is_npm else "sha256:" + digest(data)
                require(pin == actual, "오프라인 명세와 패키지 내용이 다릅니다.")
                sha = digest(data)
                if sha not in checked:
                    if is_npm:
                        lock = npm.get("node_modules/" + key[4:].rsplit("/", 1)[0])
                        require(lock is not None, "npm 파일과 일치하는 잠금 경로가 없습니다.")
                        item = _npm(data, lock, notices, expected.get(lock["name"], {}))
                    else:
                        require(key.startswith("wheels/") and key.endswith(".whl"), "wheel 경로를 확인하세요.")
                        item = _wheel(data, notices)
                    checked[sha] = dict(**item, sha256=sha, member=key, targets=[], kind="npm" if is_npm else "wheel")
                row = checked[sha]
                require(row["member"] == key and sha not in seen, "압축 파일 경로가 다릅니다.")
                row["targets"].append(target)
                seen.add(sha)
                if is_npm:
                    parents.add(row["name"])
                elif row["role"] == "qa":
                    require(QA.get(row["name"]) == sha, "시험용 wheel 지문을 확인하세요.")
                    qa.add(row["name"])
                else:
                    name = row["name"]
                    require(name in requirements and name not in names and row["version"] == requirements[name]["version"]
                            and sha in requirements[name]["allowed_sha256"], "서버 wheel 잠금 목록을 확인하세요.")
                    names.add(name)
        require(names == requirements.keys() and qa == QA.keys(), "필수 wheel 누락")
        require({"next", "undici"}.intersection(expected) <= parents, "내장 웹 구성요소 누락")
        packs[target]["members"] = len(seen)
    require(set(packs) == targets, "점검 자료가 누락되었습니다.")
    require(expected.keys() <= {x["name"] for x in checked.values() if x["kind"] == "npm"},
            "웹 구성의 상위 패키지 누락")
    for item in items:
        if item["group"] == "npm":
            source = checked.get(item["evidence"])
            require(source is not None and source["kind"] == "npm" and source["name"] == item["name"]
                    and source["version"] == item.get("version")
                    and source["lock_path"] == "node_modules/" + item["name"], "npm 원본을 확인할 수 없습니다.")
    rows = sorted(checked.values(), key=lambda x: (x["kind"], x["name"], x["version"], x["member"]))
    return dict(release=version, field_sha256=MEDIA[version][1], archives=packs, packages=rows,
                count_by_kind=dict(Counter(row["kind"] for row in rows)),
                unused_npm_paths=sorted(set(npm) - {x["lock_path"] for x in rows if x["kind"] == "npm"}),
                full_sbom=False, redistribution_approved=False, production_approved=False)
