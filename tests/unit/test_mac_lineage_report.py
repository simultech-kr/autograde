"""Offline tests of the nine-item, installation-bound review export."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_lineage_report as report
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac trial")
tool = report.tool
URL = "https://registry.npmjs.org/example/-/example.tgz"
REF = dict(url=URL, sha256="5"*64, name='example <script> & "value"')


@pytest.fixture(params=["10.46.1", "10.47.0", "10.48.0", "10.48.1", "10.49.0", "10.49.2"])
def setup(tmp_path, monkeypatch, request):
    release = request.param
    work = tmp_path.resolve()
    root = work / "installed"
    folder = work / "supplement"
    target = work / "report"
    lab = root / report.classroom.lab.LAB
    lab.parent.mkdir(parents=True)
    lab.write_bytes(b"lab")
    rows, items = [None]*261, []
    extra = dict(entries=[], unlinked=[], files={})
    hashes = {}
    for number, name in {**report.VERSIONS, **report.NOTICES}.items():
        version = number in report.VERSIONS
        reason = "version_unknown" if version else ("declaration_only" if number in (239, 253) else "notice_missing")
        row = dict(name=name, source=f"relative/file/{number}", version="" if version else "0.0.1", license="MIT",
                   evidence=dict(note="<script>example</script>", sources=[REF], scope="unlinked"))
        rows[number-1] = row
        items.append(dict(catalog_row=number, name=name, component=f"ref-{number}",
                          source=row["source"], reasons=[reason]))
        if not version:
            extra["unlinked"].append(dict(name=name, catalog_row=number, version="0.0.1", review_required=True))
            base = root / tool.versions.ROOT / ("node_modules" if number == 65 else "node_modules/next/dist/compiled")
            directory = base / ("@next/font/dist/fontkit" if number == 253 else name)
            directory.mkdir(parents=True)
            (directory / "sample").write_bytes(name.encode())
            hashes[name] = {"sample": tool.digest(name.encode())}
    monkeypatch.setattr(report, "FILES", hashes)
    data = dict(release=release, components=rows, supplement=dict(notice_references=extra, catalog_sha256="1"*64))
    catalog = json.dumps(data).encode()
    review = dict(release=release, items=items, catalog_sha256=tool.digest(catalog))
    stats = dict(release=release, review_items=9, components=428, unknown_versions=4,
                 production_approved=False, license_review_complete=False, catalog_sha256=review["catalog_sha256"],
                 sbom_sha256="2"*64, original_sbom_sha256="3"*64)
    docs = {tool.CATALOG: catalog, f"Autograde-review-{release}-supplement.json": json.dumps(review).encode(),
            "START.html": b"verified page"}
    tool.deliver(docs, root, folder, False)
    monkeypatch.setattr(tool, "build", lambda installed: (docs, stats))

    def classroom(content):
        if content != b"lab":
            raise ValueError
        return {key: dict(summary=f"{key} evidence", references=[REF]) for key in report.VERSIONS.values()}

    def babel(web, source):
        assert web == root / tool.versions.ROOT and source == data
        return dict(summary="Babel inputs", direct_dependencies=[dict(REF, version="1.2.3")], references=[REF])

    monkeypatch.setattr(report.classroom, "inspect_lab", classroom)
    monkeypatch.setattr(report.babel, "inspect_babel", babel)
    return root, folder, target, stats, docs


def test_printable_report_is_stable_scoped_and_inert(setup):
    root, folder, target, stats, _ = setup
    before = {p: p.read_bytes() for base in (root, folder) for p in base.rglob("*") if p.is_file()}
    pins = report.build(root, folder, target)
    assert pins == report.build(root, folder, target.with_name("again"))
    assert pins == {p.name: tool.digest(p.read_bytes()) for p in target.iterdir()}
    assert before == {p: p.read_bytes() for base in (root, folder) for p in base.rglob("*") if p.is_file()}
    assert set(pins) == {"evidence.json", "START.html"}
    page = (target / "START.html").read_text()
    data = json.loads((target / "evidence.json").read_bytes())
    assert data["release"] == stats["release"] and page.count("Mac " + stats["release"]) == 3
    assert str(root) not in page and str(root) not in str(data)
    assert pins["evidence.json"] in page and 'href="evidence.json" download' in page
    assert page.count("<article") == page.count("<details>") == len(data["items"]) == 9
    assert len({item["catalog_row"] for item in data["items"]}) == 9
    assert sum(item["version"] is None for item in data["items"]) == 4
    assert data["notice_reviews"] == 5 and all(item["review_required"] for item in data["items"])
    assert data["production_approved"] is data["license_review_complete"] is False
    assert "default-src 'none'" in page and "<script" not in page and "&lt;script&gt;" in page
    style, = re.findall("<style>(.*?)</style>", page, re.S)
    assert "style-src 'sha256-" + b64encode(sha256(style.encode()).digest()).decode() + "'" in page
    assert "@media print" in style and "prefers-color-scheme:dark" in style
    assert 'rel="noopener noreferrer"' in page and URL in page and "1.2.3" in page


@pytest.mark.parametrize("issue", ["release", "mismatched", "approved", "count", "missing", "duplicate", "bad-supplement",
                                   "wrong-lab", "other-files", "changed", "linked", "existing", "inside-root",
                                   "inside-supplement", "linked-output"])
def test_rejection_creates_no_partial_or_overwritten_files(setup, issue):
    root, folder, target, stats, docs = setup
    module = root / tool.versions.ROOT / "node_modules/client-only"
    if issue == "release":
        stats["release"] = "10.46.0"
    if issue == "approved":
        stats["production_approved"] = True
    if issue == "count":
        stats["review_items"] = 8
    if issue in {"missing", "duplicate", "mismatched"}:
        filename = f"Autograde-review-{stats['release']}-supplement.json"
        review = json.loads(docs[filename])
        if issue == "mismatched":
            review["release"] = "10.48.0" if stats["release"] == "10.48.1" else "10.48.1"
        else:
            review["items"].pop()
        if issue == "duplicate":
            review["items"].append(review["items"][0])
        docs[filename] = json.dumps(review).encode()
        (folder / filename).write_bytes(docs[filename])
    if issue == "bad-supplement":
        (folder / "START.html").write_bytes(b"changed")
    if issue == "wrong-lab":
        (root / report.classroom.lab.LAB).write_bytes(b"unexpected")
    if issue == "other-files":
        (module / "extra.js").write_bytes(b"other")
    if issue == "changed":
        (module / "sample").write_bytes(b"other")
    if issue == "linked":
        (module / "sample").unlink()
        (module / "sample").symlink_to(root / report.classroom.lab.LAB)
    if issue == "existing":
        target.write_bytes(b"original")
    if issue == "inside-root":
        target = root / "report"
    if issue == "inside-supplement":
        target = folder / "report"
    if issue == "linked-output":
        target.symlink_to(root)
    with pytest.raises(ValueError):
        report.build(root, folder, target)
    if issue == "existing":
        assert target.read_bytes() == b"original"
    elif issue == "linked-output":
        assert target.is_symlink() and not (root / "evidence.json").exists()
    else:
        assert not target.exists()


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://registry.npmjs.org@other.example/p",
                                 "https://example.org/", "https://registry.npmjs.org/\nnext", "file:///etc"])
def test_only_reviewed_https_hosts(url):
    with pytest.raises(ValueError):
        report._link(dict(REF, url=url))
