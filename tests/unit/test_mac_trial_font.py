"""The version of the bundled font file must come from both name records."""
import json
from pathlib import Path
from struct import pack_into
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_supplement as supplement
finally:
    sys.path.pop(0)


def font():
    # Synthetic SFNT with the same directory shape as the pinned file.
    raw = bytearray(80340)
    pack_into(">IH", raw, 0, 0x10000, 11)
    for i in range(9):
        pack_into(">4sIII", raw, 12 + 16 * i, f"t{i:03}".encode(), 0, 192, 4)
    pack_into(">4sIII", raw, 156, b"head", 0, 200, 54)
    pack_into(">I", raw, 204, 0x10000)
    pack_into(">4sIII", raw, 172, b"name", 0, 300, 504)
    pack_into(">HHH", raw, 300, 0, 16, 198)
    pack_into(">6H", raw, 306, 1, 0, 0, 5, 12, 0)
    pack_into(">6H", raw, 318, 3, 1, 1033, 5, 24, 12)
    raw[498:510] = b"Version 1.11"
    raw[510:534] = "Version 1.11".encode("utf-16-be")
    return raw


@pytest.mark.parametrize("offset,mask", [
    (0, 1), (5, 1), (156, 1), (172, 1), (181, 128), (187, 1),  # directory
    (204, 1), (305, 1),  # head revision, storage offset
    (313, 1), (319, 1), (321, 1), (323, 1), (325, 1), (326, 128), (328, 128),  # name records
    (337, 5), (509, 1), (533, 1),  # additional version, changed Mac / Windows text
])
def test_changed_or_ambiguous_records_fail_even_with_updated_digest(monkeypatch, offset, mask):
    raw = font()
    raw[offset] ^= mask
    monkeypatch.setattr(supplement.sources, "FONT", supplement.sources.digest(raw))
    with pytest.raises(ValueError):
        supplement._font_version(bytes(raw))


def test_file_identity_is_required_even_with_matching_version_strings(monkeypatch):
    raw = font()
    monkeypatch.setattr(supplement.sources, "FONT", supplement.sources.digest(raw))
    assert supplement._font_version(bytes(raw)) == "1.11"
    raw[-1] = 1
    with pytest.raises(ValueError):
        supplement._font_version(bytes(raw))


def test_attached_font_version_is_not_inferred_from_the_notice(monkeypatch):
    raw = bytes(font())
    monkeypatch.setattr(supplement.sources, "FONT", supplement.sources.digest(raw))
    monkeypatch.setattr(supplement, "_web", lambda *args: None)
    monkeypatch.setattr(supplement, "_font", lambda *args: raw)
    records = {name: dict(scope="reference", note="vscode-codicons 0.0.14", sources=[], files=[])
               for name in ["Codicon", "fontkit"]}
    proof = {supplement.sources.RECEIPT: json.dumps({"records": records})}
    monkeypatch.setattr(supplement.sources, "verify", lambda read: proof)
    rows = []
    supplement.attach(None, {}, rows, None)
    item, = [row for row in rows if row["name"] == "Codicon"]
    assert item["version"] == "1.11"
    assert item["evidence"]["scope"] == "reference"
    note = item["evidence"]["note"]
    assert "0.0.14" in note and "name ID 5" in note and "head.fontRevision" in note
