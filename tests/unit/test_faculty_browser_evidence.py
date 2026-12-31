"""The presenter exports one bounded inventory, never the full teaching pages."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import faculty_browser_evidence as faculty
finally:
    sys.path.pop(0)


def _page(marker, data):
    return (f'<script type="application/json" id="{marker}">'.encode()
            + json.dumps(data, ensure_ascii=False).encode()
            + b"</script><script>never_execute()</script>")


@pytest.fixture
def sample(monkeypatch):
    # Small stand-ins for the nine stock texts and npm assets. Keep the
    # real JSON reader, canonical list check, supplementary notices and ZIP.
    portal = faculty.portal
    originals = [dict(title=title, text=key + "\n", url="https://example.invalid/" + key)
                 for key, title, _, _ in portal.BROWSER["NOTICES"]]
    records = [(key, title, path, sha256(item["text"].encode()).hexdigest())
               for (key, title, path, _), item in zip(portal.BROWSER["NOTICES"], originals, strict=True)]
    monkeypatch.setitem(portal.BROWSER, "NOTICES", records)
    notices = originals + portal.NOTICES["extra_notices"]()
    monkeypatch.setattr(portal, "FULL_DIGEST", portal.canonical(notices))
    monkeypatch.setitem(portal.NOTICES, "verify_runtime", lambda data: None)
    monkeypatch.setattr(faculty.lineage.lab, "_embedded", lambda data: "test-tree")
    return dict(notices=notices, worker="worker", bridge="bridge",
                assets={key: "YQ==" for key in ("pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip")})


def _pages(sample):
    return {"practice.html": _page("data", dict(sample, lessons=["private-student-answer"])),
            "MAKE-LESSON.html": _page("runtime", dict(sample, studentShell=["private-solution"])),
            "unrelated.txt": b"private-record"}


def test_single_editor_notice_bundle_identifies_only_its_real_contents(sample):
    html = _pages(sample)["MAKE-LESSON.html"]
    raw = faculty.studio_evidence(html)
    with ZipFile(BytesIO(raw)) as archive:
        report = json.loads(archive.read("inventory.json"))
        assert len(archive.namelist()) == 15
        assert not any(b"private-" in archive.read(name) for name in archive.namelist())
        assert report["distribution"] == "Autograde-Python-Studio.zip"
        assert len(report["pages"]) == 1
        assert report["pages"][0]["location"] == "MAKE-LESSON.html"
        assert report["pages"][0]["page_sha256"] == sha256(html).hexdigest()
        assert not report["production_approved"]
    with pytest.raises(ValueError):
        faculty.studio_evidence(_pages(sample)["practice.html"])


def test_exact_deterministic_zip_uses_both_page_hashes_and_excludes_lessons(sample):
    pages = _pages(sample)
    raw = faculty.evidence(pages)
    assert raw == faculty.evidence(dict(reversed(list(pages.items()))))
    with ZipFile(BytesIO(raw)) as archive:
        report = json.loads(archive.read("inventory.json"))
        names = archive.namelist()
        assert len(names) == len(set(names)) == 15
        assert all(b"private-" not in archive.read(name) for name in names)
        assert len(report["notices"]) == 14
        for item, original in zip(report["notices"], sample["notices"], strict=True):
            assert item["path"] == f'notices/{item["key"]}.txt'
            text = archive.read(item["path"])
            assert text == original["text"].encode() and sha256(text).hexdigest() == item["sha256"]
    assert report["distribution"] == "Autograde-Python-Portable-R10.49.21-r2.zip"
    assert {row["location"]: row["page_sha256"] for row in report["pages"]} == {
        name: sha256(pages[name]).hexdigest() for name in ("practice.html", "MAKE-LESSON.html")}
    assert len(report["components"]) == len(report["upstream"]["files"]) == 5
    assert not report["upstream"]["fetched"] and not report["production_approved"]
    assert not report["publisher_verified"] and not report["license_review_complete"]
    assert len(report["source_references"]) == 6
    assert all(not record["version_confirmed"] for record in report["source_references"].values())


@pytest.mark.parametrize("name,marker", faculty.PAGES)
@pytest.mark.parametrize("fault", ("missing", "copy", "extra", "duplicate-key", "nine", "edited", "other-runtime"))
def test_each_page_requires_a_single_matching_runtime_and_all_notices(sample, name, marker, fault):
    pages = _pages(sample)
    if fault == "missing":
        del pages[name]
    elif fault == "copy":
        pages[name] *= 2
    elif fault == "extra":
        pages[name] += b"<SCRIPT ID='other' TYPE='application/json'>{}</SCRIPT>"
    elif fault == "duplicate-key":
        pages[name] = pages[name].replace(b'"worker":', b'"worker":"extra", "worker":')
    elif fault == "nine":
        pages[name] = _page(marker, dict(sample, notices=sample["notices"][:9]))
    elif fault == "edited":
        pages[name] = pages[name].replace(b"pyodide\\n", b"modified\\n")
    elif fault == "other-runtime":
        pages[name] = _page(marker, dict(sample, bridge="other"))
    with pytest.raises(ValueError):
        faculty.evidence(pages)


@pytest.mark.parametrize("release", ["R10.49.22", "R10.49.22-r2"])
def test_release_matches_the_portable_filename_and_rejects_arbitrary_labels(sample, release):
    with ZipFile(BytesIO(faculty.evidence(_pages(sample), release=release))) as bundle:
        report = json.loads(bundle.read("inventory.json"))
        assert report["distribution"] == f"Autograde-Python-Portable-{release}.zip"
        assert report["release"] == release
    with pytest.raises(ValueError, match="버전"):
        faculty.evidence(_pages(sample), release="R10.49.99")


def test_unreviewed_runtime_is_rejected_without_test_stubs():
    with pytest.raises(ValueError, match="버전"):
        faculty.evidence(_pages(dict(notices=[], version="unknown")))
