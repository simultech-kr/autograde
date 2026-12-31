"""Rebuild an offline technical review from the six delivered classroom files."""
from io import BytesIO
import json
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

from scripts import build_classroom55 as kits, check_classroom55_components as check
from scripts.classroom55 import debian_evidence, helper_evidence, review_media, vendor_evidence
from scripts.delivery_signature.verify import _require
from scripts.grading import build_python_runtime as runtime
from scripts.qa_files import _read

VERSION = "R10.49.59"
DIRECTORY = "Autograde-Classroom-" + VERSION
LISTING = "d606d92b3feef15b7210e59f687551b4f3d34b8f2046136809531b66c52195e8"
CATALOG = "9c126e5b0868ab96e2d375ffed7b8e71e2676fefac9f5aa822bad98b857f7b92"
CATALOGS = {59: CATALOG, 60: "9335089ebe1bb77ab7173d80c54b58cdd3ceb4388adf0f116277ccb4ccdaf31d"}
APPROVALS = dict(production_approved=False, license_review_complete=False, signed=False,
                 full_sbom=False, redistribution_approved=False)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def _carriers(folder, components, rebuilt=None):
    """Read each independently checked ZIP. Bind the 43 server IDs to specific profiles."""
    archives, servers, packages = {}, {}, {}
    for name, item in sorted(components["packages"].items()):
        cpu = item["grader_cpu"]
        grader = components["graders"][cpu]
        if rebuilt is None:
            with ZipFile(BytesIO(kits.checked(folder / name, item["zip_sha256"], 180 << 20))) as z:
                review = json.loads(z.read("server/review.json"))
                data = z.read(grader["path"])
        else:
            review, data = rebuilt[name]
        _require(kits.digest(data) == grader["sha256"] == kits.GRADERS[cpu]
                 and archives.setdefault(cpu, data) == data, "설치판의 실제 채점기와 기준본이 다릅니다.")
        profile = review["profile"]
        _require(name == folder.name + "-" + profile.replace("/", "-") + ".zip"
                 and profile not in packages and profile.endswith("-" + cpu)
                 and review["release"] == components["release"] and all(review[k] is False for k in APPROVALS)
                 and sorted(r["id"] for r in review["rows"]) == item["review_ids"],
                 "서버 검토 목록과 설치 대상이 다릅니다.")
        packages[profile] = dict(name=name, **item)
        for row in review["rows"]:
            summary = {k: row[k] for k in ("title", "group", "version", "topic", "remaining", "sha256")}
            _require(servers.setdefault(row["id"], summary) == summary, "서버의 공통 검토 항목이 다릅니다.")
    _require(len(servers) == 43 and len(packages) == 6, "통합 설치본의 검토 항목이 빠졌습니다.")
    return archives, servers, packages


def _entrypoint(package, cpu, grader):
    """Reconstruct the exact bootstrap from the local template without executing it."""
    names = set(grader["notices"]) | {"inventory.json", "python.tar", "README.md"}
    _require(sorted(package.namelist()) == sorted(names | {"__main__.py"})
             and package.read("README.md") == _read(runtime.HERE / "RUNTIME.md", 128 << 10),
             "채점기 안내문 또는 구성 파일을 확인하세요.")
    hashes = {n: [package.getinfo(n).file_size, kits.digest(package.read(n))] for n in sorted(names)}
    code = _read(runtime.HERE / "prepare_runtime.py", 128 << 10).decode()
    for name, value in (("EXPECTED", hashes), ("ARCH", cpu), ("MANIFEST", grader["manifest_sha256"])):
        marker = f"\n{name} = None\n"
        _require(code.count(marker) == 1, "채점기 시작 파일의 형식을 확인하세요.")
        code = code.replace(marker, f"\n{name} = {value!r}\n")
    _require(package.read("__main__.py") == code.encode(), "채점기 시작 파일과 원본 코드가 다릅니다.")
    return dict(bootstrap_sha256=kits.digest(code.encode()), readme_sha256=hashes["README.md"][1])


