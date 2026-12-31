"""The old notice inventory remains valid only for the same reviewed pages."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import cohort_notice_index as index
finally:
    sys.path.pop(0)


def digest(data):
    return sha256(data).hexdigest()


def pin_base(pages, monkeypatch):
    entries = {name: pages[name] for name in index.UNCHANGED}
    entries.update({index.kit.START: b"previous start", index.kit.README: b"previous guide"})
    monkeypatch.setattr(index, "_BASE_REPLACED", {
        name: digest(entries[name]) for name in (index.kit.START, index.kit.README)})
    monkeypatch.setattr(index, "_BASE_MANIFEST_SHA256", digest(index.kit._manifest(entries)))


def packet(pages, monkeypatch):
    contents = {**pages, index.kit.SUMS: index.kit._manifest(pages)}
    raw = index.kit.packet(contents)
    monkeypatch.setattr(index.hub, "PORTABLE_SHA", digest(raw))
    return raw


@pytest.fixture
def pages(monkeypatch):
    # Keep both HTML parsers, their shared-runtime checks, and the original
    # notice generator. Substitute only the stock binaries and upstream texts.
    portal = index.browser.portal
    base = [dict(title=title, text=key + "\n", url=f"https://example.invalid/{key}")
            for key, title, _, _ in portal.BROWSER["NOTICES"]]
    monkeypatch.setitem(portal.BROWSER, "NOTICES", [
        (key, title, path, digest(record["text"].encode()))
        for (key, title, path, _), record in zip(portal.BROWSER["NOTICES"], base, strict=True)])
    notices = base + portal.NOTICES["extra_notices"]()
    monkeypatch.setattr(portal, "FULL_DIGEST", portal.canonical(notices))
    monkeypatch.setitem(portal.NOTICES, "verify_runtime", lambda data: None)
    monkeypatch.setattr(index.browser.lineage.lab, "_embedded", lambda data: "synthetic")
    data = dict(notices=notices, worker="worker", bridge="bridge", answers=["private-data"],
                assets={key: "YQ==" for key in ("pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip")})
    result = {name: b"private-data" for name in (*index.UNCHANGED, index.kit.START, index.kit.README)}
    for name, marker in index.browser.PAGES:
        result[name] = (f'<script type="application/json" id="{marker}">' +
                        json.dumps(data, ensure_ascii=False) + "</script>").encode()
    result[index.NOTICES] = index.browser.evidence(result, release=index.BASE_RELEASE)
    result[index.kit.GUIDE] = b"private screenshots"
    monkeypatch.setattr(index.kit, "FEEDBACK", digest(result[index.kit.GUIDE]))
    pin_base(result, monkeypatch)
    return result


def test_index_binds_current_zip_to_the_exact_original_inventory(pages, monkeypatch):
    raw = packet(pages, monkeypatch)
    data = index.index_bytes(raw)
    assert data == index.index_bytes(raw) and b"private" not in data
    report = json.loads(data)
    assert report["schema"] == "autograde.cohort-notices.v1"
    assert report["distribution_sha256"] == digest(raw) and report["release"] == "R10.49.24"
    assert report["distribution"] == "Autograde-Python-Portable-R10.49.24.zip"
    basis = report["basis"]
    assert basis["release"] == "R10.49.22-r2" and basis["distribution_sha256"] == index.kit.BASE
    assert basis["archive_sha256"] == digest(pages["Browser-Notices.zip"])
    assert basis["manifest_sha256"] == index._BASE_MANIFEST_SHA256
    with ZipFile(BytesIO(pages[index.NOTICES])) as notices:
        assert basis["inventory_sha256"] == digest(notices.read("inventory.json"))
        assert len(report["notices"]) == 14
        for row in report["notices"]:
            assert digest(notices.read(row["path"])) == row["sha256"]
    assert len(report["components"]) == 5 and len(report["pages"]) == 2
    assert all(b["page_sha256"] == digest(pages[b["location"]]) for b in report["pages"])
    assert report["status"] == "pending"
    assert all(report[key] is False for key in (
        "publisher_verified", "license_review_complete", "production_approved",
        "independent_binary_versions_confirmed", "full_sbom"))


@pytest.mark.parametrize("data", [None, b"", b"not-a-zip", bytearray(b"wrong")])
def test_original_fingerprint_required_before_open(data, monkeypatch):
    monkeypatch.setattr(index, "_pages", lambda raw: pytest.fail("opened unreviewed data"))
    with pytest.raises(ValueError, match="R10.49.24"):
        index.index_bytes(data)


@pytest.mark.parametrize("name", [*index.UNCHANGED, index.kit.GUIDE])
def test_new_outer_hash_alone_cannot_authorize_a_changed_input(name, pages, monkeypatch):
    pages[name] += b"changed"
    with pytest.raises(ValueError, match="이전 판|피드백"):
        index.index_bytes(packet(pages, monkeypatch))


@pytest.mark.parametrize("file", ["inventory.json", "notices/blake2.txt"])
def test_inventory_or_notice_edit_rejected_even_with_new_manifests(file, pages, monkeypatch):
    with ZipFile(BytesIO(pages[index.NOTICES])) as archive:
        items = {name: archive.read(name) for name in archive.namelist()}
    items[file] += b" "
    pages[index.NOTICES] = index.browser.portal.notice_bundle(items)
    pin_base(pages, monkeypatch)
    with pytest.raises(ValueError, match="원문"):
        index.index_bytes(packet(pages, monkeypatch))


@pytest.mark.parametrize("name", ["practice.html", "MAKE-LESSON.html"])
def test_reinspects_each_runtime_despite_recomputed_manifests(name, pages, monkeypatch):
    pages[name] = pages[name].replace(b'"bridge": "bridge"', b'"bridge": "other"')
    pin_base(pages, monkeypatch)
    with pytest.raises(ValueError, match="서로 다릅니다"):
        index.index_bytes(packet(pages, monkeypatch))


def test_extra_content_rejected_even_when_listed(pages, monkeypatch):
    pages["not-reviewed.txt"] = b"private"
    with pytest.raises(ValueError, match="파일 구성"):
        index.index_bytes(packet(pages, monkeypatch))
