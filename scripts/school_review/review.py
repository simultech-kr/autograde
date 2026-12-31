"""Link scoped notice evidence to six school kits, without changing the signed material."""
from collections import deque
from io import BytesIO
import json
import tarfile

from scripts import deadlines_match
from scripts.portal_components import supplemental_sources
from scripts.school_evidence import env, vips
from scripts.qa_files import _require
from . import continuity, markers, swc

school = continuity.prior
digest = continuity.digest
ERROR = "설치판의 고지 원문, 기종별 패키지와 잠금 목록을 확인하세요."
FLAGS = dict(production_approved=False, license_review_complete=False, redistribution_approved=False,
             document_signed=False, full_sbom=False, approvals_transferred=False)
KINDS = ("markers", "swc", "images", "env", "saxes")
TITLES = dict(markers="클라이언트·서버 경계", swc="웹 컴파일러", images="이미지 처리", env="환경 설정", saxes="개발용 XML 처리")


def _paths(locked):
    """Shortest declared paths. Resolve a nested package before its hoisted copy."""
    paths, todo = {"": []}, deque([""])
    while todo:
        parent = todo.popleft()
        for group in ("dependencies", "optionalDependencies", "devDependencies"):
            if parent and group == "devDependencies":
                continue
            for name in sorted(locked[parent].get(group, {})):
                base = parent
                suffix = "node_modules/" + name
                while base and base + "/" + suffix not in locked:
                    base = base.rpartition("node_modules/")[0].rstrip("/")
                key = base + "/" + suffix if base else suffix
                if key not in locked or key in paths:
                    continue
                paths[key] = [*paths[parent], name]
                todo.append(key)
    return paths


def _saxes(media, inv, row):
    """Validate the five files in the developer dependency and the exact npm provenance."""
    expected = {"package/" + f for f in ("saxes.js", "saxes.js.map", "saxes.d.ts", "README.md", "package.json")}
    archives = set()
    for profile in inv["profiles"].values():
        _require(row["sha256"] in profile["missing_direct_notice"], ERROR)
        archives.add(deadlines_match.vips_inventory._tarball(media, profile, row))
    _require(len(archives) == 1 and row["dev"] is True, ERROR)
    raw = archives.pop()
    files = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as archive:
        for member in archive:
            _require(member.name in expected and member.isfile() and not member.issparse()
                     and 0 < member.size < 512 << 10, ERROR)
            expected.remove(member.name)
            data = archive.extractfile(member).read()
            files[member.name] = digest(data)
            if member.name == "package/package.json":
                manifest = json.loads(data)
    _require(not expected and digest(raw) == row["sha256"] and manifest["name"] == "saxes"
             and manifest["version"] == row["version"] == "6.0.0" and manifest["license"] == "ISC"
             and manifest["repository"] == "https://github.com/lddubeau/saxes.git", ERROR)
    return dict(members=files, archive_sha256=row["sha256"], developer_dependency=True)


def gaps(media, inventory):
    old = media / school.source.intake.PORTAL
    meta = school._pinned(old / "release.json", school.METADATA)
    sources, originals = supplemental_sources.collect(media, inventory)
    profiles, packages = {}, {}
    for key, row in inventory["profiles"].items():
        current = {}
        edition = row["edition"]
        files = continuity.read_edition(old, meta, edition)
        locked = json.loads(files[continuity.LOCK])["packages"]
        paths = _paths(locked)
        for pin in row["missing_direct_notice"]:
            data = inventory["packages"][pin]
            name, path = data["name"], data["path"]
            kind = ("swc" if name.startswith("@next/swc-") else "images" if name.startswith("@img/sharp-libvips-")
                    else {"client-only":"markers", "@next/env":"env", "saxes":"saxes"}[name])
            _require(locked[path]["integrity"] == data["integrity"] and locked[path]["version"] == data["version"]
                     and kind not in current and pin in row["dependencies"] and paths[path][-1] == name, ERROR)
            item = dict(name=name, version=data["version"], declared=data["declared"], dev=data["dev"],
                        path=paths[path], member=data["member"], url=locked[path]["resolved"],
                        sha256=pin, family=kind, direct_notice_found=False, references=sources[pin]["sources"])
            _require(packages.setdefault(pin, item) == item, ERROR)
            current[kind] = pin
        _require(set(current) == set(KINDS) and len(current) == len(row["missing_direct_notice"]), ERROR)
        profiles[key] = dict(gaps=current, **{k: row[k] for k in (
            "edition", "target", "bundle_sha256", "installer_sha256", "bom_sha256", "python", "npm")})
    _require(set(packages) == sources.keys(), ERROR)
    return profiles, packages, originals


