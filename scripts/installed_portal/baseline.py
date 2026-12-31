"""Build the independent .50 comparison inventory only from known release bytes."""
from base64 import b64encode
from collections import Counter
from hashlib import sha512
from io import BytesIO
import json
from pathlib import PurePosixPath
import re
import stat
import tarfile
from zipfile import ZipFile

from scripts import assemble_ux_delivery, build_cohort_receiving as kit, build_portal_inventory
from scripts import build_portal_receiving as operator, next_semver_rebuild as replacement
from scripts.installation_review import python_env, web
from scripts.institution_packages import digest, require
from scripts.portal_inventory import medium
from scripts.portal_update import ux_release

VERSION = ux_release.VERSION
INDEX_PIN = "ca28ebafee4c0589ae0de32ba865f7a5c8dd2128efdd71f1a931e44c509cfd74"
EVIDENCE = "f05d257f380dda78798ad876fa18cec21ec5c708636c8cdf51c65b813f1a38c3"
SITE = ".venv/lib/python3.12/site-packages"
NPM = "source/web/node_modules"
SEMVER = "next/dist/compiled/semver"
FALLBACK = {"@emnapi/runtime", "@img/sharp-wasm32"}
NATIVE = re.compile(r"\.(?:node|wasm|dylib|pyd|so(?:\.[0-9.]+)?)$")
MAX_FILE = 200 << 20


def _component(group, name, version, source, files, **details):
    """Only reviewed plain paths end up in the verifier or a report."""
    require(files and len(files) <= 20000 and len(set(p.casefold() for p in files)) == len(files),
            "설치 경로가 중복되었습니다.")
    for path in files:
        require(len(path) < 1024 and path.isascii() and path.isprintable() and "\\" not in path and
                path.startswith(("source/", SITE + "/")) and
                all(part not in ("", ".", "..") for part in path.split("/")), "설치 대상 경로를 확인하세요.")
    return dict(name=name, version=version, group=group, origin_sha256=source, files=files,
                notices=sum(bool(medium.TEXT.fullmatch(PurePosixPath(p).name) or ".dist-info/licenses/" in p)
                            for p in files),
                native=sum(bool(NATIVE.search(p)) for p in files), **details)


def _wheel(raw, group, name, version):
    files = {}
    with ZipFile(BytesIO(raw)) as package:
        for member in package.infolist():
            path = member.filename
            if member.is_dir() or path.endswith(".dist-info/RECORD") or ".data/scripts/" in path:
                continue  # pip rewrites console scripts and the installed file list.
            key = SITE + "/" + path
            require(member.file_size <= MAX_FILE and key not in files and ".data/" not in path and
                    stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG), "wheel 설치 경로를 확인하세요.")
            files[key] = (member.file_size, digest(package.read(member)))
        metadata, = [p for p in package.namelist() if p.endswith(".dist-info/METADATA")]
        require(python_env._metadata(package.read(metadata))[:2] == (name, version), "Python 패키지 명세가 다릅니다.")
    return _component(group, name, version, digest(raw), files)


