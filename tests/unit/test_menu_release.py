"""Verify compact media, private commands and offline pages agree on one release."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_compact_portal as compact
from scripts import build_server_operations as operations
from scripts import build_server_setup as setup
from scripts.portal_compact import catalog, guide
from scripts.portal_setup import driver
from scripts.portal_setup.operations import MANIFESTS
from scripts.portal_update import (
    access_release, account_release, board_release, fit_release, menu_release, ops_release, refresh_release,
    field_release, ide_release, session_release, start_release,
)


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
SOURCES = {51: ops_release, 52: menu_release, 53: access_release, 54: fit_release, 55: account_release,
           56: start_release, 57: session_release, 58: board_release, 59: refresh_release, 60: field_release,
           61: ide_release}
assert tuple(SOURCES) == compact.SUPPORTED_RELEASES
PAIRS = [(a, b) for a in SOURCES for b in SOURCES if a != b]


@pytest.mark.parametrize("number,source", SOURCES.items())
def test_picker_and_each_guide_match_the_bound_release(number, source):
    assert compact.select_release(number) is source
    directory = ASSETS / f"compact{number}"
    summary = json.loads((directory / "build.json").read_bytes())
    assert summary["release"] == source.VERSION
    assert summary["production_approved"] is summary["redistribution_approved"] is False
    rows = summary["results"]
    assert len(rows) == 6
    page = catalog.render(rows, version=source.VERSION)
    assert sha256(page).hexdigest() == summary["start_sha256"]
    pins = {name: item["sha256"] for name, item in rows.items()}
    listing = compact.sums(pins | {"START.html": summary["start_sha256"]})
    assert listing == (directory / "SHA256SUMS").read_bytes()
    assert sha256(listing).hexdigest() == (driver.SUMS_PIN if number == 51 else source.SUMS_PIN)
    other = menu_release if number in (51, 53) else ops_release
    for item in rows.values():
        # Render the guide without any notice rows to check its own two labels.
        detail = guide.render(dict(item, review_count=0, rows=[]))
        for html in (page, detail):
            assert f"<span>{source.VERSION}</span>".encode() in html
            assert f"기관 전산 담당자용 · {source.VERSION}".encode() in html
            assert other.VERSION.encode() not in html
    rows[next(iter(rows))]["release"] = other.VERSION
    with pytest.raises(ValueError):
        catalog.render(rows, version=source.VERSION)


# Use the code in the stand-alone tool, not the checkout's default (.51) modules.
PROBE = """
import json, sys, zipfile
tool, wrong_index, action = sys.argv[1:]
sys.path.insert(0, tool)
from scripts.portal_setup import driver
with zipfile.ZipFile(tool) as z:
    selected = driver.pins(z.read('archives.sha256'))
try:
    driver.pins(open(wrong_index, 'rb').read())
except ValueError:
    pass
else:
    raise AssertionError('Cross-release index accepted')
manifests = None
if action == 'operations':
    from scripts.portal_setup.operations import MANIFESTS
    manifests = MANIFESTS
