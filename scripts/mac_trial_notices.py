"""Build and re-check the offline notice shelf for the actual Mac classroom.

No third-party module is loaded. Release hashes in the outer installer index
cover the shipped bytes, even when Mach-O signatures change after this step.
"""
from __future__ import annotations

from base64 import b64encode
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import re

if __package__:
    from . import mac_trial_followup_page as reader
    from . import mac_trial_lab_evidence as lab, mac_trial_versions as versions
    from . import mac_trial_inventory as inventory, mac_trial_native_evidence as native
    from . import mac_trial_python_notices as python, mac_trial_web_notices as web, mac_trial_supplement as supplement
else:
    import mac_trial_followup_page as reader
    import mac_trial_lab_evidence as lab
    import mac_trial_versions as versions
    import mac_trial_inventory as inventory
    import mac_trial_native_evidence as native
    import mac_trial_python_notices as python
    import mac_trial_web_notices as web
    import mac_trial_supplement as supplement

VERSION = "10.49.2"
PREVIOUS = "10.49.0"
SERVER_WHEEL = ".runtime/Autograde-Institution-Python/source/release/school_autograde-0.1.0-py3-none-any.whl"
WHEEL_PINS = {
    PREVIOUS: "5799a8dc244c76049f7569125b0dca3187b1a44ca8b68ca18f44d14d2115ef86",
    VERSION: "5d6220f4dac74a40ff0ab3436ed9dac9300b4677725baed65edfe97853bf6ea9",
}
PIN = "Autograde Python.app/Contents/Resources/Notices.sha256"
REVIEW_PIN = "4741e5d948da999aa530ebb9d08557307d5bb5f7034bc98da48de0ad38c6d1ca"
# Only the reviewed subset whose inputs also occur in the classroom is inherited.
REFERENCE = "notices/trial/reference.json"
REFERENCE_PIN = "6f894c1c15233988c2852210e915356b3f674ae9798aeb2648bdddcbb81c3038"
CATALOG = "notices/components.json"
SBOM = "notices/Autograde-Python.cdx.json"
PAGE = "notices/START.html"
OBSOLETE = {"notices/wheels/pip-24.2/01-AUTHORS.txt", "notices/wheels/pip-24.2/02-LICENSE.txt"}
TEMPLATE = Path(__file__).with_name("mac_trial_notices.html")
KIT = ".runtime/Autograde-Institution-Python/source/"
GRADER = ".local/Autograde-Python-Grader-linux-arm64.pyz"
GROUPS = {"학생 실습실": "lab", "서버 내장 명세": "native", "격리 채점기": "grader", "pip 내장": "grader-pip"}
LABELS = {
    "runtime": "Mac 실행 환경", "python": "서버 Python", "pip": "Mac 설치 도구",
    "browser": "브라우저 연동", "node": "Node.js", "npm": "웹 패키지", "next": "Next.js 내장",
    "lab": "학생 실습실", "native": "암호화 패키지 내장", "grader": "Linux 채점기", "grader-pip": "채점기 pip 내장",
}


def check(ok, reason="Mac 시연 앱의 구성요소와 고지 원문을 다시 확인하세요."):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def inherited(review):
    """Bind reference notices to files rather than trusting a server version label."""
    check(digest(review) == REVIEW_PIN)
    original = json.loads(review)
    pins = original["reused_material"]["matched_sha256"]
    sources = {KIT + key: pins[key] for key in ("web/package-lock.json", "release/Autograde-Python-Lab.zip",
                                               "release/server-requirements.txt")}
    sources[GRADER] = original["grader_sha256"]
    records = []
    for item in original["components"]:
        if item["group"] not in GROUPS:
            continue
        group = GROUPS[item["group"]]
        path = {"lab": KIT, "native": "wheels/"}.get(group, ".local/") + item["path"]
        records.append(dict(group=group, name=item["name"], version=item["version"], source=path,
                            license=item["license"], notices=[s.removeprefix("notices/") for s in item["notices"]]))
    check(Counter(c["group"] for c in records) == {"lab": 9, "native": 41, "grader": 124, "grader-pip": 18})
    hashes = {k: v for k, v in original["files"].items() if k not in OBSOLETE}
    return encode(dict(records=records, pins=sources | hashes))


