"""Offline dependency crosswalk for the two institutional bicycle servers.

The caller verifies the two release directories against independently pinned
SHA256SUMS first. No package installation, network access or archive extraction.
Only the CPython 3.12 / npm selection for the two reviewed machines is covered.
"""
from __future__ import annotations

from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile


EDITIONS = ("standard", "google")
MACHINES = ("macos-arm64", "ubuntu-amd64")
TARGETS = {f"{edition}/{machine}" for edition in EDITIONS for machine in MACHINES}
PREFIX = "Autograde-Institution-Python/source/"
REQUIREMENTS = "release/server-requirements.txt"
LOCK = "web/package-lock.json"
LAB = "release/Autograde-Python-Lab.zip"
VENDOR = "scripts/deploy/web_vendor/semver/"
PROVENANCE = "scripts/deploy/web_vendor/provenance.json"
# The old machine receipts bind package-lock.json but not the top-level manifest.
# Pin the matching package.json from both original R10.49.32 server archives.
PACKAGE_SHA = "3c4b984eadc04ccb20a2fb3ddcfdcc0d1449a1744d70680f2401d0217323a9fc"


def _require(condition, label):
    if not condition:
        raise ValueError(f"기관 설치판 의존성 대조 실패 · {label}")


def _sha(data):
    return sha256(data).hexdigest()


def _zip_file(archive, path):
    entry = archive.getinfo(path)
    _require(archive.namelist().count(path) == 1 and entry.file_size <= 32 << 20, path)
    return archive.read(entry)


def _pins(reference, report, scope, edition):
    """Require the same installation inputs for both prior machine receipts."""
    pins = None
    for machine in MACHINES:
        target = f"{edition}/{machine}"
        raw = (reference / f"inventory/{target}.zip").read_bytes()
        _require(_sha(raw) == report["transfers"][target]["inventory_sha256"], target)
        with ZipFile(BytesIO(raw)) as archive:
            kit = json.loads(_zip_file(archive, "report.json"))["kit"]
        env = scope["environments"][target]
        _require(kit["kit_sha256"] == env["kit_sha256"] == report["kits"][edition]["archive_sha256"], target)
        current = kit["embedded_files_sha256"]
        _require(pins is None or pins == current, target)
        pins = current
    _require({REQUIREMENTS, LOCK, VENDOR + "index.js", VENDOR + "LICENSE",
              VENDOR + "package.json", PROVENANCE,
              "scripts/next_semver_rebuild.py"} <= pins.keys(), "설치 근거 누락")
    return pins


def _inputs(installation, reference, report, scope, edition):
    kit = report["kits"][edition]
    pins = _pins(reference, report, scope, edition)
    supplement = kit["supplemental_file"]
    pins.update({LAB: kit["stock_zip_sha256"], "web/package.json": PACKAGE_SHA,
                 "src/" + supplement: kit["supplemental_file_sha256"]})
    wheel = kit["wheel_file"]
    with tarfile.open(installation / f"server/{edition}.tar.gz", "r:gz") as server:
        members = {entry.name: entry for entry in server}
        _require(len(members) == len(server.getmembers()), "중복 경로")
        _require([name for name in members if name.endswith(".whl")] == [PREFIX + wheel], "서버 wheel")
        info = members.get("Autograde-Institution-Python/RELEASE.json")
        _require(info and info.isfile() and info.size <= 64 << 10, "RELEASE.json")
        release = json.loads(server.extractfile(info).read())
        _require(release.get("google_client_available", False) is (edition == "google")
                 and release["requirements_sha256"] == pins[REQUIREMENTS], edition)
        pins[wheel] = release["wheel_sha256"]
        data = {}
        for name, digest in pins.items():
            entry = members.get(PREFIX + name)
            _require(entry and entry.isfile() and entry.size <= 32 << 20, name)
            data[name] = server.extractfile(entry).read()
            _require(_sha(data[name]) == digest, name)
    with ZipFile(BytesIO(data[LAB])) as lab:
        _require(_sha(_zip_file(lab, "Autograde-Python-Lab.html")) == kit["page_sha256"], LAB)
    with ZipFile(BytesIO(data[wheel])) as archive:
        _require(_zip_file(archive, supplement) == data["src/" + supplement], supplement)
        [info] = [p for p in archive.namelist() if p.endswith(".dist-info/METADATA")]
        metadata = BytesParser().parsebytes(_zip_file(archive, info), headersonly=True)
    return dict(wheel=(wheel, metadata["Name"], metadata["Version"], pins[wheel]),
                requirements=data[REQUIREMENTS].decode().replace("\\\n", "").splitlines(),
                packages=json.loads(data[LOCK])["packages"],
                replacement=json.loads(data[PROVENANCE])["replacement"],
                vendor={name.removeprefix(VENDOR): raw for name, raw in data.items() if name.startswith(VENDOR)})


