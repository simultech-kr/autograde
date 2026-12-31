"""No server, credential, Docker image or physical seat is needed for these comparisons."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("The isolated installation runner uses POSIX paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("seat_summary", ROOT / "tests/isolated/site55_summary.py")
summary = module_from_spec(SPEC)
SPEC.loader.exec_module(summary)
room, receipt = summary.classroom, summary.receipt


def fixture(tmp_path, monkeypatch, number, integrated=False, edition="standard"):
    root = tmp_path.resolve()
    selected = room._release(number)
    folder = summary.mac_reference_folder(number)
    reference = ROOT / "docs/testing/assets" / folder / "mac-install" / f"{edition}.json"
    row = json.loads(reference.read_bytes())
    name = f"Autograde-Server-{selected.version}-{edition}-macos-arm64.zip"
    server = root / f"Autograde-Server-{selected.version}" / name
    server.parent.mkdir()
    raw = room.page.render(selected.version, package=room.Pages(edition, room.TARGET))
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("START.html", raw)
    server.write_bytes(stream.getvalue())
    files = {"trial.json": row}
    for seat in "AB":
        with patch.object(receipt, "VERSION", selected.version):
            result = receipt.create("a1" * 16, seat, "https://portal.example.test",
                                    "https://portal.example.test:20000", dict.fromkeys(receipt.LABELS, "ok"),
                                    int(time.time()))
        key = f"seat-{seat}.json"
        files[key] = result
        receipt.write(root / key, result)
    if integrated:
        pins = room._approved(edition, number) | {"check.py": "a" * 64}
        row["page_sha256"] = pins["server/START.html"]
        folder = root / f"Autograde-Classroom-R10.49.{number}"
        folder.mkdir()
        listing = f"{'b' * 64}  {folder.name}-{edition}-macos-arm64.zip\n".encode()
        (folder / "SHA256SUMS").write_bytes(listing)
        monkeypatch.setitem(summary.CLASSROOM_CATALOGS, number, sha256(listing).hexdigest())
        monkeypatch.setattr(room, "_unpack", lambda *_: pins)
        args = SimpleNamespace(release=number, edition=edition, sha256="b" * 64)
        report = room._summary(args, pins, {k[2:]: v for k, v in room.MODES}, files)
        (root / "summary.json").write_bytes(room._encode(report))
    (root / "trial.json").write_bytes(room._encode(row))
    monkeypatch.setitem(selected.release.DELIVERIES, name, sha256(stream.getvalue()).hexdigest())
    return root, files


@pytest.mark.parametrize("number,integrated", [(55, False), (56, False), (56, True), (57, False), (57, True),
                                             (58, False), (58, True), (59, False), (59, True)])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_contract_and_redaction(tmp_path, monkeypatch, number, integrated, edition):
    root, files = fixture(tmp_path, monkeypatch, number, integrated, edition)
    result = summary.review(root, root, edition, number=number, integrated=integrated)
    assert result["score_history"] == [60, 100, 60] and result["previous_best"] == 100
    assert result["seat_checks"][0]["phase"] == "first_start"
    assert result["seat_checks"][1]["phase"] == "after_restore"
    assert ("summary_sha256" in result) is integrated
    assert ("matched_except_elapsed_seconds" in result) is not integrated
    for key in ("target", "visit", "run"):
        assert files["seat-A.json"][key] not in json.dumps(result)
    assert receipt.VERSION == "R10.49.55"


@pytest.mark.parametrize("number", [56, 57, 58, 59])
@pytest.mark.parametrize("mutate", ["seat", "summary", "catalog", "page", "score", "reencoded"])
def test_mismatches_stop_publication(tmp_path, monkeypatch, number, mutate):
    root, files = fixture(tmp_path, monkeypatch, number, True)
    if mutate == "seat":
        (root / "seat-B.json").write_bytes(receipt.encode(dict(files["seat-B.json"], release="R10.49.55")))
    elif mutate == "summary":
        path = root / "summary.json"
        path.write_bytes(room._encode(dict(json.loads(path.read_bytes()), production_approved=True)))
    elif mutate == "catalog":
        (root / f"Autograde-Classroom-R10.49.{number}/SHA256SUMS").write_bytes(b"changed")
    elif mutate == "reencoded":
        (root / "trial.json").write_text(json.dumps(files["trial.json"]))
    else:
        field = {"page": {"page_sha256": "0" * 64}, "score": {"previous_best": 60}}[mutate]
        (root / "trial.json").write_bytes(room._encode(dict(files["trial.json"], **field)))
    with pytest.raises(ValueError):
        summary.review(root, root, "standard", number=number, integrated=True)
    assert receipt.VERSION == "R10.49.55"
