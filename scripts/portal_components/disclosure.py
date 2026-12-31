"""Build a profile-specific CycloneDX and preserve notice provenance for an offline review."""
from hashlib import sha256
from io import BytesIO
import json
from urllib.parse import quote
from zipfile import ZipFile

from scripts import delivery_wheels, maintenance_notices, ubuntu_room
from scripts.portal_components import cyclonedx as cdx, dependency_sources, readiness_inventory as ref
from scripts.qa_files import _require

TARGETS = {"ubuntu-amd64": "Ubuntu 24.04 · AMD64", "ubuntu-arm64": "Ubuntu 24.04 · ARM64",
           "macos-arm64": "macOS · Apple Silicon"}
ERROR = "구성 자료의 판과 원문 지문을 확인하세요."


def digest(raw):
    return sha256(raw).hexdigest()


def embedded(files, inv, texts):
    """Keep a notice's digest distinct from that of its parent binary."""
    with ZipFile(BytesIO(files[ref.LAB])) as archive:
        html = archive.read(ref.PAGE)
    _require(digest(html) == inv["lab"]["page_sha256"], ERROR)
    tail = html.rpartition(b',"notices":')[2].partition(b"</script>")[0]
    browser = json.loads(b'{"notices":' + tail)["notices"]
    extra = json.loads(files["source/src/" + ref.SUPPLEMENT])
    records = []
    for item in inv["lab"]["notices"]:
        entries = browser if item["source"].endswith("#data") else extra
        notice = entries[item["index"]]
        body = notice["text"].encode()
        pin = digest(body)
        _require(item["title"] == notice["title"] and item["text_sha256"] == pin, ERROR)
        texts[pin] = body
        records.append(dict(item))
    _require(len(records) == len(browser) + len(extra), ERROR)
    vendor = inv["vendor"]
    pin = digest(files[vendor["notice_path"]])
    _require(pin == vendor["files_sha256"]["LICENSE"], ERROR)
    texts[pin] = files[vendor["notice_path"]]
    return records


def _lib(row):
    name, version, ecosystem = row["name"], row["version"], row["ecosystem"]
    key = "dependency:" + row["sha256"]
    item = cdx.component("library", name, key, pin=row["sha256"], version=version,
                         attrs=cdx.properties(source=row["path"], archive=row["member"],
                                              dev=str(row.get("dev", False)).lower(),
                                              optional=str(row.get("optional", False)).lower(),
                                              direct_notice=str(has_direct(row)).lower()))
    item["purl"] = f"pkg:{ecosystem}/{quote(name, safe='/')}@{quote(version, safe='')}"
    # Preserve the package's own assertion. Do not infer an SPDX identifier
    # from a notice or parent package.
    if row["declared"]:
        item["licenses"] = [{"license": {"name": row["declared"], "acknowledgement": "declared"}}]
    if row["notices"]:
        item["components"] = [cdx.component("file", n["path"], f"{key}:{i}", pin=n["sha256"],
                                             attrs=cdx.properties(notice=n["kind"]))
                              for i, n in enumerate(row["notices"])]
    return item


def has_direct(row):
    return any(n["kind"] == "direct" for n in row["notices"])


def profile(inv, target, dependencies, bundle_pin, notices):
    edition = inv["edition"]
    key = edition + "-" + target
    py = [r for r in dependencies if r["ecosystem"] == "pypi"]
    npm = [r for r in dependencies if r["ecosystem"] == "npm"]
    _require(target in TARGETS and edition in ("google", "standard"), ERROR)
    expected_pin = (maintenance_notices.PACKS["R10.49.18-" + edition + "/" + target] if target == "macos-arm64"
                    else ubuntu_room.BUNDLES[target.removeprefix("ubuntu-")][edition])
    expected_py = {(delivery_wheels._canonical(r["name"]), r["version"])
                   for r in inv["python"]["requirements"] if r["applicable"]}
    _require(bundle_pin == expected_pin and {(r["name"], r["version"]) for r in py} == expected_py, ERROR)
    expected = {r["path"]: r for r in inv["web"]["packages"]}
    matched = {p for p, row in expected.items()
               if all(k not in row or v in row[k] for k, v in
                      zip(("os", "cpu", "libc"), dependency_sources.TARGETS[target], strict=True))}
    actual = {r["path"] for r in npm}
    skipped = sorted(expected.keys() - actual)
    _require(len(npm) == len(actual) == 68 and actual == matched
             and all(all(r[k] == expected[r["path"]][k] for k in ("name", "version", "integrity")) for r in npm)
             and all(expected[p]["optional"] for p in skipped)
             and len(py) == inv["python"]["applicable_count"]
             and len(py)+len(npm) == len(dependencies), ERROR)
    review = dict(edition=edition, target=target, source_commit=inv["source_commit"],
                  installer_sha256=inv["zip_sha256"], bundle_sha256=bundle_pin,
                  lock_sha256=inv["web"]["sha256"], requirements_sha256=inv["python"]["sha256"],
                  python=len(py), npm=len(npm), optional_not_in_bundle=skipped,
                  missing_direct_notice=[r["sha256"] for r in dependencies if not has_direct(r)],
                  dependencies=[r["sha256"] for r in dependencies], bom="sbom/" + key + ".cdx.json")

    def included(origin):
        return [cdx.component("file", n["title"], f"notice:{origin}:{n['index']}",
                              pin=n["text_sha256"], attrs=cdx.properties(source=n["source"], evidence="notice-text"))
                for n in notices if n["source"].startswith(origin + "!/")]

    w, lab, v = inv["wheel"], inv["lab"], inv["vendor"]
    vendor = cdx.component("library", "semver", "replacement", version=v["replacement"].split("@")[1],
                           attrs=cdx.properties(source=v["path"], replaces=v["original"], location=v["scope"]),
                           children=[cdx.component("file", f, "replacement:" + f, pin=h)
                                     for f, h in sorted(v["files_sha256"].items())])
    vendor["licenses"] = [cdx.declared(v["license_declaration"])]
    parts = [cdx.component("library", w["name"], "wheel", pin=w["sha256"], version=w["version"],
                           children=included(ref.WHEEL)),
             cdx.component("file", ref.LAB, "lab", pin=lab["sha256"], children=included(ref.LAB),
                           attrs=cdx.properties(python=lab["python"], pyodide=lab["pyodide"])), vendor]
    installer = "Autograde-Portal-" + edition + ".zip"
    bom = cdx.document(installer, inv["zip_sha256"], key, parts, version=inv["release"])
    # The dependencies are separate inputs. Never mark an offline archive as
    # embedded in the server ZIP, or a lockfile match as an observed installation.
    bundle = cdx.component("file", target + ".zip", "reference-inputs", pin=bundle_pin,
                           attrs=cdx.properties(scope="external reference only; test-only wheels omitted"),
                           children=[_lib(row) for row in dependencies])
    bom["components"].append(bundle)
    ids = ["delivery", *(item["bom-ref"] for item in cdx.flatten(bom["components"]))]
    _require(len(ids) == len(set(ids)), ERROR)
    bom["compositions"][0]["assemblies"] = ids
    return review, bom
