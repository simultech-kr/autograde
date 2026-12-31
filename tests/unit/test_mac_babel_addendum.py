"""Separate the installed Mac inventory and the reproduced ncc build inputs."""
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_babel_addendum as add
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac release tooling")


@pytest.fixture(params=["10.48.0", "10.48.1", "10.49.0", "10.49.2"])
def setup(tmp_path, monkeypatch, request):
    release = request.param
    root = tmp_path.resolve()
    installed, supplement, inputs, output = [root / name for name in ("installed", "review", "inputs", "output")]
    inputs.mkdir()
    pins = []
    for i in range(27):
        raw = f"private license body {i}".encode()
        pins.append(add.inputs.digest(raw))
        (inputs / f"{pins[-1]}.txt").write_bytes(raw)
    modules = iter(range(291))
    packages = [
        dict(name=f"@sample/p{i}", version="1.2.3", relationship="direct" if i < 17 else "transitive",
             url=f"https://registry.npmjs.org/@sample/p{i}/archive.tgz", sha256=f"{i:064x}",
             notice=dict(sha256=pins[i % 27], member="LICENSE", scope="whole-file"), license="MIT",
             modules=[dict(module_id=next(modules)) for _ in range(3 if i < 33 else 2)])
        for i in range(129)]
    archive = {"packages-bundle.js": add.inputs.JS, "package.json": "0" * 64}
    trace = dict(
        name="babel-packages", version=None, host="next@16.4.6", scope="inputs only", review_required=True,
        production_approved=False, license_review_complete=False, original_receipt_sha256=add.inputs.RECEIPT,
        graph_sha256=add.inputs.MATERIALS, packages=packages, outputs=archive, runtime=["m1", "m2"],
        inputs={}, entry=dict(module_id=291), build_only=[dict(url=packages[0]["url"])] * 6,
        external=[dict(name=name, module_id=i) for i, name in enumerate(sorted(add.BUILTINS | add.TARGETS.keys()), 292)],
        counts=dict(packages=129, direct=17, transitive=112, input_modules=291, external=14, runtime=2, unique_texts=27))
    data = add.inputs.encode(trace)
    (inputs / add.inputs.FILE).write_bytes(data)
    monkeypatch.setattr(add.inputs, "REVIEW", add.inputs.digest(data))

    rows = [None] * 218
    for number, folder, entry in add.TARGETS.values():
        compiled = installed / add.trial.versions.BASE / folder
        compiled.mkdir(parents=True, exist_ok=True)
        (compiled / entry).write_bytes(b"no JavaScript execution")
        tree = {p.name: add.inputs.digest(p.read_bytes()) for p in compiled.iterdir()}
        rows[number - 1] = dict(name=folder, version="test",
                                version_proof=dict(directory=folder, files=len(tree),
                                                   tree_sha256=add.inputs.digest(add.lineage.sources.encode(tree))))
    inventory = dict(release=release, components=[{"purl": f"pkg:npm/%40sample/p{i}@1.2.3", "bom-ref": f"install-{i}"}
                                 for i in range(2)])
    catalog = dict(release=release, components=rows, notices={f"text-{i}": pin for i, pin in enumerate(pins[:8])})
    bom = f"Autograde-Python-{release}-supplement.cdx.json"
    docs = {add.trial.CATALOG: add.inputs.encode(catalog), bom: add.inputs.encode(inventory)}
    pins = add.trial.original.integrated_pins()
    pins[release] = (*pins[release][:2], add.inputs.digest(docs[add.trial.CATALOG]), add.inputs.digest(docs[bom]))
    monkeypatch.setattr(add.trial.original, "integrated_pins", lambda: pins)
    stats = dict(release=release, review_items=9, unknown_versions=4, production_approved=False,
                 license_review_complete=False)
    bundle = dict(assembly=dict(files=archive), reproduction=dict(receipt_sha256=add.inputs.RECEIPT,
                  materials_sha256=add.inputs.MATERIALS),
                  direct_dependencies=[dict(p, notice_sha256=p["notice"]["sha256"]) for p in packages[:17]])
    add.trial.deliver(docs, installed, supplement, False)
    monkeypatch.setattr(add.trial, "build", lambda path: (docs, stats))
    monkeypatch.setattr(add.lineage, "inspect_babel", lambda web, catalog: bundle)
    return (installed, supplement, inputs, output), stats, bundle


