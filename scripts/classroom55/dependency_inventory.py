"""Offline evidence for the shipped classroom inputs, independent of the machine running this check."""
from copy import deepcopy
from io import BytesIO
import json
import re
from zipfile import ZipFile

from scripts import build_classroom55 as kits
from scripts.classroom55 import debian_graph, distribution_review as review, npm_graph, wheel_graph
from scripts.delivery_signature.verify import _require as require
from scripts.portal_components import cyclonedx as cdx, evidence
from scripts.portal_update import field_release as release


NUMBER = 60
WEB = "web/package.json"
LOCK = "web/package-lock.json"
REQUIREMENTS = "release/server-requirements.txt"
SERVER = "release/" + wheel_graph.SERVER_WHEEL
FILES = (WEB, LOCK, REQUIREMENTS, SERVER)


def verified_inputs(media, key, profile, inventory):
    """Only the independently pinned ZIP may supply tar members and package metadata."""
    edition, target = key.split("/")
    filename = kits.catalog.install(edition, target, NUMBER)
    pin = release.DELIVERIES[filename]
    require(profile["source_server_sha256"] == pin, "서버 지문과 통합 설치판이 다릅니다.")
    name = f"Autograde-Compact-{edition}-{target}.zip"
    data = kits.checked(kits.catalog.source(media, filename, NUMBER), pin, 150 << 20)
    with ZipFile(BytesIO(data)) as z:
        compact = z.read(name)
    require(kits.digest(compact) == profile["files"]["server/" + name], "통합판 내부 서버 파일이 다릅니다.")
    with ZipFile(BytesIO(compact)) as z:
        tar, cache = z.read("server.tar.gz"), z.read("packages.zip")
    require(kits.digest(tar) == release.ARCHIVES[edition], "서버 내부 소스가 다릅니다.")
    prefix = "Autograde-Institution-Python/source/"
    members = evidence.members(tar, {prefix + p for p in FILES})
    inputs = {p: members[prefix + p] for p in FILES}
    require(kits.digest(inputs[SERVER]) == release.WHEEL, "자체 서버 wheel이 다릅니다.")
    with ZipFile(BytesIO(cache)) as z:
        packages = {n: z.read(n) for n in z.namelist()}
        require(len(packages) == len(z.infolist()), "설치 캐시에 중복 파일이 있습니다.")
    bom = json.loads(kits.checked(media / inventory["path"], inventory["sha256"], 2 << 20))
    root = bom["metadata"]["component"]
    require(root["name"] == filename and root["hashes"] == [{"alg": "SHA-256", "content": pin}],
            "서버 구성 목록이 설치판과 다릅니다.")
    return bom, inputs, packages, kits.digest(cache)


def _hash(item):
    entry, = item["hashes"]
    require(entry["alg"] == "SHA-256" and re.fullmatch("[a-f0-9]{64}", entry["content"]),
            "구성 파일 지문을 확인하세요.")
    return entry["content"]


def server_graphs(key, bom, inputs, packages, cache_pin):
    """Index by complete artifact hashes. Manifests and notice hashes are not package hashes."""
    items = list(cdx.flatten(bom["components"]))
    by_ref = {c["bom-ref"]: c for c in items}
    require(len(by_ref) == len(items), "서버 구성 요소의 참조가 중복됩니다.")
    require(_hash(by_ref["cache"]) == cache_pin and
            _hash(by_ref["server.tar.gz"]) == release.ARCHIVES[key.split("/")[0]],
            "설치 캐시 또는 서버 자료와 구성 목록이 다릅니다.")
    refs = {}
    for node in by_ref.values():
        if node["type"] == "library" and "hashes" in node:
            pin = _hash(node)
            require(pin not in refs, "구성 목록의 패키지 지문이 중복됩니다.")
            refs[pin] = node["bom-ref"]
    npm = {n: raw for n, raw in packages.items() if n.startswith("npm/") and n.endswith(".tgz")}
    wheels = {n: raw for n, raw in packages.items() if n.startswith("wheels/") and n.endswith(".whl")}
    require(len(npm) + len(wheels) == len(packages) == len(refs) - 1 and
            set(refs) == {release.WHEEL, *(kits.digest(raw) for raw in packages.values())},
            "모든 배포 패키지의 지문이 구성 목록에 한 번씩 있어야 합니다.")
    groups = {
        "npm": npm_graph.resolve(key, inputs[WEB], inputs[LOCK], npm, refs),
        "python": wheel_graph.resolve(key, inputs[REQUIREMENTS], inputs[SERVER], wheels, refs),
    }
    require(groups["python"]["root"] == evidence.SERVER and
            set(groups["npm"]["edges"]) | set(groups["python"]["edges"]) ==
            {*refs.values(), groups["npm"]["root"]}, "설치할 패키지가 의존 목록에서 누락됐습니다.")
    return groups


def _notices(media, nodes, texts):
    """Retain the distinction between a prior reference, an image file and a source supplement."""
    for item in nodes:
        for prop in item.get("properties", ()):
            if prop["name"] == "autograde:notice":
                match = re.fullmatch(r"prior/notices/([a-f0-9]{64})\.txt", prop["value"])
                require(match, "서버 참고 고지문의 출처를 확인하세요.")
                pin = match[1]
                if pin not in texts:
                    texts[pin] = kits.checked(media / ("Autograde-Review-" + release.VERSION) / prop["value"],
                                              pin, 2 << 20)
                prop.update(name="autograde:prior-notice-sha256", value=pin)
            elif prop["name"] == "autograde:review:path":
                require(prop["value"] == "cases/" + item["bom-ref"] + ".json", "검토 번호를 확인하세요.")
                prop.update(name="autograde:source-review-id", value=item["bom-ref"])


