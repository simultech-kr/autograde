"""Compare supplier summaries to the two pinned portal archives, without installing."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.portal_components import readiness_inventory as report


@pytest.fixture(scope="module")
def installers():
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    folder = Path(media or Path(__file__).resolve().parents[3] / "output")
    source = folder / "Autograde-Portal-Review-e0d6c0c18db4/candidate/portal"
    if not media and not source.is_dir():
        pytest.skip("Provide both reviewed portal ZIPs for the inventory comparison.")
    return {e: (source / f"Autograde-Portal-{e}.zip").read_bytes() for e in ("standard", "google")}


@pytest.fixture(scope="module")
def inventories(installers):
    return {e: report.inventory(raw, e) for e, raw in installers.items()}


def test_unsupported_edition_and_unpinned_input_rejected_before_parsing(monkeypatch):
    monkeypatch.setattr(report, "verified_server", lambda *args: pytest.fail("untrusted ZIP opened"))
    for data, edition in [(b"not a ZIP", "standard"), (b"", "google"), (b"", "other"), (None, "google")]:
        with pytest.raises(ValueError):
            report.inventory(data, edition)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_inventory_is_reproducible_and_bound_to_exact_edition(installers, inventories, edition):
    raw = installers[edition]
    current = inventories[edition]
    assert current == json.loads(json.dumps(report.inventory(raw, edition)))
    assert current["zip_sha256"] == sha256(raw).hexdigest()
    with ZipFile(BytesIO(raw)) as z:
        assert current["server_sha256"] == sha256(z.read(edition + ".tar.gz")).hexdigest()
    assert current["source_commit"] == "e0d6c0c18db4c14b065286a0d9cf7e67683846bb"
    assert all(current[k] is False for k in ("full_sbom", "license_review_complete", "redistribution_approved",
                                              "production_approved"))
    with pytest.raises(ValueError):
        report.inventory(raw, "google" if edition == "standard" else "standard")
    with pytest.raises(ValueError):
        report.inventory(raw[:-1], edition)


def test_exact_marker_and_optional_dependency_scope(inventories):
    selected = {}
    for ed, count in (("standard", 12), ("google", 20)):
        python = inventories[ed]["python"]
        rows = python["requirements"]
        assert python["target"] == "CPython 3.12"
        assert len(rows) == count + 2 and python["applicable_count"] == count
        assert sum(r["hash_count"] for r in rows) == (183 if ed == "standard" else 353)
        assert {(r["name"], r["version"]) for r in rows if not r["applicable"]} == {
            ("pycparser", "3.11"), ("typing-extensions", "4.16.0")
        }
        selected[ed] = {r["name"]: r["version"] for r in rows if r["applicable"]}
        assert len(selected[ed]) == count and selected[ed]["pycparser"] == "3.12"
    assert selected["standard"].items() < selected["google"].items()
    assert selected["google"].keys() - selected["standard"].keys() == {
        "certifi", "charset-normalizer", "google-auth", "idna", "pyasn1", "pyasn1-modules", "requests", "urllib3"
    }


def test_unreviewed_marker_is_not_silently_excluded():
    with pytest.raises(ValueError):
        report._python(b"extra==1 ; sys_platform == 'linux' \\\n    --hash=sha256:" + b"a" * 64)


def test_shared_web_lock_distinguishes_dev_optional_and_bundled_patch(inventories):
    standard, google = inventories["standard"], inventories["google"]
    assert all(standard[key] == google[key] for key in ("wheel", "web", "lab", "vendor"))
    rows = standard["web"]["packages"]
    assert len(rows) == len({r["path"] for r in rows}) == 98
    assert sum(r["dev"] for r in rows) == 44
    assert sum(r["optional"] for r in rows) == 39
    assert sum(r["direct"] for r in rows) == 9
    assert sum(r["name"] == "undici-types" for r in rows) == 2
    swc = [r for r in rows if r["name"].startswith("@next/swc-")]
    assert len(swc) == 8 and all(r["optional"] and r["cpu"] and r["os"] and r["version"] == "16.4.6" for r in swc)
    vendor = standard["vendor"]
    assert vendor["scope"] == "node_modules/next/dist/compiled/semver"
    assert vendor["original"] == "semver@7.3.2" and vendor["replacement"] == "semver@7.8.6"
    assert vendor["license_declaration"] == "ISC"
    assert any(r["path"] == "node_modules/semver" and r["optional"] for r in rows)


def test_notice_references_resolve_to_embedded_bytes(installers, inventories):
    data = inventories["standard"]
    files = report.verified_server(BytesIO(installers["standard"]), "standard", data["server_sha256"])
    assert data["vendor"]["files_sha256"]["LICENSE"] == sha256(files[data["vendor"]["notice_path"]]).hexdigest()
    with ZipFile(BytesIO(files[data["lab"]["path"]])) as lab:
        page = lab.read(report.PAGE)
    assert data["lab"]["page_sha256"] == sha256(page).hexdigest()
    start = b'<script type="application/json" id="data">'
    primary = json.loads(page.split(start, 1)[1].split(b"</script>", 1)[0])["notices"]
    with ZipFile(BytesIO(files[data["wheel"]["path"]])) as wheel:
        extra = json.loads(wheel.read(report.SUPPLEMENT))
    summaries = data["lab"]["notices"]
    assert len(primary) == 9 and len(extra) == 5 and len(summaries) == 14
    for group, origin, refs in [(primary, report.LAB, summaries[:9]), (extra, report.WHEEL, summaries[9:])]:
        for i, (notice, ref) in enumerate(zip(group, refs, strict=True)):
            assert "text" not in ref and ref["text_sha256"] == sha256(notice["text"].encode()).hexdigest()
            assert ref["source"].startswith(origin + "!/") and ref["index"] == i
            assert ref["title"] == notice["title"] and ref["url"] == notice["url"]
