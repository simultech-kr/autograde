"""A separate pip source notice must bind to both shipped images without becoming an in-image notice."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def example(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import delivery_pip as pip
    from delivery_catalog import catalog

    # Use only the local mapping and deterministic archive format, no package download or image.
    spec = runpy.run_path(str(SCRIPTS / "grading/pip_vendor_notices.py"))
    images, graders, declared, vendors = [], {"images": []}, [], []
    inventories, files = {}, {"README.md": b"Source supplement"}
    for label, names in spec["NOTICES"].items():
        pkg = dict(zip(("name", "version"), label.split("==")))
        declared.append(pkg)
        references = []
        for name in names:
            path = "notices/" + name + ("" if name.endswith(".txt") else ".txt")
            files[path] = name.encode()
            references.append(dict(source=spec["PREFIX"] + name, path=path, sha256=sha256(files[path]).hexdigest()))
        vendors.append({**pkg, "notices": references})
    for arch in ("arm64", "amd64"):
        digest = sha256(arch.encode()).hexdigest()
        common = dict(arch=arch, manifest_sha256=digest, archive_sha256=digest)
        inv = dict(**common, pip_version="25.0.1", pip_vendored=declared,
                   debian_packages=[], notices={})
        path = f"notices/graders/{arch}/inventory.json"
        inventories[path] = json.dumps(inv).encode()
        images.append(dict(**common, grader=arch, grader_sha256=digest, matched_files=280))
        graders["images"].append(dict(**common, path=arch, sha256=digest, pip_version="25.0.1",
                                      inventory_path=path, python_version="3.12"))
    report = dict(schema="autograde.pip-vendor-evidence.v1", production_approved=False,
                  license_review_complete=False, source_url="https://" + spec["HOST"] + spec["URL_PATH"],
                  source_sha256=spec["PIN"], images=images, vendors=vendors, source_prefix=spec["PREFIX"],
                  installed_prefix=spec["VENDOR"], notice_count=21,
                  matched_sha256={f"module_{i}.py": "0"*64 for i in range(280)})

    def inspect(pin=True):
        path = tmp_path / "review.zip"
        payload = spec["_zip"]({**files, "review.json": json.dumps(report).encode()})
        path.write_bytes(payload)
        if pin:
            monkeypatch.setattr(pip, "PIN", sha256(payload).hexdigest())
        return pip.inspect_pip(path, graders, inventories)

    return inspect, files, report, graders, inventories, catalog


def test_separate_notices_match_both_catalogs_without_copying_launchers_or_readme(example):
    inspect, files, report, graders, inventories, catalog = example
    summary, evidence = inspect()
    assert len(evidence) == 22 and summary["shipped_in_grader"] is False
    assert set(evidence) == {"notices/pip-source/" + name for name in files.keys() - {"README.md"}} | {
        summary["review_path"]}
    assert json.loads(evidence[summary["review_path"]]) == report
    graders["pip_source"] = summary
    groups = {"macos-native": {}, "linux-native": {}}
    ide = dict(review_path="review", index_path="index")
    inventories["review"] = json.dumps({"platforms": {key: {"components": []} for key in groups}}).encode()
    inventories["index"] = json.dumps({**groups, "vsix": {}}).encode()
    rows = catalog(dict(release="R9.0", graders=graders, wheels={"components": []}, ide=ide,
                        server=dict(web=[], python=[])), {**evidence, **inventories})
    assert len(rows) == 36 and all(row["status"] == "소스 원문 · 채점기 미동봉" for row in rows)
    for group in ("채점기 arm64", "채점기 amd64"):
        links = [path for row in rows if row["group"] == group for _, path in row["links"]]
        assert len(links) == 21 and set(links) == evidence.keys() - {summary["review_path"]}
        for path in links:
            assert evidence[path] == files[path.removeprefix("notices/pip-source/")]


@pytest.mark.parametrize("failure", [
    "pin", "text", "extra", "alias", "missing", "source", "swapped", "paths", "vendor", "tampered",
    "unmatched", "approval", "image", "manifest", "inventory", "version", "only-arm",
])
def test_bad_supplement_refused_even_with_fresh_manifest_and_outer_pin(example, failure):
    inspect, files, report, graders, inventories, _ = example
    entry = report["vendors"][0]["notices"][0]
    if failure == "text":
        files[entry["path"]] += b"!"
    if failure in ("extra", "alias"):
        files["../extra.txt" if failure == "extra" else entry["path"].upper()] = b"bad"
    if failure == "missing":
        del files[entry["path"]]
    if failure == "source":
        report["source_sha256"] = "a"*64
    if failure == "swapped":
        entry.update(report["vendors"][1]["notices"][0])
    if failure == "paths":
        entry["path"] = "../private.txt"
    if failure == "vendor":
        report["vendors"][0]["version"] = "unknown"
    if failure == "tampered":
        report["images"][1]["grader_sha256"] = "b"*64
    if failure == "unmatched":
        report["matched_sha256"].pop("module_0.py")
    if failure == "approval":
        report["license_review_complete"] = True
    if failure == "image":
        report["images"][0]["archive_sha256"] = "a"*64
    if failure == "manifest":
        report["images"][1]["manifest_sha256"] = "a"*64
    if failure == "inventory":
        key = graders["images"][1]["inventory_path"]
        altered = json.loads(inventories[key])
        altered["pip_vendored"][0]["version"] = "0"
        inventories[key] = json.dumps(altered).encode()
    if failure == "version":
        graders["images"][0]["pip_version"] = "25.1.0"
    if failure == "only-arm":
        graders["images"].pop()
    with pytest.raises(ValueError):
        inspect(pin=failure != "pin")
