"""Inspect the actual Python 3.12 wheels and npm tarballs used by the school installers.

Only registry bytes allowed by the selected release are inspected. No package,
JavaScript, setup script or installer is executed. A target means a package is
available in the transfer set, not that it was observed running on a host.
"""
from __future__ import annotations

from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from . import delivery_wheels as wheels
from . import mac_trial_versions as versions
from . import mac_trial_web_notices as compiled
from . import portal_notices_npm as npm
from . import portal_notices_python as python
from . import prepare_offline_classroom as offline
from .installation_review import web

EDITIONS = {"standard": "표준판", "google": "Google 선택판"}
SYSTEMS = {"ubuntu-amd64": "Ubuntu x86-64", "macos-arm64": "Mac arm64"}
MIB = 1 << 20


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def _locks(server, edition, release):
    """Reuse the same release, checker, lockfile and marker validation as setup."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        for member in (offline.KIT, offline.WEB):
            (folder / member).write_bytes(server.read(f"{edition}/{member}"))
        label, files = offline.reviewed_release(folder)
        require(label == f"{release}-{edition}", "서버·점검기의 판과 배포 버전을 확인하세요.")
    return files


def _server_wheel(data):
    prefix = "Autograde-Institution-Python/source/release/"
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        entry, = (m for m in tar if m.name.startswith(prefix) and m.name.endswith(".whl"))
        require(entry.isfile() and 0 < entry.size <= 20 * MIB, "서버 설치 wheel을 확인하세요.")
        raw = tar.extractfile(entry).read()
    row = _inspect_wheel(Path(entry.name).name, raw, local=True)
    require(row[0][0]["name"] == "school-autograde", "서버 wheel 배포 이름을 확인하세요.")
    return row


def _inspect_wheel(name, raw, *, local=False):
    match = wheels.WHEEL.fullmatch(("server/" if local else "server/offline/") + name)
    require(match is not None, "wheel 파일명과 배포 버전을 확인하세요.")
    texts = {}
    with ZipFile(BytesIO(raw)) as archive:
        result = wheels._inspect(archive, match, texts)
    require(result["first_party"] == local, "서버와 제3자 설치 패키지의 위치가 다릅니다.")
    row = dict(group="server" if local else "python",
               name=wheels._canonical(result["name"]), version=result["version"],
               declared=result["declared"], notices=result["notices"], evidence=digest(raw),
               origin=name, note="자체 서버 wheel · 기관 계약 및 배포 범위 검토" if local else "Python 3.12")
    return [row], texts


def _check_wheel(package, installed, qa):
    match = wheels.WHEEL.fullmatch("server/offline/" + Path(package.member).name)
    require(match is not None, "지원하지 않는 wheel 이름입니다.")
    name = wheels._canonical(match[2])
    allowed = installed if name in installed else qa
    require(name in allowed and allowed[name][0] == match[3] and package.digest in allowed[name][1],
            "Python 버전 또는 패키지별 설치 해시가 다릅니다.")
    return name, "수업 서버" if allowed is installed else "설치 시험 전용"


def _next(files, links, digest_value):
    """Compare all compiled entries with the archived tree and reproduction receipts."""
    tree = {path: digest(raw) for path, raw in files.items()}
    versions.verify_tree(tree)
    rows = []
    for path in sorted(files):
        if path.endswith("/package.json"):
            row = compiled._compiled(compiled._COMPILED + path,
                                     lambda name: files[name.removeprefix(versions.BASE)], links)
            if row:
                rows.append(row)
    # satori has a notice but no package.json. Do not inherit @vercel/og's fields.
    alias = "@vercel/og/satori"
    require(set(links) == {compiled._COMPILED + alias}, "Next.js 하위 고지 위치가 다릅니다.")
    rows.append(dict(group="next", name=alias, version="", license="", source=versions.BASE + alias + "/LICENSE",
                     notices=links[compiled._COMPILED + alias]))
    receipt = versions.read_receipt()
    for row in rows:
        if not row["version"]:
            directory = row["source"].removeprefix(versions.BASE).rsplit("/", 1)[0]
            versions.apply(row, receipt.pop(directory), directory, tree, files.__getitem__)
    require(not receipt, "Next.js 하위 모듈의 버전 근거가 누락되었습니다.")
    versions.apply_reproduction(rows, tree, versions.read_reproduction())
    versions.apply_graph(rows, tree, versions.read_graph())
    for row in rows:
        origin = row.pop("source").removeprefix(versions.BASE)
        proof = row.pop("version_proof", {})
        row.update(group="npm-nested", origin="next/dist/compiled/" + origin,
                   evidence=tree[origin], parent_sha256=digest_value, declared=row.pop("license"),
                   note="Next.js 내장 · " + ("버전 재현 자료 대조" if proof.get("kind") == "reproduced"
                                          else "실행 코드·명세 대조" if row["version"] else "버전을 확정할 수 없음"))
    return rows


def _inspect_npm(data, spec):
    """The caller has checked SHA-512 from the authenticated lock for this entry."""
    package = spec["name"]
    top, nested, files, texts, links = [], [], {}, {}, {}
    prefix = "dist/compiled/"
    manifest = None
    # Only the fixed, verified npm archives are processed. Do not unpack on disk.
    total = 0
    with npm._LimitedGzip(fileobj=BytesIO(data), mode="rb") as stream, \
            tarfile.open(fileobj=stream, mode="r|") as archive:
        for item in archive:
            if item.isdir():
                continue
            root, sep, path = item.name.partition("/")
            require(sep and root and item.isfile() and not item.issparse()
                    and all(p not in ("", ".", "..") for p in path.split("/")), "npm 원본 경로가 잘못되었습니다.")
            # Match the executable tree checked by collect_mac_trial_versions.
            # Source maps are covered by the enclosing archive integrity.
            child = package == "next" and path.startswith(prefix) and not path.endswith(".map")
            notice = npm._NOTICE.fullmatch(path.rsplit("/", 1)[-1])
            if path != "package.json" and not (notice or child):
                continue
            total += item.size
            require(0 <= item.size < 3 * MIB and total <= 128 * MIB, "npm 원본의 크기가 예상 범위를 벗어납니다.")
            raw = archive.extractfile(item).read()
            if path == "package.json":
                require(manifest is None, "중복된 npm 명세입니다.")
                manifest = web._json(raw)
            if child:
                name = path.removeprefix(prefix)
                require(name not in files, "Next.js 내부 파일이 중복됩니다.")
                files[name] = raw
            if notice:
                require(raw.decode("utf-8").strip() and b"\0" not in raw and path not in texts,
                        "npm 고지 원문이 비어 있거나 중복되었습니다.")
                texts[path] = raw
                if child:
                    owner = "node_modules/next/" + path.rsplit("/", 1)[0]
                    links.setdefault(owner, []).append(path)
                elif "/" in path:
                    nested.append(dict(group="npm-nested", name=package + "/" + path.rsplit("/", 1)[0],
                                       origin=package + "/" + path, version="", declared="", notices=[path],
                                       evidence=digest(raw), note="패키지 내 별도 고지입니다. 구성요소 이름과 버전을 확인하세요."))
                else:
                    top.append(path)
        while stream.read(65536):
            pass
    require(manifest and manifest["name"] == package and manifest["version"] == spec["version"]
            and manifest.get("license", "") == spec["license"], "잠금 파일과 npm 원본의 이름·버전·선언이 다릅니다.")
    pin = digest(data)
    if package == "next":
        require(spec["integrity"] == versions.SRI, "지원하는 Next.js 배포 원본을 확인하세요.")
        nested += _next(files, links, pin)
    label = "개발·빌드" if spec["dev"] else "웹 서버"
    if spec["optional"]:
        label += " · 선택 의존성"
    row = dict(group="npm", name=package, origin=spec["path"], version=spec["version"],
               declared=spec["license"], evidence=pin, notices=sorted(top), note=label,
               integrity=spec["integrity"])
    return [row, *nested], texts


def _set(files, target, archive, cache):
    """Validate every byte before using or reusing inspection results."""
    packages, modules = offline.dependencies(files, target)
    specs = web._expected(files["package-lock.json"], files["package.json"])
    module = {p.member: specs[path] for path, p in modules.items()}
    installed = python._requirements(files["server-requirements.txt"])
    qa = python._requirements(files["qa-requirements.txt"])
    require(not installed.keys() & qa.keys(), "서버와 시험 명세가 겹칩니다.")
    seen = set()
    with offline._input(archive, offline.MAX_BUNDLE) as stream, ZipFile(stream) as z:
        for package in packages:
            raw = z.read(package.member)
            package.verify(raw)
            key = (package.member, package.digest)
            if package.member in module:
                if key not in cache:
                    cache[key] = _inspect_npm(raw, module[package.member])
            else:
                name, use = _check_wheel(package, installed, qa)
                require(name not in seen, "대상 장비에 중복된 Python 패키지가 있습니다.")
                seen.add(name)
                if key not in cache:
                    rows, texts = _inspect_wheel(Path(package.member).name, raw)
                    rows[0]["note"] += " · " + use
                    cache[key] = rows, texts
            yield cache[key]
    require(seen == installed.keys() | qa.keys(), "설치 또는 점검에 필요한 Python 패키지가 누락되었습니다.")


def collect(server, release, transfer, add):
    cache, transfers = {}, {}
    for edition, title in EDITIONS.items():
        files = _locks(server, edition, release)
        wheel = _server_wheel(server.read(f"{edition}/{offline.KIT}"))
        for target, label in SYSTEMS.items():
            zip_name = f"{edition}/{target}.zip"
            path = transfer / zip_name
            scope = f"{title} · {label}"
            add(scope, *wheel)
            result = offline.verify(files, path)
            require(result["target"] == target, "의존성 ZIP 대상 운영체제가 다릅니다.")
            for rows, texts in _set(files, target, path, cache):
                add(scope, rows, texts)
            with offline._input(path, offline.MAX_BUNDLE) as stream:
                require(file_digest(stream, "sha256").hexdigest() == result["sha256"],
                        "검토 중 의존성 ZIP이 변경되었습니다.")
            transfers[zip_name] = result["sha256"]
    return transfers