def connect(groups, nodes):
    """Only set dependsOn for a component whose declared dependency list was inspected."""
    refs = {item["bom-ref"] for item in nodes}
    require(len(refs) == len(nodes) and "delivery" not in refs, "구성 요소의 참조가 중복됩니다.")
    edges = {}
    for group in groups.values():
        for ref, children in group["edges"].items():
            require(ref in refs and ref not in edges and ref not in children and
                    children == sorted(set(children)) and set(children) <= group["edges"].keys(),
                    "의존 관계가 중복되거나 대상이 빠졌습니다.")
            edges[ref] = children
        require(sum(map(len, group["edges"].values())) == group["counts"]["edges"],
                "의존 관계 수가 다릅니다.")
    return [{"ref": ref, "dependsOn": children} for ref, children in sorted(edges.items())]


def assemble(key, profile, server, inputs, grader, groups):
    """The carrier contains the server files, not the source server ZIP as another file."""
    web = json.loads(inputs[WEB])
    app = cdx.component("application", web["name"], groups["npm"]["root"], version=web["version"],
                        attrs=cdx.properties(scope="declared production and development dependencies"))
    by_ref = {item["bom-ref"]: item for item in cdx.flatten(server["components"])}
    for ref in groups["npm"]["edges"]:
        if ref != groups["npm"]["root"]:
            scope = "dev-only" if ref in groups["npm"]["dev_only"] else "runtime-declared"
            by_ref[ref]["properties"].extend(cdx.properties(npm_scope=scope))
    by_ref["server.tar.gz"]["components"].extend([app] + [
        cdx.component("file", "source/" + path, "input:" + path, pin=kits.digest(inputs[path]))
        for path in (WEB, LOCK, REQUIREMENTS)])
    lookup = {"server/" + item["name"]: item for item in server["components"]}
    cpu = profile["grader_cpu"]
    image = deepcopy(grader["metadata"]["component"])
    image["components"] = grader["components"]
    attributes = {prop["name"]: prop["value"] for prop in image["properties"]}
    require(image["bom-ref"] == "grader:" + cpu and key.endswith("-" + cpu)
            and attributes["autograde:grader-pyz-sha256"] == kits.GRADERS[cpu]
            and attributes["autograde:oci-manifest-sha256"] == kits.IMAGES[cpu], "채점기 CPU와 지문을 확인하세요.")
    grader_path = f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"
    require(profile["files"].get(grader_path) == kits.GRADERS[cpu] and lookup.keys() <= profile["files"].keys(),
            "설치판의 서버 또는 채점기 구성이 다릅니다.")
    parts = []
    for path, pin in sorted(profile["files"].items()):
        if path in lookup:
            item = lookup[path]
            require(_hash(item) == pin, "통합판 서버 내부 파일의 지문이 다릅니다.")
            item["name"] = path
        else:
            item = cdx.component("file", path, "entry:" + path, pin=pin,
                                 children=[image] if path == grader_path else [])
        parts.append(item)
    nodes = list(cdx.flatten(parts))
    dependencies = connect(groups, nodes)
    root = cdx.component("application", profile["name"], "delivery", pin=profile["zip_sha256"],
                         version=release.VERSION, attrs=cdx.properties(
                             profile=key, source_server_sha256=profile["source_server_sha256"],
                             redistribution="not-approved", release_status="trial", full_sbom="false",
                             scope="Shipped classroom files and declared npm, wheel and Debian dependencies only"))
    return {"$schema": grader["$schema"], "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": root}, "components": parts, "dependencies": dependencies,
            "compositions": [{"aggregate": "incomplete", "assemblies": ["delivery"],
                              "dependencies": [edge["ref"] for edge in dependencies]}]}


def collect(media):
    supplement = media / "Autograde-Python-R10.49.17-components/sources/Autograde-Pip-Vendor-Review.zip"
    status = {}
    report, texts = review.collect(media, supplement, NUMBER, status_by_cpu=status)
    require(set(status) == {"amd64", "arm64"} and report["release"] == release.VERSION,
            "검증한 두 아키텍처의 채점기 기록을 확인하세요.")
    debian = {cpu: debian_graph.resolve(cpu, data, report["graders"][cpu]["debian_packages"])
              for cpu, data in status.items()}
    outputs = {}
    for key, profile in sorted(report["profiles"].items()):
        inventory = report["server_evidence"]["inventories"][key]
        server, inputs, packages, cache_pin = verified_inputs(media, key, profile, inventory)
        groups = server_graphs(key, server, inputs, packages, cache_pin)
        del packages
        cpu = profile["grader_cpu"]
        groups["debian"] = debian[cpu]
        _notices(media, cdx.flatten(server["components"]), texts)
        combined = assemble(key, profile, server, inputs, review.grader_bom(report, cpu), groups)
        outputs[key] = combined, groups
    return report, texts, outputs