def _read(archive, index, path, limit=2 << 20):
    check(path in index and 0 < archive.getinfo(path).file_size <= limit)
    raw = archive.read(path)
    check(digest(raw) == index[path][0])
    return raw


def _native(archive, index):
    def texts(folder):
        return sorted(k[8:] for k in index if k.startswith("notices/" + folder + "/"))
    description = json.loads(_read(archive, index, "notices/private-python/SOURCE.json"))
    check(description["version"] == "3.12.16")
    info = json.loads(_read(archive, index, "notices/private-python/PYTHON.json"))
    rows = [dict(group="runtime", name="CPython", version=description["version"],
                 license=" · ".join(info["licenses"]), source=".local/python/bin/python3.12",
                 notices=texts("private-python/licenses"))]
    bottles = json.loads(_read(archive, index, "notices/private-nginx/SOURCES.json"))["bottles"]
    targets = {"nginx": ("NGINX", "bin/nginx"), "openssl@4": ("OpenSSL", "lib/libssl.4.dylib"),
               "pcre2": ("PCRE2", "lib/libpcre2-8.0.dylib")}
    check({p.split("/")[0] for p in bottles} == targets.keys())
    for folder in sorted(bottles):
        project, version = folder.split("/")
        name, path = targets[project]
        rows.append(dict(group="runtime", name=name, version=version, source=".local/nginx/" + path,
                         license="", notices=texts("private-nginx/" + folder)))
    check(all(row["notices"] for row in rows))
    return rows


def publication(rows, originals, *, rebuilt=None, graph=None, release=VERSION):
    """One text per logical path. Multiple records may refer to the same notice."""
    groups = Counter()
    hashes, bodies = {}, {}
    for row in rows:
        check(row.keys() - {"evidence", "version_proof"} == {"name", "version", "license", "group", "notices", "source"})
        if "evidence" in row:
            check(row["evidence"]["scope"] in {"reference", "direct", "unlinked", "declaration", "bundle"})
            check((row["evidence"]["scope"] == "unlinked") == (not row["notices"]))
        check(row["group"] in LABELS and row["name"] and row["source"])
        check(all(isinstance(row[k], str) and len(row[k]) <= 2048 and (not row[k] or row[k].isprintable())
                  for k in ("name", "version", "license", "source")))
        groups[row["group"]] += 1
        check(len(set(row["notices"])) == len(row["notices"]))
        for name in row["notices"]:
            check(name in originals and not name.startswith("/") and set(name.split("/")).isdisjoint({"", ".", ".."})
                  and not re.search(r"[\\:\x00-\x1f]", name))
            if name in hashes:
                continue
            data = originals[name]
            check(0 < len(data) <= 2 << 20)
            text = data.decode("utf-8")
            check(text.strip() and "\0" not in text)
            hashes[name] = digest(data)
            bodies[name] = text
    check(set(hashes) == originals.keys() and sum(len(v) for v in originals.values()) < 24 << 20)
    report = dict(schema="autograde.mac-trial-notices.v1", release=release, evaluation_only=True,
                  license_review_complete=False, production_approved=False, groups=groups,
                  reference_sha256=REVIEW_PIN, notices=hashes, components=rows)
    if any(r.get("version_proof") and r["group"] == "next" for r in rows):
        report["web_evidence"] = versions.provenance()
        if rebuilt is not None:
            report["web_evidence"]["reproduction"] = rebuilt
        if graph is not None:
            check(rebuilt is not None)
            report["web_evidence"]["graph"] = dict(receipt_sha256=versions.GRAPH_PIN, reproduction=graph)
    catalog = encode(report)
    sbom = inventory.create(report, catalog)
    template = None
    if graph is not None:
        unknown = sum(not item.get("version") for item in sbom["components"])
        missing = {i for i, row in enumerate(rows, 1)
                   if not row["notices"] or row.get("evidence", {}).get("scope") == "declaration"}
        for item in sbom["components"]:
            if not item.get("version"):
                missing.update(int(p["value"]) for p in item["properties"] if p["name"] == "autograde:catalog-row")
        template = reader.template(len(graph["modules"]), unknown, len(missing), installed=True, release=release)
    return {CATALOG: catalog, SBOM: encode(sbom), PAGE: render(report, bodies, sbom, template=template)}


