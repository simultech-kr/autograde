"""Offline evidence kit. The four-archive tests use the pinned local delivery if available."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from scripts import build_coaching_review as review


def test_baseline_covers_all_expected_source_differences():
    src = review.source
    raw = (review.HERE / src.COACHING.baseline).read_bytes()
    assert sha256(raw).hexdigest() == src.COACHING.baseline_sha256
    data = json.loads(raw)
    assert data["source_commit"] == src.BASE
    assert src.COACHING.manifest_size == 416
    assert src.COACHING.version == review.SPEC.version
    assert {k: v[1] for k, v in src.COACHING.archives.items()} == review.SPEC.kits
    changes = data["different_git_blobs"]
    assert len(changes) == 176 and list(changes.values()).count(None) == 38
    assert "web/src/features/student/publicOutput.ts" in changes
    assert not any(k.startswith("release/") for k in changes)
    assert review.inventory.semver.STANDALONE_KITS[review.RELEASE] == review.SPEC.kits


def _targets():
    return [dict(name="duplicate", group="npm", finding="원문", remaining="확인 필요",
                 evidence=str(i), targets=["standard/macos-arm64"]) for i in range(36)]


def _package(items):
    return {"index.json": review.encode(dict(release=review.RELEASE, items=items, **review.FLAGS))}


def test_distinguish_similarly_named_components_by_hash():
    rows = _targets()
    graph = review._evidence({}, rows, {"web": _package(rows)})
    assert len(graph) == 36
    assert all(item["links"] == [dict(path="web/index.json", label="근거 목록")] for item in graph.values())


@pytest.mark.parametrize("case", ["fewer", "duplicate", "wrong target", "missing text", "missing link", "approved"])
def test_incomplete_or_misleading_evidence_never_replaces_a_pending_row(case):
    rows = _targets()
    altered = [dict(row) for row in rows]
    if case == "fewer":
        altered.pop()
    if case == "duplicate":
        altered[-1] = altered[0]
    if case == "wrong target":
        altered[-1]["targets"] = ["google/ubuntu-amd64"]
    if case == "missing text":
        altered[-1]["finding"] = ""
    if case == "missing link":
        altered[-1]["page"] = "lost.html#top"
    payload = _package(altered)
    if case == "approved":
        payload["index.json"] = payload["index.json"].replace(b'"production_approved": false', b'"production_approved": true')
    with pytest.raises(ValueError):
        review._evidence({}, rows, {"web":payload})


def test_requests_never_disclose_unrelated_payloads():
    rows = [dict(name=n, origin="node_modules/" + n, evidence="7" * 64, group="npm", version="0.1",
                 notes="STUDENT-SECRET", notices=[]) for n in [*review.QUESTIONS, "client-only"]]
    extra = [dict(name="server", group="server", notices=[]), dict(name="covered", group="npm", notices=["a"])]
    generated = review._requests(rows + extra)
    assert len(generated) == 4 and rows[0]["request"] == rows[-1]["request"]
    assert not any("request" in row for row in extra)
    assert all(b"STUDENT-SECRET" not in data for data in generated.values())
    with pytest.raises(ValueError):
        review._requests(rows[:-1])


@pytest.fixture(scope="module")
def inspected():
    out = review.HERE.parent.parent / "output"
    roots = (out / review.launch.CLASSROOM, out / "Autograde-Python-Distribution-Review-R10.49.29",
             out / "Autograde-Python-R10.49.19/operations/offline", out / "Autograde-Python-R10.49.17-review-v2")
    if not all(folder.is_dir() for folder in (*roots, out / "Autograde-Python-R10.49.17-supplement")):
        pytest.skip("Local evidence inputs not present")
    return review.collect(*roots)


def test_inventory_matches_scopes_and_notices(inspected):
    files = inspected
    board = json.loads(files["review.json"])
    with ZipFile(BytesIO(files["requests.zip"])) as archive:
        assert len(archive.namelist()) == 4
        for name in archive.namelist():
            assert archive.read(name) == files["requests/" + name]
    assert len(board["rows"]) == 261
    assert len([k for k in files if k.startswith("notices/")]) == 199
    assert review.checksums({k: v for k,v in files.items() if k != "SHA256SUMS"}) == files["SHA256SUMS"]
    assert all(board[k] is False for k in review.FLAGS)
    assert board["report_sha256"] == sha256(files["report.json"]).hexdigest()
    assert len(json.loads(files["software.cdx.json"])["components"]) == 261
    assert not any(key.endswith((".patch", ".whl", ".tar.gz")) for key in files)
    assert [r["name"] for r in board["rows"] if r["group"] == "server"] == ["school-autograde"]
    assert len(board["environments"]) == 4
    for env, details in board["environments"].items():
        use = [r for r in board["rows"] if r["code"] in details["reference_components"]]
        pending = [r for r in use if r["issues"]]
        assert len(use) == (249 if env.startswith("google/") else 241)
        assert len(pending) == 32 and all(r["finding"] and r["remaining"] for r in pending)
        assert sum(not r["version"] for r in pending) == 8
        assert sum("request" in r for r in pending) == 5
        assert Counter(r["use"] for r in use)["replaced"] == 1
        assert all(env in r["targets"] for r in use)
        archive = files[f"inventory/{env}.zip"]
        with ZipFile(BytesIO(archive)) as kit:
            assert json.loads(kit.read("report.json"))["release"] == review.RELEASE + "-" + env.split("/")[0]


def test_embedded_page_is_offline_and_links_resolve(inspected):
    files = inspected
    html = files["START.html"].decode()
    assert "default-src 'none'" in html and "@REPORT_JSON@" not in html
    assert json.loads(re.search(r'id="payload">(.*?)</script>', html, re.S)[1]) == json.loads(files["review.json"])
    assert "innerHTML" not in html and "fetch(" not in html
    for row in json.loads(files["review.json"])["rows"]:
        assert all(path in files for path in row["notices"])
        for link in row.get("links", []):
            path, _, tag = link["path"].partition("#")
            assert path in files
            if tag:
                assert re.search(r'''id=["']''' + re.escape(tag) + r'''["']''', files[path].decode())


def test_refuse_corrupted_delivery_before_scanning_dependencies(tmp_path):
    root = tmp_path.resolve()
    (root / review.SPEC.archive).write_bytes(b"other institution")
    with pytest.raises(ValueError):
        review.collect(root, root, root, root)
