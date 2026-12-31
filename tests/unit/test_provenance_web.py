"""Published-source corroboration is separate from approval or signer verification."""
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX distribution builds", allow_module_level=True)
from scripts.portal_provenance import swc_inputs as swc
from scripts.portal_provenance import web_packages as app

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs/testing/assets/provenance56/web/report.json"
CACHE = ROOT / "build/provenance56/web"
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output"))
SRC = MEDIA / ("Autograde-Sources-" + app.RELEASE)


def test_notices_require_whole_text_and_preserve_matching_lines():
    notice = b"Example notice\n" * 14
    text = b"Title\n" + notice + b"Next\n" + notice
    assert app.match_notice(text, notice)["lines"] == [2, 17]
    with pytest.raises(ValueError):
        app.match_notice(text, notice + b"Missing clause")
    with pytest.raises(ValueError):
        app.match_notice(text, b"\n")


def test_identical_code_in_a_different_package_is_not_sufficient():
    with pytest.raises(ValueError, match="Unexpected npm"):
        app.implementation({"archive_sha256": "0" * 64}, b"other", [], {})


@pytest.mark.parametrize("key", ["parent", "tree", "commit", "changed"])
def test_pinned_react_source_metadata(key):
    facts = json.loads(REPORT.read_bytes())["swc"]["lineage"]
    one = lambda: dict(sha=facts["commit"], parents=[{"sha": facts["parent"]}],
                       commit={"tree": {"sha": facts["tree"]}}, files=[{"filename": n} for n in facts["changed"]])
    assert swc.compare_commit(json.dumps(one())) == facts
    facts[key] = ["stray"] if key == "changed" else "f" * 40
    with pytest.raises(ValueError):
        swc.compare_commit(json.dumps(one()))


def test_case_boundaries_and_negative_results_remain_visible():
    doc = json.loads(REPORT.read_bytes())
    rust = doc["swc"]
    assert not doc["production_approved"] and not doc["license_review_complete"]
    assert rust["root_version"] == "0.1.0"
    assert len(rust["react"]) == 11 and sum(len(v) for v in rust["react"].values()) == 127
    assert not rust["source_maps"][swc.SWC]["notice_transfer_allowed_by_tool"]
    assert len(rust["source_maps"][swc.SWC]["comparison"]) == 15
    assert all(row["published"] != row["older"] for row in rust["source_maps"][swc.SWC]["comparison"])
    assert not rust["source_maps"]["parcel_sourcemap-2.1.1"]["standalone_license_found"]
    swcs = [c["evidence"]["implementation"] for c in doc["cases"]
            if "revisited" in c["evidence"].get("implementation", {})]
    assert sorted(v["rust_candidates"] for v in swcs) == [256, 259, 262]
    assert all(len(v["revisited"]) == 13 for v in swcs)
    assert sum(any(c["evidence"]["profiles"].values()) for c in doc["cases"]) == 20


@pytest.mark.parametrize("tamper", ["changed", "link", "name"])
def test_invalid_inputs_never_trigger_execution_or_refresh(tmp_path, tamper):
    raw = b"trusted"
    source = tmp_path / "source"
    source.write_bytes(raw)
    if tamper == "link":
        (tmp_path / "target").symlink_to(source)
    elif tamper == "changed":
        (tmp_path / "target").write_bytes(raw.upper())
    with pytest.raises(ValueError):
        swc.material(tmp_path, "../source" if tamper == "name" else "target",
                     "https://example.invalid", swc.digest(raw), False)
    assert source.read_bytes() == raw


@pytest.mark.parametrize("number", [56, 57, 58, 59])
def test_real_kit_reference_sources_are_reproducible(number):
    if not (MEDIA / f"Autograde-Sources-R10.49.{number}/index.json").exists() or not (CACHE / "react-code").exists():
        pytest.skip("Requires matching media and upstream cache")
    data = (REPORT.parents[2] / f"provenance{number}/web/report.json").read_bytes()
    assert app.report(MEDIA, CACHE, number=number) == json.loads(data)
