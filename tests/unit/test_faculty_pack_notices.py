"""Fresh browser evidence must refer to the three current screens only."""
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import faculty_pack_notices as pack
finally:
    sys.path.pop(0)


def _zip(files):
    return pack.portal.notice_bundle(files)


def _page(marker, runtime):
    block = json.dumps(runtime, ensure_ascii=False)
    return f'<script type="application/json" id="{marker}">{block}</script>'.encode()


@pytest.fixture
def pages(monkeypatch):
    # Small substitute binaries and stock texts. Keep the real strict JSON
    # reader, supplementary notices, worker/asset digests and archive writers.
    portal = pack.portal
    records = portal.BROWSER["NOTICES"]
    texts = [dict(title=title, text=key + "\n", url=f"https://example.invalid/{key}")
             for key, title, _, _ in records]
    monkeypatch.setitem(portal.BROWSER, "NOTICES", [
        (key, title, path, portal.digest(text["text"].encode()))
        for (key, title, path, _), text in zip(records, texts, strict=True)])
    notices = texts + portal.NOTICES["extra_notices"]()
    monkeypatch.setattr(portal, "FULL_DIGEST", portal.canonical(notices))
    monkeypatch.setitem(portal.NOTICES, "verify_runtime", lambda data: None)
    monkeypatch.setattr(pack.browser.lineage.lab, "_embedded", lambda data: "synthetic")
    runtime = dict(worker="worker", bridge="bridge", notices=notices, lessons=["PRIVATE-lesson"],
                   assets={name: "YQ==" for name in ("pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip")})
    files = {
        pack.PRACTICE: (b'<button id="notices">' + _page("runtime", runtime)
                        + b'<script>get("notices").onclick = credits;</script>'),
        pack.EDITOR: _page("runtime", dict(runtime, answers=["PRIVATE-solution"])),
        pack.STUDENT: _zip({pack.LAB: _page("data", runtime)}),
        pack.INSTRUCTOR: _zip({"answer.py": b"PRIVATE-answer"}),
        "Browser-Notices.zip": b"PRIVATE-historical-notice",
    }
    for key in pack.PINS:
        monkeypatch.setitem(pack.PINS, key, portal.digest(files[key]))
    return files


def test_guided_inventory_paths_match_professor_archive(pages, monkeypatch):
    with pytest.raises(ValueError, match='배점'):
        pack.review(pages, guided=True)
    monkeypatch.setattr(pack, 'POINTS_EDITOR', pack.portal.digest(pages[pack.EDITOR]))
    with ZipFile(BytesIO(pack.review(pages, review_points=True, guided=True))) as z:
        report = json.loads(z.read('inventory.json'))
    assert report['release'] == 'R10.49.28.1'
    assert report['distribution'] == 'Autograde-Python-Professor-R10.49.28.1.zip'
    assert [p['location'] for p in report['pages']] == [
        'lab/practice.html', 'lab/MAKE-LESSON.html', f'lab/{pack.STUDENT}!/{pack.LAB}']
    assert [a['location'] for a in report['archives']] == [f'lab/{pack.STUDENT}', f'lab/{pack.INSTRUCTOR}']
    assert report['pages'][0]['page_sha256'] == pack.portal.digest(pages[pack.PRACTICE])
    assert report['production_approved'] is False


def test_zip_bound_to_exact_three_pages_without_answer_or_old_inventory(pages):
    result = pack.review(pages)
    del pages["Browser-Notices.zip"]
    assert result == pack.review(dict(reversed(list(pages.items()))))
    with ZipFile(BytesIO(result)) as z:
        report = json.loads(z.read("inventory.json"))
        assert report["schema"] == "autograde.faculty-browser-evidence.v1"
        assert report["release"] == "R10.49.25"
        assert report["distribution"] == "Autograde-Python-Faculty-R10.49.25.zip"
        assert not any(b"PRIVATE-" in z.read(name) for name in z.namelist())
        assert len(z.namelist()) == 15 and len(report["notices"]) == 14
        assert len(report["components"]) == 5 and report["runtime_match"]
        assert not report["upstream"]["fetched"]
        for entry in report["notices"]:
            assert pack.portal.digest(z.read(entry["path"])) == entry["sha256"]
        with ZipFile(BytesIO(pages[pack.STUDENT])) as student:
            lab = student.read(pack.LAB)
        expected = {pack.PRACTICE: pages[pack.PRACTICE], pack.EDITOR: pages[pack.EDITOR],
                    f"{pack.STUDENT}!/{pack.LAB}": lab}
        assert {page["location"]: page["page_sha256"] for page in report["pages"]} == {
            name: pack.portal.digest(data) for name, data in expected.items()}
        assert all(page["notices"] == 14 and page["notices_sha256"] == report["notices_sha256"]
                   for page in report["pages"])
        assert [(item["role"], item["runtime"]) for item in report["archives"]] == [
            ("student", True), ("instructor", False)]
        assert all(item["sha256"] == pack.portal.digest(pages[item["location"]]) for item in report["archives"])
        assert report["status"] == "pending"
        for flag in ("publisher_verified", "production_approved", "license_review_complete",
                     "full_sbom", "independent_binary_versions_confirmed"):
            assert report[flag] is False
    pages[pack.PRACTICE] += b"another UI"
    assert result != pack.review(pages)


@pytest.mark.parametrize("key", list(pack.PINS))
@pytest.mark.parametrize("change", ["remove", "modify"])
def test_changed_pinned_inputs_rejected_before_reading_zip(pages, key, change, monkeypatch):
    if change == "remove":
        del pages[key]
    else:
        pages[key] += b"corrupt"
    monkeypatch.setattr(pack, "_student", lambda _: pytest.fail("read unverified input"))
    with pytest.raises(ValueError, match="검토한 파일"):
        pack.review(pages)


@pytest.mark.parametrize("bad", [b"broken", _zip({"other.html": b"wrong"}),
                                 _zip({pack.LAB: b"x", "solution.py": b"answer"})])
def test_unexpected_members_are_rejected_even_if_pins_change(pages, monkeypatch, bad):
    pages[pack.STUDENT] = bad
    monkeypatch.setitem(pack.PINS, pack.STUDENT, pack.portal.digest(bad))
    with pytest.raises(ValueError, match="학생 연습 ZIP"):
        pack.review(pages)


@pytest.mark.parametrize("key", [pack.PRACTICE, pack.EDITOR, pack.STUDENT])
@pytest.mark.parametrize("change", ["notice", "runtime", "duplicate", "extra"])
def test_reinspect_each_runtime_when_inputs_rebuilt(pages, key, change, monkeypatch):
    if key == pack.STUDENT:
        with ZipFile(BytesIO(pages[key])) as z:
            data = z.read(pack.LAB)
    else:
        data = pages[key]
    if change == "notice":
        data = data.replace(b"pyodide\\n", b"edited\\n")
    elif change == "runtime":
        data = data.replace(b'"bridge": "bridge"', b'"bridge": "other"')
    elif change == "duplicate":
        data = data.replace(b'"worker":', b'"worker":"duplicate","worker":')
    else:
        data += b'<SCRIPT type="application/json" id="runtime">{}</SCRIPT>'
    pages[key] = _zip({pack.LAB: data}) if key == pack.STUDENT else data
    if key in pack.PINS:
        monkeypatch.setitem(pack.PINS, key, pack.portal.digest(pages[key]))
    with pytest.raises(ValueError):
        pack.review(pages)