def _references(report):
    for row in report["packages"].values():
        for source in row["references"]:
            yield source["sha256"]
    for group in (report["env"], report["vips"]):
        for entry in group["libraries"]:
            for source in entry["sources"]:
                for text in source["notices"]:
                    yield text["sha256"]
    for entry in [report["swc"]["git"], *report["swc"]["crates"].values()]:
        yield from entry["notices"].values()


def validate(report, texts):
    """Require the right physical evidence for every CPU and edition, even when a title repeats."""
    targets = {"macos-arm64", "ubuntu-amd64", "ubuntu-arm64"}
    editions = {"google", "standard"}
    ids = {f"{ed}-{target}" for ed in editions for target in targets}
    markers, compiler = report["markers"], report["swc"]
    archives = report["packages"]
    _require(report["schema"] == "autograde.supplier-evidence.v1"
             and report["inventory_sha256"] == school.INVENTORY
             and report["profiles"].keys() == ids == set(markers["profiles"])
             and len(archives) == 9 and len(markers["copies"]) == 3
             and len({row["scope_sha256"] for row in markers["copies"]}) == 3
             and all(row["release_notice_confirmed"] is False for row in markers["copies"])
             and all(report[k] is False for k in FLAGS)
             and report["candidate"]["production_approved"] is False
             and report["candidate"]["school_delivery_verified"] is False
             and report["candidate"]["offline_inputs_unchanged"] is True
             and report["candidate"]["editions"].keys() == editions, ERROR)
    for group in (compiler, report["images"], report["vips"], markers, report["env"]):
        _require(group["release"] == report["release"] == school.VERSION
                 and all(group[k] is False for k in ("production_approved","license_review_complete",
                                                     "redistribution_approved")), ERROR)
    for group in (compiler, report["images"], report["vips"]):
        _require(group["targets"].keys() == targets, ERROR)
    for key, profile in report["profiles"].items():
        target = profile["target"]
        sw = compiler["targets"][target]
        native = report["images"]["targets"][target]
        source = report["vips"]["targets"][target]
        links = profile["gaps"]
        _require(key == profile["edition"] + "-" + target and links.keys() == set(KINDS)
                 and all(archives[pin]["family"] == k and pin == archives[pin]["sha256"]
                         and archives[pin]["direct_notice_found"] is False for k, pin in links.items())
                 and set(sw["editions"]) == editions and links["swc"] == sw["archive_sha256"]
                 and sw["name"] == archives[links["swc"]]["name"]
                 and links["images"] == source["sha256"] == native["sha256"]
                 and native["package"] == source["package"] == archives[links["images"]]["name"]
                 and source["native_sha256"] == native["native_sha256"]
                 and links["env"] == report["env"]["sha256"] and report["env"]["exact_rebuild"] is True
                 and links["markers"] == markers["copies"][0]["package_sha256"]
                 and links["saxes"] == report["saxes"]["archive_sha256"]
                 and len(native["components"]) == 29
                 and {r["name"] for r in native["components"]} == {r["name"] for r in report["vips"]["libraries"]}
                 and set(sw["git_files"]) == set(compiler["git"]["files"]), ERROR)
    _require({pin for row in report["profiles"].values() for pin in row["gaps"].values()} == archives.keys()
             and {k for t in compiler["targets"].values() for k in t["ids"]} == compiler["crates"].keys()
             and set(_references(report)) == texts.keys()
             and all(digest(data) == pin and data.decode("utf-8").strip() for pin, data in texts.items()), ERROR)


def collect(media, folder, pin):
    from . import images

    inventory = school.inventory(media)
    check = continuity.collect(media, inventory, folder, pin)
    profiles, packages, originals = gaps(media, inventory)
    sax, = [item for item in inventory["packages"].values() if item["name"] == "saxes"]
    compiler, crate_texts = swc.collect(media, inventory)
    tooling, config_texts = env.collect(media, inventory)
    image_sources, image_texts = vips.collect(media, inventory)
    for batch in (crate_texts, config_texts, image_texts):
        for key, body in batch.items():
            _require(originals.setdefault(key, body) == body, ERROR)
    report = dict(schema="autograde.supplier-evidence.v1", release=school.VERSION,
                  inventory_sha256=school.INVENTORY, candidate=check, profiles=profiles, packages=packages,
                  markers=markers.collect(media, inventory), saxes=_saxes(media, inventory, sax),
                  swc=compiler, images=images.collect(media, inventory), env=tooling, vips=image_sources, **FLAGS)
    validate(report, originals)
    return report, originals
