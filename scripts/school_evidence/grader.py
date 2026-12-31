"""Read the school graders as data and export a per-CPU inventory, without Docker.

The signed school shipment is unchanged. Its grader and notice identities are the
boundary between the supplier material and this separate, partial CycloneDX file.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts import school_grader
from scripts.classroom55 import debian_evidence, debian_graph, distribution_review as review
from scripts.qa_files import _read, _require

RELEASE = "3d1ca87cd4ba"
SCHOOL = Path(__file__).resolve().parents[2] / "docs/testing/assets/grade212/school.json"
SCHOOL_SHA256 = "42b6182a57fd4d5eba01d316da738cb7bf19f3ab7838fd0ed8b663b7b8fb1154"
CPUS = ("amd64", "arm64")
ERROR = "학교 수령본의 채점기와 기종별 고지 원본을 확인하세요."
CAVEATS = (
    "Debian 소스 이름과 버전은 설치 기록에서 확인했습니다. 소스 파일 제공 여부는 별도 확인이 필요합니다.",
    "이미지의 pip 내장 파일 280개를 소스 기록의 지문과 다시 대조했습니다. 고지 원문은 별도 자료에서 가져왔습니다.",
    "의존 관계는 Debian의 Depends와 Pre-Depends만 포함합니다. 호스트와 Docker 엔진은 제외했습니다.",
)


def _digest(data):
    return sha256(data).hexdigest()


def _school():
    raw = _read(SCHOOL, 64 << 10)
    _require(_digest(raw) == SCHOOL_SHA256, ERROR)
    source = json.loads(raw)
    profile = source["profile"]
    _require(source["release"] == RELEASE and source["production_approved"] is False
             and source["redistribution_approved"] is False and set(profile["graders"]) == set(CPUS)
             and profile["images"] == school_grader.IMAGES, ERROR)
    return profile


def _inspect(raw, cpu):
    # The OCI reader compares this projection with the image layers, including
    # the exact catalog bytes, notice texts, and raw dpkg status for this CPU.
    with ZipFile(BytesIO(raw)) as archive:
        catalog = archive.read("inventory.json")
        inventory = json.loads(catalog)
        image = {k: inventory[k] for k in (
            "arch", "os", "archive_sha256", "manifest_sha256", "upstream", "python_version",
            "pip_version", "pip_vendored", "debian_packages", "debian_package_count", "notices", "notice_count")}
        image.update(path=f"grader/Autograde-Python-Grader-linux-{cpu}.pyz", sha256=_digest(raw),
                     size=len(raw), inventory_sha256=_digest(catalog), pip_vendored_count=len(image["pip_vendored"]))
        bootstrap = review._entrypoint(archive, cpu, image)
    status = {}
    rows = debian_evidence.collect(raw, cpu, image, status_by_cpu=status)
    graph = debian_graph.resolve(cpu, status[cpu], rows)
    image.update(bootstrap, debian_packages=rows)
    return image, graph


def _document(cpu, image, graph, supplement, notice_sha256):
    verified = dict(graders={cpu: image}, release=RELEASE, supplement=supplement)
    bom = review.grader_bom(verified, cpu)
    meta = bom["metadata"]["component"]
    # Do not imply that an unchecked component is dependency-free by emitting
    # empty lists for CPython, pip, or its vendored packages.
    nodes = {node["bom-ref"] for node in bom["components"] if node["bom-ref"].startswith(cpu + ":debian:")}
    edges = graph["edges"]
    _require(nodes == edges.keys() and len(nodes) == 105
             and sum(map(len, edges.values())) == graph["counts"]["edges"] == 249
             and all(ref not in deps and sorted(set(deps)) == deps and set(deps) <= nodes
                     for ref, deps in edges.items()), ERROR)
    bom["dependencies"] = [{"ref": ref, "dependsOn": edges[ref]} for ref in sorted(nodes)]
    meta["properties"].extend({"name": "autograde:" + k, "value": v} for k, v in (
        ("school-record-sha256", SCHOOL_SHA256), ("grader-notices-sha256", notice_sha256),
        ("pip-supplement-sha256", school_grader.review.pip.PIN),
        ("dpkg-status-sha256", image["debian_packages"][0]["status_sha256"]),
        ("dependency-scope", "Debian Depends and Pre-Depends only")))
    return review.encoded(bom)


def _target(media, cpu, expected, supplement):
    # files() also rematches the pip source evidence with the actual vendored
    # files in this exact PYZ and emits the byte-for-byte notice attachment.
    shipment = school_grader.files(media, "ubuntu-" + cpu)
    name = f"Autograde-Python-Grader-linux-{cpu}.pyz"
    _require(shipment.keys() == {name, school_grader.NOTICES}
             and expected == {k: dict(size=len(v), sha256=_digest(v)) for k, v in shipment.items()}, ERROR)
    raw, text = shipment[name], shipment[school_grader.NOTICES]
    image, graph = _inspect(raw, cpu)
    pairs = {(row["source"], row["source_version"]) for row in image["debian_packages"]}
    vendors = [dict(name=v["name"], version=v["version"]) for v in supplement["vendors"]]
    _require(len(pairs) == 73 and image["notice_count"] == 124
             and vendors == image["pip_vendored"] and len(vendors) == 18
             and supplement["notice_count"] == 21 and len(supplement["matched_sha256"]) == 280, ERROR)
    document = _document(cpu, image, graph, supplement, _digest(text))
    base = "grader-linux-" + cpu
    runtime = {k: image[k] for k in ("python_version", "pip_version", "manifest_sha256", "archive_sha256",
                                     "upstream", "inventory_sha256", "bootstrap_sha256")}
    runtime["runner_image"] = school_grader.IMAGES[cpu]
    totals = dict(debian_packages=len(graph["edges"]), source_pairs=len(pairs), dependency_edges=graph["counts"]["edges"],
                  components=len(graph["edges"]) + 2 + len(vendors), pip_vendored=len(vendors),
                  pip_matched_files=len(supplement["matched_sha256"]), bundled_notices=image["notice_count"],
                  supplemental_notices=supplement["notice_count"], notices=image["notice_count"] + supplement["notice_count"])
    entry = dict(name=name, sha256=image["sha256"], size=len(raw), notice=base + ".txt", notice_sha256=_digest(text),
                 bom=base + ".cdx.json", bom_sha256=_digest(document), runtime=runtime,
                 totals=totals, caveats=list(CAVEATS))
    return entry, {entry["notice"]: text, entry["bom"]: document}


def collect(media: Path) -> tuple[dict, dict[str, bytes]]:
    """Produce both partial inventories and original texts without copying PYZs into the output."""
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), ERROR)
    school = _school()
    pip = school_grader.review.pip
    source = media / school_grader.SUPPLEMENT
    _require(_digest(_read(source, 1 << 20)) == pip.PIN, ERROR)
    supplement = json.loads(pip._contents(source)["review.json"])
    targets, files = {}, {}
    for cpu in CPUS:
        targets[cpu], items = _target(media, cpu, school["graders"][cpu], supplement)
        files.update(items)
    records = dict(schema="autograde.school-grader-evidence.v1", release=RELEASE, targets=targets,
                   school_sha256=SCHOOL_SHA256, supplement_sha256=pip.PIN, full_sbom=False,
                   license_review_complete=False, redistribution_approved=False, production_approved=False)
    return records, files