def collect(media: Path, supplement: Path, number=59, *, status_by_cpu=None):
    _require(type(number) is int and number in CATALOGS, "지원하지 않는 통합 검토판입니다.")
    version = kits.selected(number).release.VERSION
    folder = media / ("Autograde-Classroom-" + version)
    if number == 59:
        components, rebuilt = check.examine(media, folder, LISTING, number), None
    else:
        components, rebuilt = review_media.reconstruct(media, number)
    _require(kits.digest((json.dumps(components, indent=2, sort_keys=True) + "\n").encode()) == CATALOGS[number],
             "통합판 검사 결과와 발행 시점의 구성 목록이 다릅니다.")
    helpers = helper_evidence.collect(media, components, number)
    archives, servers, packages = _carriers(folder, components, rebuilt)
    vendor, texts = vendor_evidence.collect(archives, supplement)
    _require(vendor["shipped_in_grader"] is False and vendor["vendor_count"] == 18
             and vendor["notice_count"] == len(texts) == 21 and vendor["matched_per_image"] == 280
             and all(vendor[k] is False and helpers[k] is False
                     for k in ("production_approved", "license_review_complete", "redistribution_approved")),
             "추가 도구와 별도 고지의 검토 범위를 확인하세요.")
    # Index by content without collapsing the original names or CPU associations.
    notices, images = {}, {}
    for item in vendor["vendors"]:
        for n in item["notices"]:
            text = texts.pop(n.pop("path"))
            _require(kits.digest(text) == n["sha256"], "pip 고지문과 보충 기록이 다릅니다.")
            n["review_path"] = "notices/" + n["sha256"] + ".txt"
            notices[n["sha256"]] = text
    _require(not texts, "출처를 지정하지 않은 보충 파일이 있습니다.")
    for cpu, data in sorted(archives.items()):
        info = components["graders"][cpu]
        rows = debian_evidence.collect(data, cpu, info, status_by_cpu=status_by_cpu)
        with ZipFile(BytesIO(data)) as z:
            entry = _entrypoint(z, cpu, info)
            for name, pin in info["notices"].items():
                text = z.read(name)
                _require(kits.digest(text) == pin, "채점기 고지 원문이 일치하지 않습니다.")
                notices[pin] = text
        images[cpu] = {**info, **entry, "debian_packages": rows,
                       "source_count": len({(r["source"], r["source_version"]) for r in rows})}
    report = dict(schema="autograde.classroom-review.v1", release=version, components_sha256=CATALOGS[number],
                  sums_sha256=components["sums_sha256"], profiles=packages, server_review=servers,
                  graders=images, supplement=vendor, helpers=helpers, unique_texts=len(notices),
                  notice_paths={pin: "notices/" + pin + ".txt" for pin in notices},
                  internal_only=True, **APPROVALS)
    if rebuilt is not None:
        report["server_evidence"] = review_media.server_evidence(media, number, packages, servers)
    return report, notices


def grader_bom(report, cpu):
    """A partial CycloneDX document for a single CPU. No inferred licence claims."""
    image = report["graders"][cpu]
    rows = []

    def component(role, name, version, kind="library", **properties):
        element = {"bom-ref": f"{cpu}:{role}:{name}", "name": name, "version": version,
                   "type": kind, "properties": [{"name": "autograde:" + key, "value": val}
                                                for key, val in dict(role=role, **properties).items()]}
        rows.append(element)
        return element

    for r in image["debian_packages"]:
        element = component("debian", r["name"], r["version"], architecture=r["arch"],
                            source=r["source"], source_version=r["source_version"],
                            notice_sha256=r["notice_sha256"])
        element["purl"] = (f"pkg:deb/debian/{quote(r['name'], safe='')}@{quote(r['version'], safe='')}"
                           f"?arch={r['arch']}")
    for label, version in (("CPython", image["python_version"]), ("pip", image["pip_version"])):
        component("runtime", label, version, "application", notice_sha256=image["notices"][f"notices/{label}.txt"])
    for item in report["supplement"]["vendors"]:
        component("pip-vendored", item["name"], item["version"], evidence="pip-source-supplement",
                  source_notice_sha256=",".join(n["sha256"] for n in item["notices"]))
    _require(len({r["bom-ref"] for r in rows}) == len(rows) == 125, "채점기 검토 목록을 확인하세요.")
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
            "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": {
                "type": "container", "name": "Autograde Python grader linux-" + cpu,
                "version": image["python_version"], "bom-ref": "grader:" + cpu,
                "description": "Partial inventory of the Python grading image. No redistribution approval.",
                "properties": [{"name": "autograde:" + k, "value": v} for k, v in (
                    ("classroom", report["release"]), ("architecture", cpu),
                    ("oci-manifest-sha256", image["manifest_sha256"]), ("archive-sha256", image["archive_sha256"]),
                    ("grader-pyz-sha256", image["sha256"]), ("full-sbom", "false"))]}},
            "components": rows, "compositions": [{"aggregate": "incomplete", "assemblies": ["grader:" + cpu]}]}