def _server(tarball, edition):
    prefix = "Autograde-Institution-Python/source/"
    with tarfile.open(fileobj=BytesIO(tarball), mode="r:gz") as archive:
        def read(path):
            return archive.extractfile(prefix + path).read()
        manifest_path = ".autograde-source-manifest.json"
        source = json.loads(read(manifest_path))
        # deploy.copy_source writes the same map with sorted path keys.
        normalized = (json.dumps(source, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
        files = {"source/" + manifest_path: (len(normalized), digest(normalized))}
        for name, pin in source.items():
            files["source/" + name] = (archive.getmember(prefix + name).size, pin)
        payload = _component("source", "Autograde " + edition, VERSION, digest(tarball), files)
        wheel, = [name for name in source if name.endswith(".whl")]
        server = _wheel(read(wheel), "server", "school-autograde", "0.1.0")
        packages = web._expected(read("web/package-lock.json"), read("web/package.json"))
        dependencies = python_env._requirements(read("release/server-requirements.txt"), 12)
        vendor = "scripts/deploy/web_vendor/semver/"
        fixed = {}
        for name, pin in replacement.UPDATED.items():
            raw = read(vendor + name)
            require(digest(raw) == pin, "내장 semver 교체 코드가 다릅니다.")
            fixed[f"{NPM}/{SEMVER}/{name}"] = (len(raw), pin)
        patch = _component("semver", "Next.js 내장 semver", "7.8.6",
                           digest(read("scripts/deploy/web_vendor/provenance.json")), fixed)
    return [payload, server, patch], packages, dependencies


def _npm(raw, spec):
    root = "source/web/" + spec["lock_path"]
    files, removed = {}, {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as archive:
        for member in archive:
            if member.isdir():
                continue
            name = member.name.partition("/")[2]
            path = root + "/" + name
            require(member.isfile() and member.size <= MAX_FILE and path not in files, "npm 파일 구성이 다릅니다.")
            value = digest(archive.extractfile(member).read())
            if path.startswith(f"{NPM}/{SEMVER}/"):
                removed[name.rsplit("/", 1)[1]] = value
            else:
                files[path] = (member.size, value)
    if spec["name"] == "next":
        require(removed == replacement.ORIGINAL, "기존 semver 원본이 다릅니다.")
    require(root + "/package.json" in files, "웹 구성요소의 명세가 없습니다.")
    return _component("npm", spec["name"], spec["version"], digest(raw), files,
                      fallback=spec["name"] in FALLBACK, lock_path=spec["lock_path"])


def _review(archive, components):
    """Relate a case to a package or containing ZIP, never infer a licence from a match."""
    cases = json.loads(archive.read("review.json"))["rows"]
    require(len(cases) == len({r["id"] for r in cases}) == 50, "검토 건수를 확인하세요.")
    result = []
    for item in cases:
        pin = item["sha256"]
        group = item["group"]
        if group == "시험 도구":
            keys = []
        elif group == "브라우저 실습":
            path = "source/release/Autograde-Python-Lab.zip"
            keys = [k for k, c in components.items() if c["group"] == "source" and
                    c["files"][path][1] == "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"]
        elif group == "웹 내장 코드":
            entry = (SEMVER + "/index.js" if item["id"] == "component-0198"
                     else json.loads(archive.read(item["path"]))["facts"]["matched_entry"])
            path = NPM + "/" + entry
            keys = [k for k, c in components.items() if path in c["files"] and c["files"][path][1] == pin]
        else:
            keys = [k for k, c in components.items() if c["origin_sha256"] == pin]
        require(len(keys) == {"시험 도구": 0, "브라우저 실습": 2}.get(group, 1),
                "설치 기준과 검토 자료의 연결을 확인하세요.")
        result.append({**{k: item[k] for k in ("id", "group", "title", "version", "sha256")}, "keys": keys})
    return result


def build(media):
    """Only the pinned operator content, known offline archives and reviewed index supply paths."""
    name = f"Autograde-Portal-Evidence-{VERSION}"
    evidence = kit._read(media / name / (name + ".zip"), 8 << 20)
    require(digest(evidence) == EVIDENCE, "원본 검토 자료의 지문이 다릅니다.")
    with ZipFile(BytesIO(evidence)) as archive:
        raw = archive.read("packages.json")
    require(digest(raw) == INDEX_PIN, "R10.49.50 배포 매체 목록을 확인하세요.")
    index = json.loads(raw)
    data = kit.snapshot(media, operator.UX_PACKAGES)[operator.UX_OPERATOR]
    operator.check_ux_operator(data)
    kits, meta, _ = build_portal_inventory._servers(data, assemble_ux_delivery)
    components, profiles = {}, {}

    def add(component):
        key = digest(json.dumps(component, sort_keys=True, separators=(",", ":")).encode())
        components[key] = component
        return key

    servers, locks, wheels = {}, {}, {}
    for edition, tarball in kits.items():
        rows, locks[edition], wheels[edition] = _server(tarball, edition)
        servers[edition] = [add(row) for row in rows]

    cached = {}
    for target, _, archive in medium.packages(media, VERSION):
        edition = target.split("/")[0]
        entries = {r["member"]: r for r in index["packages"] if target in r["targets"]}
        require(digest(archive) == index["archives"][target]["sha256"], "오프라인 설치 파일 지문이 다릅니다.")
        rows = servers[edition].copy()
        with ZipFile(BytesIO(archive)) as package:
            require(sorted(package.namelist()) == sorted([*entries, "dependencies.json"]),
                    "패키지 개수와 원본 목록이 다릅니다.")
            python = {}
            for member, spec in sorted(entries.items()):
                raw = package.read(member)
                pin = digest(raw)
                require(spec["sha256"] == pin, "배포 패키지의 지문이 다릅니다.")
                if spec["role"] == "qa":
                    continue
                is_npm = spec["kind"] == "npm"
                if is_npm:
                    entry = locks[edition][spec["lock_path"]]
                    require(entry["integrity"] == "sha512-" + b64encode(sha512(raw).digest()).decode()
                            and entry["version"] == spec["version"] and entry["name"] == spec["name"]
                            and (spec["name"] not in FALLBACK or entry["optional"]), "웹 잠금 목록이 다릅니다.")
                else:
                    python[spec["name"]] = spec["version"]
                if pin not in cached:
                    row = _npm(raw, spec) if is_npm else _wheel(raw, "python", spec["name"], spec["version"])
                    cached[pin] = add(row)
                rows.append(cached[pin])
            require(python == wheels[edition], "서버 의존성 목록이 다릅니다.")
        counts = Counter(components[k]["group"] for k in rows)
        require(len(rows) == len(set(rows)) and counts == dict(source=1, server=1, semver=1, npm=68,
                python=12 if edition == "standard" else 20), "설치 환경별 패키지 수가 다릅니다.")
        paths = [p for k in rows for p in components[k]["files"]]
        require(len(paths) == len({p.casefold() for p in paths}), "설치본 기준 경로가 중복됩니다.")
        profiles[target] = rows
    require(len(profiles) == 6, "판별 기준이 누락되었습니다.")
    with ZipFile(BytesIO(evidence)) as archive:
        review = _review(archive, components)
    return dict(release=VERSION, components=components, profiles=profiles, index_sha256=INDEX_PIN,
                review=review, evidence_sha256=EVIDENCE,
                server_sha256=ux_release.ARCHIVES, operator_sha256=digest(data), production_approved=False)
