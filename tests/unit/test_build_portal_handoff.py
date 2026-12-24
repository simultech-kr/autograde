"""Use tiny, locally pinned inputs to exercise the portal handoff boundaries."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_portal_handoff as handoff
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")


def digest(data):
    return sha256(data).hexdigest()


def test_pin_requires_a_single_regular_file_with_the_expected_bytes(tmp_path):
    path = tmp_path.resolve() / "sample"
    path.write_bytes(b"demo")
    pin = digest(b"demo")
    assert handoff._pinned(path, pin, 4) == b"demo"
    with pytest.raises(ValueError):
        handoff._pinned(path, pin, 3)
    alias = path.with_name("alias")
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        handoff._pinned(alias, pin)
    path.write_bytes(b"edit")
    with pytest.raises(ValueError, match="SHA-256"):
        handoff._pinned(path, pin)


def test_notice_index_covers_shared_nested_and_supplemental_files():
    first, second, third = "notices/pkg/a.txt", "notices/pkg/b.txt", "notices/extra+c.txt"
    texts = {second: b"B", third: b"C", first: b"A"}
    rows = [{"notices": [first], "nested": [second]}, {"notices": [first], "supplements": [third]}]
    index = handoff._notice_index(rows, texts)
    assert list(index) == sorted(texts)
    assert index == {key: digest(raw) for key, raw in texts.items()}


@pytest.mark.parametrize("path", [
    "notices/../a.txt", "notices//a.txt", "/notices/a.txt", "notices/a.html",
    "notices/.a.txt", "notices/pkg\\a.txt", "notices/" + "x" * 213 + ".txt",
    "private/a.txt", "notices/A.txt",
])
def test_notice_paths_reject_invalid_members_and_case_aliases(path):
    texts = {"notices/a.txt": b"a", path: b"b"}
    with pytest.raises(ValueError):
        handoff._notice_index([{"notices": list(texts)}], texts)


@pytest.mark.parametrize("texts", [
    {}, {"notices/a.txt": b""}, {"notices/a.txt": b"a", "notices/extra.txt": b"x"},
])
def test_notice_text_must_be_exactly_the_referenced_nonempty_set(texts):
    with pytest.raises(ValueError):
        handoff._notice_index([{"notices": ["notices/a.txt"]}], texts)


@pytest.fixture
def reports(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for phase in ("installed", "differences", "restored"):
        folder = root / phase
        folder.mkdir()
        clean = phase != "differences"
        inventory = dict(passed=clean, trial=False, production_approved=False,
                         kit_sha256=handoff.PINS[handoff.KIT], release=handoff.RELEASE)
        (folder / "inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
        (folder / "index.html").write_bytes(b"synthetic")
        if clean:
            (folder / "components.cdx.json").write_bytes(b"{}")
        pin = _manifest(folder)
        monkeypatch.setattr(handoff, "INSTALLED" if clean else "CHANGED", pin)
    return root


def _manifest(folder: Path):
    raw = "".join(f"{digest(path.read_bytes())}  {path.name}\n"
                  for path in sorted(folder.iterdir()) if path.name != "SHA256SUMS").encode()
    (folder / "SHA256SUMS").write_bytes(raw)
    return digest(raw)


def test_reports_only_ship_matching_evidence_and_no_arbitrary_siblings(reports):
    (reports / "installed/private.csv").write_bytes(b"excluded")
    assert set(handoff._reports(reports)) == {
        "installed/SHA256SUMS", "installed/index.html", "installed/inventory.json",
        "installed/components.cdx.json", "differences/SHA256SUMS", "differences/index.html",
        "differences/inventory.json",
    }


@pytest.mark.parametrize("phase", ["installed", "differences", "restored"])
@pytest.mark.parametrize("recalculate", [False, True])
def test_changes_to_evidence_or_its_manifest_are_rejected(reports, phase, recalculate):
    folder = reports / phase
    (folder / "index.html").write_bytes(b"edited")
    if recalculate:
        _manifest(folder)
    with pytest.raises(ValueError):
        handoff._reports(reports)


@pytest.mark.parametrize("field,value", [
    ("passed", True), ("trial", True), ("production_approved", True),
    ("kit_sha256", "a" * 64), ("release", "other"),
])
def test_even_pinned_differences_must_match_the_exact_trial(reports, monkeypatch, field, value):
    folder = reports / "differences"
    inventory = folder / "inventory.json"
    record = json.loads(inventory.read_bytes())
    record[field] = value
    inventory.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(handoff, "CHANGED", _manifest(folder))
    with pytest.raises(ValueError):
        handoff._reports(reports)


@pytest.mark.parametrize("extra", ["components.cdx.json", "private.csv"])
def test_failed_installation_cannot_include_a_bill_of_materials_or_private_files(reports, monkeypatch, extra):
    folder = reports / "differences"
    (folder / extra).write_bytes(b"extra")
    monkeypatch.setattr(handoff, "CHANGED", _manifest(folder))
    with pytest.raises(ValueError):
        handoff._reports(reports)


def test_build_rejects_wrong_name_and_existing_outputs_before_reading_inputs(tmp_path):
    output = tmp_path.resolve() / (handoff.NAME + ".zip")
    with pytest.raises(ValueError):
        handoff.build(output.with_name("other.zip"))
    output.write_bytes(b"original")
    with pytest.raises(ValueError):
        handoff.build(output)
    assert output.read_bytes() == b"original"
    output.unlink()
    output.symlink_to("missing")
    with pytest.raises(ValueError):
        handoff.build(output)
    assert output.is_symlink() and not output.exists()