def test_separate_inventory_is_incomplete_and_does_not_copy_memos_or_code(setup):
    params, stats, _ = setup
    output = params[-1]
    result = add.build(*params)
    assert result == add.build(*params, verify=True)
    assert not result["schema_validated"] and not result["production_approved"]
    assert not result["license_review_complete"] and result["review_items_unchanged"] == 9
    assert result["counts"]["new_purls"] == 127 and result["counts"]["new_texts"] == 19
    assert sorted(result["files"]) == ["START.html", add.BOM, add.EVIDENCE]
    doc = json.loads((output / add.BOM).read_bytes())
    assert "dependencies" not in doc and doc["compositions"] == [{"aggregate": "incomplete"}]
    assert "version" not in doc["metadata"]["component"]
    assert len({p["purl"] for p in doc["components"]}) == 129
    info = json.loads((output / add.EVIDENCE).read_bytes())
    release = stats["release"]
    assert result["release"] == info["release"] == release
    assert (info["catalog_sha256"], info["parent_sbom_sha256"]) == add.trial.original.integrated_pins()[release][2:]
    assert "Mac " + release in (output / "START.html").read_text()
    props = {p["name"]: p["value"] for p in doc["metadata"]["properties"]}
    assert props["autograde:release"] == release
    assert props["autograde:parent-sbom-sha256"] == info["parent_sbom_sha256"]
    assert info["packages"][0]["matching_parent_purls"] == ["install-0"]
    assert info["packages"][0]["matching_notice_paths"] == ["text-0"]
    assert sum(e["kind"] == "node-builtin" for e in info["external"]) == 7
    assert [e["catalog_ref"] for e in info["external"] if "semver" in e["name"]] == ["mac-next-218"]
    for path in output.iterdir():
        raw = path.read_bytes()
        assert all(s not in raw for s in (b"private license body", b"no JavaScript execution", bytes(output.parent)))
    with pytest.raises(ValueError):
        add.build(*params)


@pytest.mark.parametrize("defect", ["release", "patch", "old-pin", "approved", "old-supplement", "notice", "url", "direct",
                                    "receipt", "output", "target", "module", "builtin", "report", "symlink"])
def test_reject_swapped_parent_mutated_input_and_changed_external_file(setup, defect, monkeypatch):
    params, stats, bundle = setup
    root, supplement, inputs, output = params
    if defect == "release":
        stats["release"] = "10.47.0"
    elif defect in ("patch", "old-pin"):
        release = stats["release"]
        other = {"10.48.0": "10.48.1", "10.48.1": "10.48.0", "10.49.0": "10.48.1", "10.49.2": "10.49.0"}[release]
        if defect == "patch":
            stats["release"] = other
        else:
            pins = add.trial.original.integrated_pins()
            pins[release] = pins[other]
    elif defect == "approved":
        stats["production_approved"] = True
    elif defect == "old-supplement":
        (supplement / f'Autograde-Python-{stats["release"]}-supplement.cdx.json').write_bytes(b"{}")
    elif defect == "notice":
        next(inputs.glob("*.txt")).write_bytes(b"X")
    elif defect == "url":
        bundle["direct_dependencies"][0]["url"] += "?different"
    elif defect == "direct":
        bundle["direct_dependencies"][0]["notice_sha256"] = "1" * 64
    elif defect == "receipt":
        bundle["reproduction"]["receipt_sha256"] = "2" * 64
    elif defect == "output":
        bundle["assembly"]["files"]["package.json"] = "3" * 64
    elif defect in ("target", "symlink"):
        path = root / add.trial.versions.BASE / "semver/index.js"
        if defect == "target":
            path.write_bytes(b"different external file")
        else:
            path.rename(root / "other.js")
            path.symlink_to(root / "other.js")
    else:
        report = inputs / add.inputs.FILE
        data = json.loads(report.read_bytes())
        if defect == "module":
            data["external"][0]["module_id"] = 0
        if defect == "builtin":
            data["external"][0]["name"] = "unexpected"
        report.write_bytes(add.inputs.encode(data) + b" ")
        if defect != "report":
            monkeypatch.setattr(add.inputs, "REVIEW", add.inputs.digest(report.read_bytes()))
    with pytest.raises(ValueError):
        add.build(*params)
    assert not output.exists()


@pytest.mark.parametrize("defect", ["mutate", "extra", "hardlink", "within"])
def test_no_output_alias_or_unverified_attachment(setup, defect):
    args, _, _ = setup
    if defect == "within":
        for path in args[:3]:
            with pytest.raises(ValueError):
                add.build(*args[:3], path / "extra")
        return
    add.build(*args)
    folder = args[-1]
    if defect == "mutate":
        (folder / add.BOM).write_bytes(b"{}")
    elif defect == "extra":
        (folder / "student.csv").touch()
    else:
        os.link(folder / add.EVIDENCE, folder.parent / "copy")
    with pytest.raises(ValueError):
        add.build(*args, verify=True)
