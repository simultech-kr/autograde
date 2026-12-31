"""The review attachments remain pending and bound to their installation rows."""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import readiness_web_evidence as web
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline evidence intake runs on macOS and Ubuntu")


@pytest.fixture
def sources(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    folder = root / "evidence/next"
    small = root / "evidence/small"
    for path in (folder, small, root / "sources"):
        path.mkdir(parents=True)

    def pinned(name, value, key):
        raw = web.encode(value)
        (folder / name).write_bytes(raw)
        monkeypatch.setattr(web.lineage, key, web.digest(raw))

    tree = {}
    origins = {"records": {}, "hashes": {}}
    marker = {"rows": [], "commit": "old", "next_16.4.6": "new", "rfc": {"reference": "declaration"}}
    for name in (*web.MARKERS, "unistore", "@next/font", "fontkit"):
        pin = web.digest(name.encode())
        origins["records"][name] = {"sources": [{"sha256": pin}]}
        tree[f"{name}/package.json"] = web.digest((name + ".json").encode())
        if name in web.MARKERS:
            entry = "error.js" if name == "client-only" else "empty.js"
            tree[f"{name}/{entry}"] = web.digest(b"example")
            tree[f"{name}/index.js"] = web.digest(b"")
            files = [dict(file=key.split("/")[1], sha256=value, url=f"https://example.invalid/{ref}/path")
                     for ref in ("old", "new") for key, value in tree.items() if key.startswith(name + "/")]
            marker["rows"].append({
                "name": name, "version": "0.0.1", "license_declaration": "MIT",
                "embedded_notice_present": False, "rfc_exports_match": True,
                "original_and_16.4.6_files": files, "npm_sha256": pin,
            })
    pinned("marker-origin.json", marker, "MARKERS")

    # Exercise the existing 57-output / 12-package / 40-input validators.
    font = {"package.json": tree["@next/font/package.json"], "dist/fontkit/index.js": "font"}
    font.update({str(i): f"hash-{i}" for i in range(55)})
    tree.update({"@next/font/" + k: v for k, v in font.items()})
    products = {}
    refs = {}
    texts = {"Apache-2.0.txt", "brotli-1.3.3-header-excerpt.txt"}
    for i, spec in enumerate(["brotli@1.3.3", "@swc/helpers@0.4.14"] + [f"item{n}" for n in range(10)]):
        notice = {"LICENSE": f"pkg@{i}.txt"} if i >= 4 else {}
        if i == 4:
            notice["NOTICE"] = "other.txt"
        texts.update(notice.values())
        products[spec] = dict(integrity=spec, declaration="MIT", files=notice,
                              chunk_inputs={str(n): "input" for n in range(7 if not i else 3)})
        refs[spec] = dict(metadata_sha256=spec, repository=dict(package_sha256=spec, declared="MIT"))
    refs["@swc/helpers@0.4.14"]["repository"]["root_reference_sha256"] = web.digest(b"root")
    (folder / "swc-root-reference.txt").write_bytes(b"root")
    for name in texts:
        (folder / name).write_bytes(b"notice")
    build = web.encode(dict(modules={"@next/font": {"files": font}}, packages=products))
    trace = dict(fontkit=dict(sha256="font", receipt_sha256=web.digest(build), packages=products,
                              brotli_apache_headers=[str(i) for i in range(7)]),
                 file_sha256={name: web.digest(b"notice") for name in texts})
    pinned("evidence.json", trace, "TRACE")
    pinned("input-origins.json", refs, "ORIGINS")
    (small / "history.json").write_bytes(web.small._history_bytes())
    (small / "unistore-historical-license.txt").write_bytes(b"historical")
    monkeypatch.setitem(web.small.PINS, "unistore-historical-license.txt", web.digest(b"historical"))
    declaration = "unistore-3.4.1.txt"
    (small / declaration).write_bytes(b"declaration")
    origins["hashes"][declaration] = web.digest(b"declaration")
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr("tree.json", web.encode(tree))
        archive.writestr("origins.json", web.encode(origins))
        archive.writestr("next-16.4.6.fontbuild.json", build)
        archive.writestr("user-notes.txt", b"never-copy-this")
    (root / "sources" / web.upstream.NAME).write_bytes(payload.getvalue())
    monkeypatch.setattr(web.upstream, "PIN", web.digest(payload.getvalue()))
    rows = []
    for group, name in web.SELECTED:
        evidence = web.digest(name.encode()) if group == "npm" else tree[f"{name}/package.json"]
        rows.append(dict(group=group, name=name, evidence=evidence, declared="MIT", notices=[],
                         version="0.0.1", parent_sha256=web.lineage.NEXT_SHA256))
    report = dict(release="R10.49.22", components=rows)
    monkeypatch.setattr(web, "REPORT_SHA256", web.digest(web.encode(report)))
    return root, report


def test_separate_web_locations_and_no_silent_approval(sources):
    root, report = sources
    entries, files = web.collect(root, report)
    assert len(entries) == 5 and len(files) == 18
    assert {p for row in entries for p in row["files"]} == set(files)
    assert all(r["review_required"] and r["remaining"] and r["summary"] for r in entries)
    assert all(k.isascii() and k.startswith("web/") and ".." not in k for k in files)
    assert all(b"never-copy-this" not in value for value in files.values())
    standalone, compiled = [r for r in entries if r["name"] == "client-only"]
    assert standalone["evidence"] != compiled["evidence"]
    assert standalone["files"] == compiled["files"] == ["web/client-only.json"]
    assert json.loads(files["web/unistore.json"])["historical_notice_only"] is True
    assert files["web/unistore/declaration-3.4.1.txt"] == b"declaration"
    assert files["web/unistore/historical-only-3.0.3.txt"] == b"historical"
    assert len(json.loads(files["web/font-build.json"])["compiled_files"]) == 57
    assert (entries, files) == web.collect(root, report)


@pytest.mark.parametrize("relative", [
    "sources/" + web.upstream.NAME, "evidence/next/marker-origin.json", "evidence/next/evidence.json",
    "evidence/next/input-origins.json", "evidence/next/pkg@5.txt", "evidence/next/swc-root-reference.txt",
    "evidence/small/history.json", "evidence/small/unistore-3.4.1.txt", "evidence/small/unistore-historical-license.txt",
])
def test_reject_changed_sources(sources, relative):
    root, report = sources
    (root / relative).write_bytes(b"replaced")
    with pytest.raises(ValueError):
        web.collect(root, report)


def test_reject_foreign_inventory_and_wrong_parent_tarball(sources, monkeypatch):
    root, report = sources
    with pytest.raises(ValueError):
        web.collect(root, dict(report, release="R10.49.21"))
    report["components"][1]["parent_sha256"] = "other"
    monkeypatch.setattr(web, "REPORT_SHA256", web.digest(web.encode(report)))
    with pytest.raises(ValueError):
        web.collect(root, report)