print(json.dumps([driver.VERSION, selected, manifests]))
"""


@pytest.mark.parametrize("number", SOURCES)
@pytest.mark.parametrize("action,builder,page,old", [
    ("setup", setup, "START.html", "first51"),
    ("operations", operations, "OPERATE.html", "operate51"),
])
def test_distributed_tools_only_accept_their_own_index(tmp_path, number, action, builder, page, old):
    source = compact.select_release(number)
    other_number = 52 if number in (51, 53) else 51
    other = compact.select_release(other_number)
    output = tmp_path.resolve() / "output"
    result = builder.build(output, release_number=number)
    evidence = ASSETS / (f"compact{number}/{action}.json" if number > 51 else f"{old}/build.json")
    assert result == json.loads(evidence.read_bytes())
    assert builder.build(output, check=True, release_number=number) == dict(result, checked=True)
    assert not result["signed"] and not result["production_approved"]
    for filename in (page, "README.md"):
        data = (output / filename).read_text(encoding="utf-8")
        assert source.VERSION in data and other.VERSION not in data
    tool = output / builder.TOOL
    if action == "setup":
        pin = operations.SETUP_PIN if number == 51 else source.SETUP_PIN
        assert sha256(tool.read_bytes()).hexdigest() == pin
    elif number > 51:
        assert sha256(tool.read_bytes()).hexdigest() == source.OPERATIONS_PIN
    with ZipFile(tool) as archive:
        assert archive.read("archives.sha256") == (ASSETS / f"compact{number}/SHA256SUMS").read_bytes()
    mismatch = ASSETS / f"compact{other_number}/SHA256SUMS"
    raw = subprocess.check_output([sys.executable, "-ISB", "-c", PROBE, tool, mismatch, action],
                                  cwd=output, timeout=20)
    version, pins, identities = json.loads(raw)
    assert version == source.VERSION and len(pins) == 7
    if action == "operations":
        assert identities == (MANIFESTS if number == 51 else source.MANIFESTS)
        assert set(identities.values()).isdisjoint((MANIFESTS if other_number == 51 else other.MANIFESTS).values())
        assert f"doc.release !== '{source.VERSION}'" in (output / page).read_text(encoding="utf-8")
    else:
        assert identities is None


@pytest.mark.parametrize("number,other", PAIRS)
def test_operations_cannot_embed_the_other_setup_tool(number, other, monkeypatch, tmp_path):
    wrong = setup.tool(other)
    monkeypatch.setattr(setup, "tool", lambda _: wrong)
    dest = tmp_path.resolve() / "output"
    with pytest.raises(ValueError, match="설치 도구"):
        operations.build(dest, release_number=number)
    assert not dest.exists()


@pytest.mark.parametrize("source,other", [(SOURCES[a], SOURCES[b]) for a, b in PAIRS])
def test_installer_refuses_cross_release_manifest_even_when_exact_digest_matches(source, other, tmp_path):
    # Deliberately bind the tool to a valid digest for the wrong release. It
    # must stop on the version field before reading any installation files.
    folder = tmp_path.resolve()
    body = compact.encode({"release": other.VERSION, "target": "macos-arm64"})
    (folder / "manifest.json").write_bytes(body)
    files = compact.make_tool(body, [], version=source.VERSION)
    (folder / "tool.pyz").write_bytes(files["tool.pyz"])
    command = """
from pathlib import Path
import runpy
import sys
installer = runpy.run_path("tool.pyz")
assert installer["RELEASE"] == sys.argv[1]
try:
    installer["inputs"](Path.cwd(), sys.argv[2])
except ValueError as error:
    assert "운영체제와 CPU" in str(error)
else:
    raise AssertionError("Accepted a different release")
"""
    subprocess.run([sys.executable, "-ISB", "-c", command, source.VERSION, sha256(body).hexdigest()],
                   cwd=folder, timeout=20, check=True)


@pytest.mark.parametrize("number,other", PAIRS)
def test_replacing_the_index_stops_packaging(tmp_path, number, other, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(setup, "ROOT", root)
    index = root / f"docs/testing/assets/compact{number}/SHA256SUMS"
    index.parent.mkdir(parents=True)
    index.write_bytes((ASSETS / f"compact{other}/SHA256SUMS").read_bytes())
    with pytest.raises(ValueError, match="지문 목록"):
        setup.build(root / "kit", release_number=number)
    assert not (root / "kit").exists()


@pytest.mark.parametrize("builder", [setup, operations])
def test_unsupported_release_does_not_fall_back_to_previous_trial(tmp_path, builder):
    dest = tmp_path.resolve() / "output"
    with pytest.raises(ValueError):
        builder.build(dest, release_number=max(SOURCES) + 1)
    assert not dest.exists()


def test_ambiguous_pins_are_not_replaced_by_a_global_substitution():
    literal = json.dumps(ops_release.VERSION).encode()
    for invalid in (b"", literal + b"\n" + literal):
        with pytest.raises(ValueError):
            compact.bind_literal(invalid, ops_release.VERSION, menu_release.VERSION)
