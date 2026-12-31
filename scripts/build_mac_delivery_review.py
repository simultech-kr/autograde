"""Build an offline receiving check from the exact 10.49.2 professor handoff.

Do not install the app or execute code from the input. The original SBOM covers
the full build. delivery.json records the reduced file scope separately.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from . import build_mac_classroom_runtime as classroom, build_mac_professor_demo as demo
    from . import mac_delivery_overlap, mac_trial_lab_evidence as lab
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_mac_classroom_runtime as classroom
        import build_mac_professor_demo as demo
        import mac_delivery_overlap
        import mac_trial_lab_evidence as lab
    finally:
        sys.path.pop(0)


VERSION = "10.49.2"
REPORT_PIN = "9c8f7095e1206816838b5b5ce287f7e4b47f8162f6ef2426e7aa65343bdeccb5"
PROFESSOR = "Autograde-Python-Professor-10.49.2-arm64.zip"
PROFESSOR_PIN = "db4b411812c13ad00427a90a0184ff765c86a95ea456b99ef80c14a9a75c3b60"
RESOURCES = "Autograde Python Setup.app/Contents/Resources/"
SUPPLEMENT = "Autograde-Python-10.49.2-Supplement"
LINEAGE = "Lineage-10.49.2"
VERIFY = "Verification-10.49.2.json"
# Read only the independently reviewed files. Never walk the caller's folder
# or package the browser profile, private instructor data or local reports.
PINS = {
    VERIFY: "f5b0d1c1117766049c60f18601f608221088c236cbfa3e67fe474bfdd8e95962",
    f"{SUPPLEMENT}/START.html": "0b2e5a5fb7b6981f0377691d691c3f57627c6be40af19be5aacbfee447dc74cc",
    f"{SUPPLEMENT}/components-supplement.json": "675f837bb192fd1a67cdc46b93ba95acc3d10b43ddd50151f7b74ec8eda5ed21",
    f"{SUPPLEMENT}/Autograde-Python-10.49.2-supplement.cdx.json":
        "dbe8ee80ba23b5320546d92b6a73723c1bdfb6fa5d6fde6f67598d65031a17a7",
    f"{SUPPLEMENT}/Autograde-review-10.49.2-supplement.json":
        "ca74a84fa20752f8ede397aa98e1efe77a559cd1389df437881f394329826215",
    f"{LINEAGE}/START.html": "0de03e68647c0f0b1a4f7c3187185a6dd9a7b9711b72ed8d7cbc6552d601d4a8",
    f"{LINEAGE}/evidence.json": "0a3cf98ca9c664a81960e3f4e91cff13658808b17a0c898709248613699913d3",
    "Babel-10.49.2/START.html": "e672b826a5b86d8b6dbfac0cc98afb97066617c2dc3cb22f5b2432947925805a",
    "Babel-10.49.2/babel-inputs.cdx.json": "c78f7813a1adbef4148d5fa7bf0ec1790d292c3f4ced4d34a08a82ca53304d5a",
    "Babel-10.49.2/evidence.json": "007e51db88e2360f176101d203bde07cdbacf755d57b4402d5ba47be2f6fb184",
}
TEMPLATE = Path(__file__).with_name("mac_delivery_review.html")


def check(ok, message="시연 자료가 10.49.2 검토본과 다릅니다. 원본과 보완 자료를 확인하세요."):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def read_verified(path, pin, limit):
    check(path.parent.resolve(strict=True) == path.parent.absolute(), "원본이 있는 폴더의 실제 경로를 지정하세요.")
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "일반 파일과 크기를 확인하세요.")
    with path.open("rb") as f:
        check(os.path.samestat(info, os.fstat(f.fileno())))
        data = f.read(info.st_size + 1)
    check(len(data) == info.st_size and digest(data) == pin, f"{path.name}의 SHA-256이 일치하지 않습니다.")
    return data


def delivery(path):
    raw = read_verified(path, PROFESSOR_PIN, 192 << 20)
    files = [{"name": PROFESSOR, "sha256": PROFESSOR_PIN, "bytes": len(raw)}]
    with ZipFile(BytesIO(raw)) as package:
        names = {*demo.PINS, *("workshop/" + name for name in demo.PAGES)}
        check(sorted(package.namelist()) == sorted(names))
        parts = {name: package.read(name) for name in demo.PINS}
        check({name: digest(data) for name, data in parts.items()} == demo.PINS)
        for name in (demo.SETUP, demo.WORKSHOP):
            files.append({"name": name, "sha256": demo.PINS[name], "bytes": len(parts[name])})
        with ZipFile(BytesIO(parts[demo.WORKSHOP])) as workshop:
            check(sorted(workshop.namelist()) == sorted(demo.PAGES))
            pages = {name: workshop.read(name) for name in demo.PAGES}
            check(all(package.read("workshop/" + n) == data for n, data in pages.items()))
    del raw
    with ZipFile(BytesIO(parts[demo.SETUP])) as setup:
        compact = setup.read(RESOURCES + "Trial.pyz")
        check(setup.read(RESOURCES + "Trial.sha256").decode() == digest(compact) == classroom.CLASSROOM)
    return files, compact, pages["lesson.html"]


def lab_review(archive, lesson, catalog):
    raw = archive.read(lab.LAB)
    check(digest(raw) == lab.LAB_PIN)
    with ZipFile(BytesIO(raw)) as source:
        check(source.namelist() == [lab.HTML])
        installed = source.read(lab.HTML)

    def payload(page, marker):
        check(page.count(marker) == 1)
        return json.loads(page.split(marker, 1)[1].split(b"</script>", 1)[0])

    browser = payload(lesson, b'id="lab-data">')
    app = payload(installed, b'id="data">')
    check(all(browser[k] == app[k] for k in ("worker", "bridge", "version", "pyodide", "assets", "notices")))
    tree = lab._embedded(browser)
    notices = {item["title"]: digest(item["text"].encode()) for item in browser["notices"]}
    rows = [c for c in catalog["components"] if c["group"] == "lab"]
    check(len(notices) == len(browser["notices"]) == len(rows) == 9)
    check({row["name"]: digest(archive.read("notices/" + row["notices"][0])) for row in rows} == notices)
    return dict(files=lab.FILES, tree_sha256=tree, notices=notices, lab_sha256=lab.LAB_PIN,
                lesson_sha256=digest(lesson), worker_sha256=digest(browser["worker"].encode()),
                bridge_sha256=digest(browser["bridge"].encode()))


def actual_paths(records, index):
    """Compare nonempty files by digest. A removed path need not mean removed bytes."""
    by_digest = {}
    for name, (pin, _) in index.items():
        if name.startswith(classroom.WEB) and pin != digest(b""):
            by_digest.setdefault(pin, []).append(name.removeprefix(classroom.WEB))
    result = []
    for entry in records:
        source = entry["source"]
        evidence = entry["evidence"]
        item = {k: entry[k] for k in ("catalog_row", "name", "version", "action", "source", "reasons")}
        item.update(summary=evidence["summary"], review_required=True)
        if source == lab.LAB + "!/" + lab.HTML:
            check(evidence["lab_sha256"] == lab.LAB_PIN)
            item["presence"] = "shared_lab"
        else:
            check(source.startswith(classroom.MODULES))
            folder = source.rsplit("/", 1)[0] + "/"
            originals = evidence.get("assembly", evidence)["files"]
            item["files"] = {name: {"sha256": pin, "matches": sorted(by_digest.get(pin, []))}
                             for name, pin in originals.items() if pin != digest(b"")}
            check(item["files"])
            direct = {n: i[0] for n, i in index.items() if n.startswith(folder)}
            if direct:
                check(direct == {folder + name: pin for name, pin in originals.items()})
                item["presence"] = "direct"
            elif any(file["matches"] for file in item["files"].values()):
                item["presence"] = "relocated"
            else:
                item["presence"] = "unmatched"
        result.append(item)
    return result


def audit(professor, original, evidence):
    check(classroom.RELEASE == VERSION)
    check(evidence.is_dir() and evidence.resolve(strict=True) == evidence.absolute()
          and original.parent.resolve(strict=True) == original.parent.absolute(),
          "검토 자료와 전체판의 실제 경로를 지정하세요.")
    docs = {}
    for name, pin in PINS.items():
        path = evidence / name
        check(path.parent == evidence or not path.parent.is_symlink())
        docs[name] = read_verified(path, pin, 6 << 20)
    proof = json.loads(docs[VERIFY])
    lineage = json.loads(docs[f"{LINEAGE}/evidence.json"])
    check(lineage["release"] == proof["release"] == VERSION and proof["pyz_sha256"] == classroom.ORIGINAL
          and proof["review_verified"] and not proof["production_approved"] and not proof["license_review_complete"])
    files, compact_data, lesson = delivery(professor)
    full_data, selected, scope, _ = classroom.parent_plan(original)
    with ZipFile(BytesIO(compact_data)) as compact, ZipFile(BytesIO(full_data)) as parent:
        index = classroom._verified(compact)
        check(index == selected and compact.read(classroom.SCOPE) == classroom.encoded(scope))
        for name in (classroom.notices.PAGE, classroom.notices.CATALOG, classroom.notices.SBOM, classroom.SCOPE):
            docs[name] = compact.read(name)
        check(digest(docs[classroom.notices.CATALOG]) == lineage["original_catalog_sha256"]
              and digest(docs[classroom.notices.SBOM]) == lineage["original_sbom_sha256"])
        lab_info = lab_review(compact, lesson, json.loads(docs[classroom.notices.CATALOG]))
        items = actual_paths(lineage["items"], index)
        overlap = mac_delivery_overlap.inspect(parent, compact)
    check(len(items) == 9 and sum(it["presence"] == "shared_lab" for it in items) == 3)
    report = dict(schema="autograde.mac-delivery-review.v1", release=VERSION, evaluation_only=True,
                  production_approved=False, license_review_complete=False, publisher_verified=False,
                  files=files, classroom_sha256=classroom.CLASSROOM, original_sha256=classroom.ORIGINAL,
                  installed_files=len(index), runtime=scope["runtime"], lab=lab_info, overlap=overlap,
                  before=proof["original"]["review_items"], additional=proof["supplement"]["additional_versions"],
                  items=items, evidence={name: digest(data) for name, data in docs.items()})
    check(report["before"] - report["additional"] == len(items))
    return report, docs


def render(report, downloads):
    page = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = page.replace("@REPORT@", payload)
    for i, data in enumerate(downloads):
        page = page.replace(f"@DOWNLOAD{i}@", b64encode(data).decode("ascii"))
    for tag in ("style", "script"):
        check(page.count(f"<{tag}>") == 1)
        content = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        pin = b64encode(sha256(content.encode()).digest()).decode()
        page = page.replace("@" + tag.upper() + "@", "'sha256-" + pin + "'")
    return page.encode()


def bundle(output, report, docs):
    check(output.suffix == ".zip" and not os.path.lexists(output) and output.parent.is_dir()
          and output.parent.resolve(strict=True) == output.parent.absolute(),
          "기존 폴더 안에 새 ZIP 파일명을 지정하세요.")
    check(report.get("evaluation_only") is True
          and all(report.get(flag) is False for flag in
                  ("license_review_complete", "production_approved", "publisher_verified"))
          and digest(classroom.encoded(report)) == REPORT_PIN)
    check(set(docs) == PINS.keys() | {classroom.notices.PAGE, classroom.notices.SBOM,
                                     classroom.notices.CATALOG, classroom.SCOPE})
    check(report["evidence"] == {name: digest(data) for name, data in docs.items()})
    receipt = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2).encode()
    downloads = (receipt, docs[f"{SUPPLEMENT}/Autograde-Python-{VERSION}-supplement.cdx.json"])
    files = {"START.html": render(report, downloads), "delivery.json": receipt, **docs}
    with TemporaryDirectory(dir=output.parent) as folder:
        path = Path(folder) / "review.zip"
        with ZipFile(path, "x") as z:
            for name, data in sorted(files.items()):
                info = ZipInfo(name)
                info.external_attr = 0o100600 << 16
                z.writestr(info, data, compress_type=ZIP_DEFLATED)
        path.chmod(0o600)
        with ZipFile(path) as z:
            check(sorted(z.namelist()) == sorted(files) and all(z.read(n) == v for n, v in files.items()))
        pin = digest(path.read_bytes())
        os.link(path, output)
    return pin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("professor", "original", "evidence", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    result, documents = audit(args.professor, args.original, args.evidence)
    print(bundle(args.output, result, documents))
