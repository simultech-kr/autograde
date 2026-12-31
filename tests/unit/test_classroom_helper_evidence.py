"""Tie supplementary material review to the installation kits, not an editable checklist."""
import json
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("The reviewed delivery reader uses POSIX", allow_module_level=True)

from scripts.classroom55 import helper_evidence as helpers


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def components():
    return json.loads((ROOT / "docs/testing/assets/classroom59/components.json").read_bytes())


@pytest.mark.parametrize("bad", ["release", "schema", "sums", "missing", "extra", "flag", "approval"])
def test_rejects_unsupported_inventory_before_opening_media(tmp_path, components, bad):
    if bad == "release":
        components["release"] = "R10.49.58"
    elif bad == "schema":
        components.pop("schema")
    elif bad == "sums":
        components["sums_sha256"] = "0" * 64
    elif bad == "missing":
        components["packages"].popitem()
    elif bad == "extra":
        components["packages"]["../outside.zip"] = {}
    elif bad == "flag":
        components["signed"] = 0
    else:
        components["production_approved"] = True
    with pytest.raises(ValueError, match="6종"):
        helpers.collect(tmp_path, components)


def test_rebuilt_seats_and_replaced_kit(tmp_path):
    media = tmp_path.resolve()
    folder = media / helpers.SEATS
    folder.mkdir()
    name = helpers.SEATS + ".zip"
    raw = helpers.site.files(release=59)[name]
    (folder / name).write_bytes(raw)
    content, record = helpers._seats(media)
    assert record["zip_sha256"] == helpers.kits.SEATS[59]
    assert record["pyz_sha256"] == helpers.kits.digest(content[helpers.CLI])
    assert len(record["files"]) == 12 and "ssl" in record["stdlib_imports"]
    assert helpers._page(content["START.html"]) == 1
    (folder / name).write_bytes(raw + b"changed")
    with pytest.raises(ValueError, match="지문"):
        helpers._seats(media)
    (folder / name).unlink()


@pytest.mark.parametrize("src", [
    b"import ssl, example_other",
    b"if False:\n    from example_other.helper import test",
    b"from .missing import test",
    b"from . import missing",
    b"from .. import missing",
])
def test_import_scope_must_remain_local_or_standard(src):
    with pytest.raises(ValueError):
        helpers._imports({"mock/entry.py": src})


def test_review_does_not_execute_modules():
    assert helpers._imports({"demo/code.py": b"from . import other\nimport os\nraise RuntimeError()",
                             "demo/other.py": b"import concurrent.futures"}) == {"os", "concurrent"}
    with pytest.raises(ValueError):
        helpers._imports({"demo/LICENSE": b"notice"})


@pytest.mark.parametrize("tag", [
    '<script src="library.js">',
    '<link rel="stylesheet" href="other.css"><script>',
    '<img src="logo"><script>',
    '<style>body{background:url(other)}</style><script>',
    '<script>import("script.js")',
    '<script>fetch(" https://example.invalid")',
    '<script>new Worker("other.js")',
    '<script>import "other.js"',
    '<script></script><script>',
])
def test_separately_supplied_assets_require_review(tag):
    with pytest.raises(ValueError, match="리소스"):
        helpers._page((tag + "</script>").encode())


@pytest.mark.parametrize("bad", ["bytes", "file", "seats", "zip", "cpu", "server", "unreviewed", "none"])
def test_kit_bound_to_originals(tmp_path, components, bad, monkeypatch):
    name = "Autograde-Classroom-R10.49.59-standard-ubuntu-amd64.zip"
    details = components["packages"][name]
    files = {k: b"<script></script>" if k.endswith(".html") else b"import re" for k in helpers.HELPERS}
    seats = {k[6:]: data for k, data in files.items() if k.startswith("seats/")}
    if bad == "unreviewed":
        files["NOTICE"] = b"new"
    row = dict(sha256=details["zip_sha256"], size=123)
    details["files"] = {k: helpers.kits.digest(data) for k, data in files.items()}
    if bad == "file":
        details["files"]["START.html"] = "0" * 64
    elif bad == "seats":
        seats["START.html"] = b"changed"
    elif bad == "zip":
        details["zip_sha256"] = "0" * 64
    elif bad == "cpu":
        details["grader_cpu"] = "arm64"
    elif bad == "server":
        details["source_server_sha256"] = "0" * 64
    monkeypatch.setattr(helpers.kits, "assemble", lambda *a: files)
    monkeypatch.setattr(helpers.kits, "review_zip",
                        lambda *a: dict(sha256=row["sha256"], bytes=99 if bad == "bytes" else 123))
    args = (tmp_path, name, row, "ubuntu-amd64", "standard", details, seats)
    if bad == "none":
        assert helpers._package(*args)["checker_stdlib_imports"] == ["re"]
    else:
        with pytest.raises(ValueError):
            helpers._package(*args)


def test_actual_six_classroom_kits(components):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original kit parent")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    record = helpers.collect(media, components)
    assert set(record["packages"]) == set(components["packages"])
    assert len(record["stdlib_imports"]) == 26
    assert record["external_assets"] == record["external_imports"] == record["dedicated_notice_files"] == []
    assert record["review_required"] and not record["production_approved"]
    assert not record["redistribution_approved"] and not record["license_review_complete"]
    for entry in record["packages"].values():
        assert len(entry["files"]) == 8
        assert entry["files"]["seats/" + helpers.CLI] == record["seats"]["pyz_sha256"]
        assert entry["inline_scripts"] == dict.fromkeys(helpers.PAGES, 1)
