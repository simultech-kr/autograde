"""Exercise R10.19 variant analysis with in-memory review and installation members only."""
from hashlib import sha256
import json
from pathlib import Path
import struct

import pytest


def _json(obj):
    return json.dumps(obj, sort_keys=True).encode()


def _mach(uuid, payload):
    # A minimal data fixture for two load commands. Not an executable.
    offset = 32 + 24 + 16 + len(payload)
    signature = b"\xfa\xde\x0c\xc0" + bytes([uuid])
    return (struct.pack("<8I", 0xfeedfacf, 0x0100000c, 0, 8, 2, 40, 0, 0)
            + struct.pack("<II", 0x1b, 24) + bytes([uuid]) * 16
            + struct.pack("<IIII", 0x1d, 16, offset, len(signature)) + payload + signature)


def _data(v, issue):
    origins = dict(schema="autograde.instructor-mac-sources.v1", archive_sha256="a" * 64,
                   license_review_complete=False, supplemental={})
    report = dict(release="R10.19", license_review_complete=False, ide_summary=dict(
        extension="0.5.37", origins_path=v.ORIGINS, artifacts=[dict(path="Autograde IDE.app.zip", sha256="a" * 64)]),
        rows=[])
    ide, review = {}, {}
    for root in (v.EXAMPLE, v.CORE, v.NODE, v.GIT):
        name, version, label, owner, paths = v.CASES[root]
        native = root in (v.CORE, v.GIT)
        pkg = dict(name=name, version=version)
        if label != "NOASSERTION":
            pkg["license"] = label
        if native:
            pkg["scripts"] = {"install": "node-gyp rebuild"}
            ide[root + "binding.gyp"] = _json(dict(targets=[dict(
                target_name="vscode_fs", conditions=[["OS=='mac'", dict(sources=["src/copyfile.cc"])]])]))
            ide[root + "lib/native.js"] = b"require('../build/Release/vscode_fs.node')"
            ide[root + "src/copyfile.cc"] = b"NODE_API_MODULE(vscode_fs, Init)"
            ide[root + v.BINARY] = _mach(1 if root == v.CORE else 2,
                                         b"change" if issue == "code" and root == v.GIT else b"sample")
            if issue == "malformed":
                ide[root + v.BINARY] = ide[root + v.BINARY][:32]
        else:
            parent = root.rstrip("/").rsplit("/", 1)[0] + "/"
            parent_name, _, parent_ver = owner.rpartition("@")
            ide[parent + v.PKG] = _json(dict(name=parent_name, version=parent_ver, license="MIT", main="dist/index.js"))
            ide[parent + "LICENSE"] = b"MIT License"
            if root == v.NODE:
                pkg["module"] = "node_maintainer.js"
                ide[root + "node_maintainer_bg.wasm"] = b"\0asm\1\0\0\0test" if issue != "wasm" else b"not wasm"
                ide[root + "README.md"] = b"https://github.com/orogene/orogene/blob/main/LICENSE"
                ide[parent + "dist/index.js"] = (b'require("../node-maintainer/node_maintainer"); '
                                                b'require("../node-maintainer/node_maintainer_bg.wasm"); '
                                                b'node_maintainer_1.initSync')
            else:
                ide[parent + "readme.markdown"] = b"# example\n``` json\n" + _json(pkg) + b"```"
                ide[root + "url.js"] = b"require('../'); github(require('./package.json'))"
        ide[root + v.PKG] = _json(pkg)
        location = root + v.PKG
        text = b"MIT License"
        digest = sha256(text).hexdigest()
        doc = ("notices/ide-sources/text/" if native else "notices/ides/text/") + digest + ".txt"
        review[doc] = text
        notice = dict(kind="cglicenses" if native else "parent", file=doc, sha256=digest, path="reference")
        files = {}
        for path in paths:
            pin = sha256(ide.setdefault(root + path, b"fixture")).hexdigest()
            files[path] = dict(sha256=pin, source_sha256=None if path == v.BINARY else pin,
                               state="missing" if path == v.BINARY else "matched")
        record = dict(ref="package:" + location, name=name, version=version, owner=owner,
                      manifest_sha256=files[v.PKG]["sha256"], source_sha256="b" * 64,
                      source_path=v.PKG if native else root.rstrip("/").rsplit("/", 1)[1] + "/" + v.PKG,
                      owner_declaration="" if native else "MIT", declarations=[label], files=files,
                      kind="npm" if native else "nested", differences=[v.BINARY] if native else [],
                      notices=[notice], installed=len(paths), matched=len(paths) - int(native),
                      missing=int(native), changed=0, not_checked=0)
        origins["supplemental"][record["ref"]] = record
        attention = ["파일 차이"] if native else ["상위 선언과 다름"]
        if root == v.EXAMPLE:
            attention.insert(0, "선언 확인")
        report["rows"].append(dict(name=name, version=version, location=location, label=label,
                                   attention=attention, links=[["reference", doc]]))
    review[v.ORIGINS] = _json(origins)
    return report, ide, review


