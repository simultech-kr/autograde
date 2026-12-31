"""The compact evidence describes exact byte spans, never a runtime or clearance decision."""
from hashlib import sha256, shake_256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_delivery_overlap as scan
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("offset", range(32))
def test_every_alignment_even_at_exact_threshold(offset):
    source = shake_256(b"source").digest(offset + 63)
    pieces = {"module": source}
    blocks = scan._blocks(pieces)
    dest = b"prefix!" + source[offset:]
    if offset and dest[6] == source[offset - 1]:
        dest = b"prefix?" + source[offset:]
    assert scan._longest(pieces, blocks, dest) == {"module": (63, 7, offset)}
    assert scan._longest(pieces, blocks, dest[:-1]) == {}


def test_shared_blocks_and_repeated_occurrences_choose_the_longest():
    source = shake_256(b"shared").digest(128)
    pieces = {"first": source[:64] + b"1" * 32 + source, "second": b"2" * 32 + source}
    best = scan._longest(pieces, scan._blocks(pieces), b"prefix" + source)
    assert best == {"first": (128, 6, 96), "second": (128, 6, 32)}


def _zip(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return ZipFile(stream)


@pytest.fixture
def trial(monkeypatch):
    full = {key: shake_256(key.encode()).digest(144) for key in scan.PINS}
    full[scan.BABEL] = shake_256(b"syntax").digest(3000)
    full[scan.FONT] = shake_256(b"font").digest(400)
    body = shake_256(b"implementation").digest(558)
    loader = shake_256(b"shared ncc code").digest(128)
    full[scan.STORE] = b"n" * 21 + body + loader
    monkeypatch.setattr(scan, "BODY_PIN", sha256(body).hexdigest())
    for key, content in full.items():
        monkeypatch.setitem(scan.PINS, key, (scan.PINS[key][0], sha256(content).hexdigest()))
    compact = {
        "node_modules/" + scan.CLIENT: full[scan.CLIENT],
        scan.COMPILED + "webpack/bundle5.js": b"x" + full[scan.BABEL][7:2636],
        "other.cjs": full[scan.FONT][:378],
        "loader.mjs": loader,
        "empty.jsx": b"",
        "excluded.ts": full[scan.SERVER],
    }
    entries = [[name, len(data), sha256(data).hexdigest()] for name, data in sorted(compact.items())
               if name.endswith(scan.SUFFIXES)]
    encoded = json.dumps(entries, separators=(",", ":")).encode()
    monkeypatch.setattr(scan, "TREE_PIN", sha256(encoded).hexdigest())
    left = {scan.WEB + scan.COMPILED + key: data for key, data in full.items()}
    right = {scan.WEB + name: data for name, data in compact.items()}
    right["notices/outside.js"] = full[scan.SERVER]
    return left, right


def test_records_exact_spans_and_scope_without_assuming_approval(trial):
    left, right = trial
    with _zip(left) as parent, _zip(right) as compact:
        report = scan.inspect(parent, compact)
    assert json.loads(json.dumps(report)) == report
    assert report["release"] == "10.49.2" and report["evaluation_only"]
    assert not report["runtime_observed"] and not report["license_review_complete"] and not report["production_approved"]
    assert report["web_js_files"] == 5 and report["web_js_bytes"] == 144 + 2630 + 378 + 128
    assert "63바이트" in report["summary"] and "판단할 수 없습니다" in report["summary"]
    files = report["files"]
    assert files[scan.STORE]["matched_files"] == 0  # Shared wrapper not attributed to the store.
    assert files[scan.STORE]["compared_bytes"] == 558
    assert files[scan.SERVER]["matched_files"] == 0
    assert files[scan.BABEL]["matches"][0]["parent_offset"] == 7
    assert files[scan.BABEL]["matches"][0]["compact_offset"] == 1
    for info in files.values():
        for match in info["matches"]:
            a = match["parent_offset"]
            b = match["compact_offset"]
            length = match["bytes"]
            data = left[scan.WEB + info["parent_path"]][a:a+length]
            assert right[scan.WEB + match["path"]][b:b+length] == data
            assert sha256(data).hexdigest() == match["sha256"]


@pytest.mark.parametrize("defect", ["parent", "body", "extra", "tree", "retained", "missing"])
def test_cannot_reuse_evidence_when_inputs_change(trial, monkeypatch, defect):
    left, right = trial
    key = scan.WEB + scan.COMPILED + scan.SERVER
    if defect == "parent":
        left[key] += b"!"
    elif defect == "body":
        monkeypatch.setattr(scan, "BODY_PIN", "0" * 64)
    elif defect == "extra":
        right[scan.WEB + "unknown.js"] = b""
    elif defect == "tree":
        right[scan.WEB + "other.cjs"] = b"x" * 378
    elif defect == "retained":
        right[key] = left[key]
    else:
        del left[key]
    with _zip(left) as parent, _zip(right) as compact, pytest.raises(ValueError):
        scan.inspect(parent, compact)


def test_marker_and_api_hits_are_distinct_from_exact_implementation(trial):
    left, _ = trial
    originals = {key: left[scan.WEB + scan.COMPILED + key] for key in scan.PINS}
    body = originals[scan.STORE][42:142]
    report = scan._compare(originals, [("marker.js", scan.ERROR), ("terms.js", b" ".join(t.encode() for t in scan.API)),
                                       ("copy.js", body)])
    assert report["files"][scan.SERVER]["error_text_files"] == ["marker.js"]
    info = report["files"][scan.STORE]
    assert info["api_joint_files"] == ["terms.js"]
    assert info["matched_files"] == 1 and info["matches"][0]["path"] == "copy.js"
    assert info["matches"][0]["parent_offset"] == 42