def render(report, bodies, sbom, *, template=None):
    # The page is a single file even under file://. A notice is always data.
    if template is None:
        template = TEMPLATE.read_text(encoding="utf-8")
    payload = encode(dict(index=report, labels=LABELS, texts=bodies, sbom=sbom)).decode()
    payload = payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    for tag in ("style", "script"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", template, re.S)
        token = b64encode(sha256(source.encode()).digest()).decode()
        template = template.replace("@@" + tag + "@@", token)
    check(template.count("@@DATA@@") == 1)
    return template.replace("@@DATA@@", payload).encode()


def generate(archive, index, *, release=VERSION):
    # The two trials ship the same third-party inventory but different first-party code.
    check(release in WHEEL_PINS and index.get(SERVER_WHEEL, (None,))[0] == WHEEL_PINS[release],
          "Mac 시연 앱과 서버 패키지의 버전이 다릅니다.")
    check(not OBSOLETE.intersection(index))
    reference = _read(archive, index, REFERENCE)
    check(digest(reference) == REFERENCE_PIN)
    baseline = json.loads(reference)
    check(all(path in index and index[path][0] == pin for path, pin in baseline["pins"].items()))
    rows = _native(archive, index)
    files = {}
    for module in (python, web):
        items, added = module.collect(archive, index)
        check(not files.keys() & added.keys())
        rows.extend(items)
        files.update(added)
    verified = supplement.attach(archive, index, rows, lambda name: _read(archive, index, name))
    rows.extend(baseline["records"])
    native.attach(archive, index, rows)
    rebuilt, graph = versions.attach(archive, index, rows)
    lab.attach(archive, index, rows)
    files.update({supplement.PREFIX.removeprefix("notices/") + k: v for k, v in verified.items()
                  if k != supplement.sources.RECEIPT})
    originals = dict(files)
    for row in rows:
        check(row["source"].partition("!")[0] in index)
        for name in row["notices"]:
            if name not in originals:
                originals[name] = _read(archive, index, "notices/" + name)
    documents = publication(rows, originals, rebuilt=rebuilt, graph=graph, release=release)
    # Changes to the reviewed native input set or a newly unlinked text
    # must be considered explicitly before a package can be published.
    catalog, sbom = (CATALOG_PIN, SBOM_PIN) if release == VERSION else (V1049_CATALOG, V1049_SBOM)
    check(digest(documents[CATALOG]) == catalog, "Mac 고지 목록의 버전, 원문 또는 연결 관계가 변경됐습니다.")
    check(digest(documents[SBOM]) == sbom, "Mac 구성요소 명세와 공급자 범위가 변경됐습니다.")
    return {"notices/" + key: data for key, data in files.items()} | documents


def verify(archive, index):
    info = plistlib.loads(_read(archive, index, "Autograde Python.app/Contents/Info.plist"))
    files = generate(archive, index, release=info.get("CFBundleShortVersionString"))
    extra = supplement.PREFIX + supplement.sources.RECEIPT
    check({k for k in index if k.startswith("notices/trial/")} ==
          {REFERENCE, extra} | {k for k in files if k.startswith("notices/trial/")})
    check(not index[extra][1])
    files[PIN] = digest(files[PAGE]).encode()
    for path, value in files.items():
        check(_read(archive, index, path, 64 << 20) == value and not index[path][1],
              "Mac 고지 목록 또는 앱에 기록된 검증값이 일치하지 않습니다.")


V1049_CATALOG = "61d464082a30cb2dc1b302e1c3dd0bcd3036972fee05fb6e3f9577072add46c9"
V1049_SBOM = "c5c35d1f617ca978a004558af9245fddd5a9ce8128f05e022628730d988c9272"
CATALOG_PIN = "14e286b331e729095e9876889169524597bd5bad3179c18474139e506c0be819"
SBOM_PIN = "081701f3568bbbdd5fcfdfcb5d2accfda17dae819a676886fce55113d08e0427"