@pytest.fixture
def variants(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import semester_notice_variants
    return semester_notice_variants


def test_variants_in_report_order_with_replayable_evidence(variants):
    v = variants
    report, ide, review = _data(v, "")
    before = _json(report)
    result = v.assess(report, ide.__getitem__, review.__getitem__)
    assert before == _json(report) and result == v.assess(report, ide.__getitem__, review.__getitem__)
    assert [item["location"] for item in result] == [row["location"] for row in report["rows"]]
    assert [item["name"] for item in result] == [row["name"] + "@" + row["version"] for row in report["rows"]]
    assert [item["category"] for item in result] == ["문서 예제", "네이티브 빌드 산출물", "내장 실행 모듈", "네이티브 빌드 산출물"]
    assert "Apache-2.0" in result[2]["finding"] and "LICENSE" in result[2]["action"]
    for item in result:
        paths = {e["path"] for e in item["evidence"]}
        assert v.ORIGINS in paths and item["location"] in paths
        if item["name"].startswith("@vscode"):
            assert {v.GIT + v.BINARY, v.CORE + v.BINARY} <= paths
        for e in item["evidence"]:
            data = {"ide": ide, "review": review}[e["source"]][e["path"]]
            assert e["sha256"] == sha256(data).hexdigest()


@pytest.mark.parametrize("issue", ["release", "rows", "label", "wrong_pin", "document", "parent", "example",
                                    "loader", "malformed", "code", "wasm", "source", "count", "path"])
def test_inconsistent_evidence_cannot_produce_a_finding(variants, issue):
    v = variants
    report, ide, review = _data(v, issue)
    if issue == "release":
        report["release"] = "R10.18"
    elif issue == "rows":
        report["rows"][0] = report["rows"][1]
    elif issue == "label":
        report["rows"][2]["label"] = "MIT"
    elif issue == "wrong_pin":
        ide[v.GIT + "SECURITY.md"] = b"altered"
    elif issue == "document":
        review[report["rows"][0]["links"][0][1]] = b"other"
    elif issue in ("parent", "example"):
        ide[v.EXAMPLE.removesuffix("example/") + ("LICENSE" if issue == "parent" else "readme.markdown")] = b"other"
    elif issue == "loader":
        ide[v.NODE.removesuffix("node-maintainer/") + "dist/index.js"] = b"unrelated code"
    elif issue in ("source", "count", "path"):
        origins = json.loads(review[v.ORIGINS])
        record = origins["supplemental"]["package:" + v.GIT + v.PKG]
        if issue == "count":
            record["changed"] = 1
        elif issue == "path":
            record["notices"][0]["file"] = report["rows"][3]["links"][0][1] = "../private"
        else:
            record["files"]["src/copyfile.cc"]["source_sha256"] = "0" * 64
        review[v.ORIGINS] = _json(origins)
    with pytest.raises(ValueError):
        v.assess(report, ide.__getitem__, review.__getitem__)
