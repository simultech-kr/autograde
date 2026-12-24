"""Checks for static classification of unnamed or unversioned package.json files."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest


classify = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/inspect_submanifests.py"))["classify"]
ROOT = "app/extensions/course"
NESTED = ROOT + "/node_modules/@vendor/helpers"
FILE = NESTED + "/_/add/package.json"


def _owner(root):
    path = root + "/package.json"
    return {"manifest": path, "ref": "package:" + path, "declarations": ["not inherited"]}


def _platform(*paths):
    return {"manifest_files_without_name_or_version": list(paths),
            "components": [{"ref": "app"}, _owner(ROOT), _owner(NESTED)]}


def test_exact_module_types_nested_owners_and_entry_sets():
    entries = [
        ({"type": "module"}, "ESM 표시"),
        ({"type": "commonjs"}, "CommonJS 표시"),
        ({"main": "./file.js", "type": "module"}, "단일 진입점"),
        ({"main": "../../cjs/a.cjs", "module": "../../esm/a.js"}, "이중 진입점"),
        ({"module": "a.js", "main": "a.cjs", "types": "./index.d.ts"}, "진입점·타입"),
        ({"main": "a", "module": "b", "type": "module", "sideEffects": False, "types": "a.d.ts"}, "진입점·타입"),
        ({"main": "a", "module": "b", "browser": {"./a": "./c"}, "react-native": "./d", "type": "module"},
         "플랫폼별 진입점"),
    ]
    contents = {f"{NESTED}/_/{i}/package.json": json.dumps(data).encode() for i, (data, _) in enumerate(entries)}
    result = classify(_platform(*reversed(contents)), contents)
    rows = result["rows"]
    assert result["total"] == 7 and result["owner_count"] == 1 and result["review_count"] == 0
    assert [r["category"] for r in rows] == [tag for _, tag in entries]
    assert result["counts"]["진입점·타입"] == 2
    assert all(r["owner_ref"] == _owner(NESTED)["ref"] for r in rows)
    assert rows[0]["sha256"] == sha256(contents[rows[0]["path"]]).hexdigest()
    assert "not inherited" not in json.dumps(result)
    assert result["targets_checked"] is False and all(row["missing_targets"] == [] for row in rows)


def test_optional_exact_member_check_shows_nested_module_gap_without_inventing_resolution():
    path = NESTED + "/browser/package.json"
    config = {"main": "../lib/index-browser.cjs", "module": "../dist/index-browser.mjs",
              "types": "../types/index-browser.d.ts"}
    contents = {path: json.dumps(config).encode()}
    installed = {path, NESTED + "/lib/index-browser.cjs", NESTED + "/types/index-browser.d.ts",
                 NESTED + "/dist-browser/index-browser.mjs"}
    result = classify(_platform(path), contents, installed_paths=installed)
    row, = result["rows"]
    assert result["targets_checked"] is True and result["review_count"] == 1
    assert row["category"] == "진입점·타입" and row["requires_review"]
    assert row["missing_targets"] == [{"field": "module", "target": NESTED + "/dist/index-browser.mjs"}]
    installed.add(NESTED + "/dist/index-browser.mjs")
    checked = classify(_platform(path), contents, frozenset(installed))
    assert checked["review_count"] == 0 and checked["rows"][0]["missing_targets"] == []


def test_platform_specific_targets_are_exact_and_query_only_recognized_entries():
    root = NESTED + "/_/add/"
    config = {"main": "a", "module": "b", "type": "module", "react-native": "./d",
              "browser": {"./unused": "./c", "./alias": "./c"}}
    contents = {FILE: json.dumps(config).encode()}
    installed = {FILE, root + "a", root + "b", root + "C"}
    result = classify(_platform(FILE), contents, installed)
    assert result["review_count"] == 1
    assert result["rows"][0]["missing_targets"] == [
        {"field": "browser", "target": root + "c"}, {"field": "react-native", "target": root + "d"}]
    unresolved = classify(_platform(FILE), {FILE: b'{"type":"module","main":"../../../outside"}'}, installed)
    assert unresolved["rows"][0]["missing_targets"] == [] and unresolved["review_count"] == 1
    with pytest.raises(ValueError, match="기준 경로"):
        classify(_platform(FILE), contents, {"wrong/base/" + FILE})


@pytest.mark.parametrize("path,doc", [
    (FILE, {"type": "module", "name": "possible-package"}),
    (FILE, {"version": "1", "dependencies": {"pkg": "1"}}),
    (FILE, {"type": "module", "scripts": {"postinstall": "never run"}}),
    (FILE, {"type": "unknown"}),
    (FILE, {"type": ["module"]}),
    (FILE, {"type": "module", "main": "../../../outside.js"}),
    (FILE, {"type": "module", "main": "https://example.invalid/a.js"}),
    (FILE, {"main": "a", "module": "b", "type": "module", "react-native": {"./a": "/bad"}}),
    (FILE, {"main": "a", "module": "b", "types": "d", "sideEffects": 0}),
    (FILE, {"custom": True}),
    (NESTED + "/node_modules/unknown/package.json", {"type": "module"}),
    (ROOT + "-suffix/foo/package.json", {"type": "commonjs"}),
])
def test_new_or_ambiguous_entry_stays_under_review(path, doc):
    result = classify(_platform(path), {path: json.dumps(doc).encode()})
    row, = result["rows"]
    assert result["review_count"] == 1 and row["requires_review"]
    if path.startswith(ROOT + "-suffix/"):
        assert row["owner_ref"] is None


@pytest.mark.parametrize("raw", [b'{"type":"a","type":"module"}', b"[]", b'{"x":NaN}', b"\xff", b" " * 65537])
def test_bad_json_cannot_be_counted(raw):
    with pytest.raises(ValueError):
        classify(_platform(FILE), {FILE: raw})


def test_exact_coverage_and_unambiguous_paths():
    contents = {FILE: b'{"type":"module"}'}
    for platform in (_platform(FILE, FILE), _platform(), _platform(FILE, "extra/package.json")):
        with pytest.raises(ValueError):
            classify(platform, contents)
    for path in ("../package.json", "/root/package.json", "root\\package.json", "root//package.json"):
        with pytest.raises(ValueError):
            classify(_platform(path), {path: b"{}"})
    platform = _platform(FILE)
    platform["components"].append(_owner(NESTED))
    with pytest.raises(ValueError):
        classify(platform, contents)
