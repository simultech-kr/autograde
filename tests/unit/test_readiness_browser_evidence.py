"""Small offline fixtures for the current template and prior source records."""
from base64 import b64encode
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import readiness_browser_evidence as browser
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution evidence intake uses POSIX files")


def _build(root, monkeypatch, missing=""):
    # Replace the large archive and worker readers. Keep the actual comparison
    # of WASM paths, source Git IDs and all scope/notice checks.
    (root / "browser").mkdir()
    paths = [f"lib/builtins/function{i:02}.c" for i in range(14)]
    wasm = b"\0".join(s.encode() for s in browser.MARKERS.values() if s != missing)
    wasm += b"".join(b"system/lib/compiler-rt/" + path.encode() + b"\0" for path in paths if path != missing)
    data = {"assets": {"pyodide.asm.wasm": b64encode(wasm).decode()}}
    page = b'<script type="application/json" id="data">' + browser.encode(data) + b"</script>"
    kits = {"standard": b"standard", "google": b"google"}
    pins = {name: browser.digest(raw) for name, raw in kits.items()}
    sources = {name: dict(archive_sha256=pin, page_sha256=browser.digest(page)) for name, pin in pins.items()}
    monkeypatch.setitem(browser.opening.semver.STANDALONE_KITS, "R10.49.22", pins)
    monkeypatch.setattr(browser.opening, "_browser", lambda raw, edition: (sources[edition], [], ["worker"]))
    monkeypatch.setattr(browser.opening.browser, "server_sources", lambda raw: (page, {}))
    monkeypatch.setattr(browser.upstream.lab, "_embedded", lambda value: "tree")
    files = {**browser.upstream.lab.FILES, "pyodide.asm.wasm": browser.digest(wasm)}
    monkeypatch.setattr(browser.upstream.lab, "FILES", files)

    notices, components = [], []
    for name, key in browser.SELECTED.items():
        pin = browser.digest(key.encode())
        source = "https://example.org/" + key
        notices.append(dict(key=key, source=source, sha256=pin, supplemental=key in browser.MARKERS))
        components.append(dict(group="browser", name=name, evidence=pin, version="", issues=["open"],
                               origin=source, notices=[f"notices/{pin}.txt"]))
    monkeypatch.setattr(browser.opening.browser, "notice_files", lambda items: (notices, {}))
    report = dict(release="R10.49.22", components=components, kits=sources)
    monkeypatch.setattr(browser, "REPORT_SHA256", browser.digest(browser.encode(report)))

    libc = {"VERSION": "v", "COPYRIGHT": "c"}
    crt = {**dict.fromkeys(paths, "same"), "LICENSE.TXT": "license"}
    trees = dict(musl=libc, sdk_musl=libc, musl_fork=libc, crt=crt, crt_fork=crt, sdk_builtins=crt)
    raw = browser.encode(trees)
    (root / browser.TREES).write_bytes(raw)
    monkeypatch.setattr(browser.provenance, "TREES", browser.digest(raw))
    monkeypatch.setattr(browser.upstream, "PINS", {
        k: browser.digest(browser.upstream.sdk._encode(v)) for k, v in trees.items()})
    prior = dict(release="R10.49.17", files=files, runtime_tree_sha256="tree", sdk={}, pyodide={},
                 inventory_sha256=browser.digest(raw), student="earlier-page-do-not-copy",
                 notices_sha256={n["key"] + ".txt": n["sha256"] for n in notices if not n["supplemental"]},
                 **browser.upstream.compare(trees, paths))
    _save_prior(root, prior, monkeypatch)
    return kits, report


def _save_prior(root, prior, monkeypatch):
    data = browser.encode(prior)
    (root / "browser/source-review.json").write_bytes(data)
    monkeypatch.setattr(browser, "SOURCE_SHA256", browser.digest(data))


def test_current_evidence_preserves_scope_and_empty_versions(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    kits, report = _build(root, monkeypatch)
    before = browser.encode(report)
    rows, files = browser.collect(root, kits, report)
    assert before == browser.encode(report)
    assert len(rows) == 6 and len(files) == 7
    assert files.keys() == {path for row in rows for path in row["files"]}
    assert all(key.isascii() and key.startswith("browser/") for key in files)
    assert all(b"earlier-page-do-not-copy" not in raw and b"<script" not in raw for raw in files.values())
    for row in rows:
        key = browser.SELECTED[row["name"]]
        item = json.loads(files[row["files"][0]])
        assert row["version"] == "" and row["review_required"] is True
        assert item["independent_binary_versions_confirmed"] is False
        assert item["kits"] == report["kits"] and item["notice"]["sha256"] == row["evidence"]
        assert row["summary"] and row["remaining"]
        if key in browser.MARKERS:
            assert item["notice"]["supplemental"] and item["wasm_marker"] == browser.MARKERS[key]
        assert (browser.TREES in row["files"]) == (key in {"compiler-rt", "musl"})
    assert (rows, files) == browser.collect(root, kits, report)


@pytest.mark.parametrize("missing", [*browser.MARKERS.values(), "lib/builtins/function01.c"])
def test_matching_wasm_digest_alone_does_not_replace_markers(tmp_path, monkeypatch, missing):
    root = tmp_path.resolve()
    kits, report = _build(root, monkeypatch, missing)
    with pytest.raises(ValueError, match="WASM"):
        browser.collect(root, kits, report)


@pytest.mark.parametrize("change", ["standard", "google", "report", "browser/source-review.json", browser.TREES])
def test_every_source_is_pinned(tmp_path, monkeypatch, change):
    root = tmp_path.resolve()
    kits, report = _build(root, monkeypatch)
    if change in kits:
        kits[change] += b"other"
    elif change == "report":
        report["release"] = "R10.49.21"
    else:
        (root / change).write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        browser.collect(root, kits, report)


@pytest.mark.parametrize("change", ["version", "evidence", "origin", "tree", "comparison", "duplicate"])
def test_reject_changed_claims_even_after_repin(tmp_path, monkeypatch, change):
    root = tmp_path.resolve()
    kits, report = _build(root, monkeypatch)
    if change in {"tree", "comparison"}:
        prior = json.loads((root / "browser/source-review.json").read_bytes())
        if change == "tree":
            prior["runtime_tree_sha256"] = "unrelated"
        else:
            prior["musl"]["base"]["matching"] += 1
        _save_prior(root, prior, monkeypatch)
    elif change == "duplicate":
        report["components"][1] = report["components"][0].copy()
    else:
        report["components"][0][change] = "incorrect"
    monkeypatch.setattr(browser, "REPORT_SHA256", browser.digest(browser.encode(report)))
    with pytest.raises(ValueError):
        browser.collect(root, kits, report)
