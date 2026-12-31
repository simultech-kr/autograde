"""CycloneDX 1.6 inventory of delivery inputs, not the installed host or a runtime dependency graph."""
from io import BytesIO
import json
from urllib.parse import quote
from zipfile import ZipFile

from scripts.institution_packages import digest, require
from scripts.portal_intake import intake
from .evidence import LAB, LAB_PIN, SERVER, VENDOR


def properties(**values):
    return [{"name": "autograde:" + k.replace("_", ":"), "value": v}
            for k, v in sorted(values.items()) if v]


def declared(value):
    if " OR " in value or " AND " in value:
        return {"expression": value, "acknowledgement": "declared"}
    return {"license": {("name" if value == "PSFL" else "id"): value, "acknowledgement": "declared"}}


def component(kind, name, ref, *, pin=None, version=None, children=(), attrs=()):
    item = {"type": kind, "name": name, "bom-ref": ref}
    if pin:
        item["hashes"] = [{"alg": "SHA-256", "content": pin}]
    if version:
        item["version"] = version
    if children:
        item["components"] = list(children)
    if attrs:
        item["properties"] = list(attrs)
    return item


def binary(name, raw):
    return component("file", name, name, pin=digest(raw))


def flatten(items):
    for item in items:
        yield item
        yield from flatten(item.get("components", ()))


def document(name, pin, key, components, *, version=intake.RELEASE):
    top = component("application", name, "delivery", pin=pin, version=version, attrs=properties(
        profile=key, release_status="trial", redistribution="not-approved",
        scope="archive inputs only; excludes installed host, runtime and container layers"))
    identifiers = [top["bom-ref"], *(c["bom-ref"] for c in flatten(components))]
    require(len(set(identifiers)) == len(identifiers), "구성 요소 참조가 중복됩니다.")
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": top}, "components": components,
            "compositions": [{"aggregate": "incomplete", "assemblies": identifiers}]}


class Assembly:
    def __init__(self, source, key, cases):
        self.source, self.key, self.cases = source, key, cases
        self.notices = set()
        self.evidence = {}
        self.entries = {}

    def library(self, row, path, basis, version_from, *, pin=None, children=(), prefix="", role=""):
        # Partial evidence (such as a LICENSE or package.json) must never become a binary hash.
        ident = row["reference_id"]
        sha = pin or row["evidence"]
        case = self.cases.get(ident)
        if case:
            require((row["name"], row["version"], sha) == (case["title"], case["version"], case["sha256"]),
                    "검토 대상의 버전이나 지문이 다릅니다.")
        origin = version_from if row["version"] else "unknown"
        attrs = properties(evidence_kind=basis, evidence_path=path, evidence_sha256=sha, version_source=origin,
                           role=role, reference=ident, review_topic=case["topic"] if case else None,
                           review_path=f"cases/{ident}.json" if case else None)
        for notice in sorted(set(row["notices"])):
            attrs.extend(properties(notice="prior/" + notice))
            self.notices.add(notice)
        self.evidence[prefix + ident] = {"kind": basis, "path": path, "sha256": sha, "version_source": origin}
        self.entries[ident] = row
        lib = component("library", row["name"], prefix + ident, pin=pin, version=row["version"],
                        children=children, attrs=attrs)
        if row["declared"]:
            lib["licenses"] = [declared(row["declared"])]
        return lib

    def package(self, row, raw, lock):
        children = []
        for path, (info, value) in self.source.inspect_package(row, raw, self.key, lock).items():
            if info is None:
                # The actual installer ships this file even though setup later replaces it.
                children.append(component("file", path, "next-original-semver", pin=value,
                                          attrs=properties(replaced_by=VENDOR, role="input-only")))
            else:
                children.append(self.library(info, path, "package.json" if path.endswith(".json") else "license-file",
                                             "package.json" if value else "prior-reference"))
        sha = row["sha256"]
        record = self.source.packages[sha]
        entry = self.source.known.get(sha, {})
        info = dict(reference_id=entry.get("reference_id", "file-" + sha), name=row["name"], version=row["version"],
                    declared=entry.get("declared") or record["declared"],
                    notices=sorted(set(entry.get("notices", ())) | set(record["included_notices"].values())))
        npm = row["kind"] == "npm"
        obj = self.library(info, row["member"], "package-archive", "package.json" if npm else "METADATA",
                           pin=sha, children=children, role=row["role"])
        name = quote(row["name"], safe="/")
        obj["purl"] = f"pkg:{'npm' if npm else 'pypi'}/{name}@{quote(row['version'], safe='')}"
        return obj

    def server(self, path, raw, ed, *, update=False):
        meta = self.source.inspect_server(raw, ed)
        prefix = ed + "/" if update else ""
        vendor, own = (self.source.inventory[k] for k in (VENDOR, SERVER))
        lab = component("file", LAB, prefix + "python-lab", pin=LAB_PIN, children=[
            self.library(row, row["notices"][0], "notice-text", "prior-reference", prefix=prefix)
            for row in self.source.browser])
        contents = [lab, self.library(vendor, vendor["origin"], "source-file", "prior-reference",
                                      prefix=prefix, role="install-replacement"),
                    self.library(own, own["origin"], "server-wheel", "METADATA", pin=self.source.release.WHEEL, prefix=prefix)]
        return component("file", path, path, pin=self.source.release.ARCHIVES[ed], children=contents), meta["lock"]

    def compact(self, name, raw, ed):
        with ZipFile(BytesIO(raw)) as z:
            manifest = json.loads(z.read("manifest.json"))
            require((manifest["release"], manifest["edition"] + "/" + manifest["target"],
                     manifest["wheel_sha256"]) == (self.source.release.VERSION, self.key, self.source.release.WHEEL),
                    "설치본의 버전·기종·서버 정보를 확인하세요.")
            server, lock = self.server("server.tar.gz", z.read("server.tar.gz"), ed)
            cache = z.read("packages.zip")
            rows = manifest["packages"]
            with ZipFile(BytesIO(cache)) as packages:
                require(len(set(packages.namelist())) == len(rows) == (78 if ed == "standard" else 86)
                        and set(packages.namelist()) == {x["member"] for x in rows},
                        "패키지 목록과 배포 ZIP이 다릅니다.")
                deps = [self.package(row, packages.read(row["member"]), lock) for row in rows]
            parts = [binary(k, z.read(k)) for k in ("tool.pyz", "prepare.py")]
            parts.extend([server, component("file", "packages.zip", "cache", pin=digest(cache), children=deps)])
        require(self.cases.keys() <= self.entries.keys() and len(self.entries) == len(rows) + 163,
                "실제 구성 요소와 검토 항목이 다릅니다.")
        return component("file", name, "compact", pin=digest(raw), children=parts)