def _row(item, use, inputs, replacement):
    group, name, version, evidence = (item[k] for k in ("group", "name", "version", "evidence"))
    origin, targets = item["origin"], item["targets"]
    notices, issues = list(item["notices"]), list(item["issues"])
    declared = item["declared"]
    note = item["note"]
    selected = [inputs[edition] for edition in EDITIONS if any(t.startswith(edition + "/") for t in targets)]
    if use == "replaced":
        _require(group == "npm-nested" and name == "semver" and version == "7.3.2"
                 and origin == replacement["origin"] + "/package.json", "Next.js 교체 대상")
        vendor = selected[0]["vendor"]
        _require({p: _sha(data) for p, data in vendor.items()} == replacement["hashes"], "semver")
        manifest = json.loads(vendor["package.json"])
        version = replacement["version"]
        # The bundled package.json omits the version. Use the pinned build provenance.
        provenance = selected[0]["replacement"]
        _require(manifest["name"] == name and provenance["component"] == f"{name}@{version}"
                 and provenance["files_sha256"] == replacement["hashes"], "semver 명세")
        evidence, declared = _sha(vendor["index.js"]), manifest["license"]
        origin = VENDOR + "index.js"
        notices = ["notices/" + _sha(vendor["LICENSE"]) + ".txt"]
        note = "동봉 · 설치할 때 Next.js 내장 semver 7.3.2를 이 코드로 교체합니다. 일반 npm 패키지와 별도입니다."
        issues = ["변경한 내장 코드의 사용 조건과 고지 범위를 검토하세요."]
    elif group == "server":
        wheel, current_name, version, evidence = selected[0]["wheel"]
        _require(current_name == name and version, "서버 패키지 명세")
        origin = wheel
        notices, declared = [], ""
        note = "동봉 · 이 설치판의 자체 서버 wheel과 패키지 명세를 확인했습니다."
        issues = ["현재 서버 코드와 기관 계약 및 배포 범위를 검토하세요."]
    elif group == "browser":
        _require(f"notices/{evidence}.txt" in notices, name)
        origin = LAB
        note = "동봉 · 실습 HTML과 서버 wheel의 보충 고지를 대조했습니다. 근거 지문은 고지 원문입니다."
    elif group == "python":
        for data in selected:
            _require(any(line.split()[:1] == [f"{name}=={version}"] and
                         "--hash=sha256:" + evidence in line.split() for line in data["requirements"]), name)
        note = f"설치 시 pip · CPython 3.12의 허용 파일과 대조한 wheel · {origin}"
        origin = REQUIREMENTS
    elif group == "npm":
        for data in selected:
            pkg = data["packages"].get(origin)
            _require(pkg and pkg["version"] == version and pkg["integrity"] == item["integrity"], origin)
        note = f"설치 시 npm ci · {note} · {origin} · 잠금 파일의 무결성 값으로 대조한 배포 파일"
        origin = LOCK
    else:
        _require(group == "npm-nested", group)
        if "parent_sha256" not in item:
            _require(f"notices/{evidence}.txt" in notices, name)
            issues.append("별도 고지 파일만 확인했습니다. 내장 코드의 범위를 확인하세요.")
        note = f"설치 시 npm ci · {origin} · 상위 패키지 내부 파일의 지문입니다."
        origin = LOCK
    if declared == "BSD":
        declared = ""
        issues.append("BSD의 세부 라이선스를 원문에서 확인하세요.")
    elif declared == "Apache 2.0":
        declared = "Apache-2.0"
    return dict(group=group, name=name, version=version, origin="source/" + origin, evidence=evidence,
                note=note, declared=declared, notices=notices, issues=issues, targets=list(targets))


def collect(installation: Path, reference: Path, files: dict[str, bytes]) -> list[dict]:
    raw = (reference / "report.json").read_bytes()
    report, scope = json.loads(raw), json.loads((reference / "scope.json").read_bytes())
    _require(report["release"] == scope["release"] == "R10.49.32" and _sha(raw) == scope["report_sha256"]
             and scope["environments"].keys() == TARGETS, "검토 기준")
    inputs = {e: _inputs(installation, reference, report, scope, e) for e in EDITIONS}
    for name in ("wheel", "vendor", "replacement", "packages"):
        _require(inputs["standard"][name] == inputs["google"][name], name)
    # Only entries actually selected by the four reference installations.
    # Include the current replacement once, not the superseded upstream copy.
    components = {f"component-{i:04d}": item for i, item in enumerate(report["components"], 1)}
    usage = scope["usage"]
    _require(usage.keys() == components.keys() and set(usage.values()) <= {"reference", "replaced", "test", "optional"},
             "설치 범위")
    chosen = {key: row for key, row in components.items() if usage[key] in ("reference", "replaced")}
    for target, env in scope["environments"].items():
        keys = [key for key, item in chosen.items() if target in item["targets"]]
        _require(keys == env["reference_components"] and len(keys) == env["reference_count"], target)
    parents = {row["origin"]: row for row in chosen.values() if row["group"] == "npm"}
    rows, texts = [], {}
    for key, item in chosen.items():
        _require(item["targets"] and set(item["targets"]) <= TARGETS
                 and re.fullmatch(r"[0-9a-f]{64}", item["evidence"]), key)
        if item["group"] == "npm-nested":
            parent = parents.get("node_modules/" + item["origin"].split("/")[0])
            _require(parent and item.get("parent_sha256", parent["evidence"]) == parent["evidence"]
                     and set(item["targets"]) <= set(parent["targets"]), item["name"])
        row = _row(item, usage[key], inputs, scope["replacement"])
        for name in row["notices"]:
            if name in texts:
                continue
            _require(re.fullmatch(r"notices/[0-9a-f]{64}\.txt", name), "고지 경로")
            data = (reference / name).read_bytes()
            _require(name == f"notices/{_sha(data)}.txt" and files.get(name, data) == data, name)
            texts[name] = data
        rows.append(row)
    files.update(texts)
    return rows
