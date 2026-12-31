"""Delivery boundaries for the R10.49.17 technical supplement."""
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_institution_supplement as packet
finally:
    sys.path.pop(0)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    archive = tmp_path / "rust.zip"
    with ZipFile(archive, "w") as bundle:
        for name in ["README.md", "review.json", "review.csv", "SHA256SUMS"]:
            bundle.writestr(name, b"demo")
        for _, _, pin in packet.rust.REPOS.values():
            bundle.writestr(f"references/{pin}.txt", b"sample")
    monkeypatch.setattr(packet.rust, "ZIP_SHA256", packet.digest(archive.read_bytes()))
    rows = ["workspace"] * 37 + ["workspace-version-differs"] * 11 + ["existing-repository"] * 20 + ["unresolved"] * 2
    monkeypatch.setattr(packet.rust, "verify", lambda *_: {"rows": {i: {"kind": k} for i, k in enumerate(rows)}})
    monkeypatch.setattr(packet.web, "build", lambda *_, sources: {"README.md": b"web"})
    return tmp_path / "review", tmp_path / "offline", tmp_path / "web", archive


def test_rules_and_independent_replay(inputs, tmp_path):
    files = packet.collect(*inputs)
    summary = json.loads(files["summary.json"])
    assert summary["existing_review_items"] == 35 and summary["rust"]["unresolved"] == 2
    assert not summary["production_approved"] and not summary["signed"]
    assert files["SHA256SUMS"] == packet.checksums({k: v for k, v in files.items() if k != "SHA256SUMS"})
    assert files["rust/original.zip"] == inputs[3].read_bytes()
    output = tmp_path / "delivery.zip"
    pin = packet.delivery.bundle_archive(files, output=output)
    assert pin == packet.delivery.bundle_archive(packet.collect(*inputs), check=output)
    with ZipFile(BytesIO(output.read_bytes())) as archive:
        assert set(archive.namelist()) == files.keys()
    output.write_bytes(b"changed")
    with pytest.raises(ValueError):
        packet.delivery.bundle_archive(files, check=output)


def test_rejects_changed_archive_between_reads(inputs):
    inputs[-1].write_bytes(b"replacement")
    with pytest.raises(ValueError, match="변경"):
        packet.collect(*inputs)


def test_unexpected_files_cannot_enter_packet(inputs, monkeypatch):
    with ZipFile(inputs[-1], "a") as bundle:
        bundle.writestr("../unknown", b"unexpected")
    monkeypatch.setattr(packet.rust, "ZIP_SHA256", packet.digest(inputs[-1].read_bytes()))
    with pytest.raises(ValueError, match="목록"):
        packet.collect(*inputs)


def test_refuses_wrong_inventory(inputs, monkeypatch):
    monkeypatch.setattr(packet.rust, "verify", lambda *_: {"rows": {}})
    with pytest.raises(ValueError, match="범위"):
        packet.collect(*inputs)


@pytest.mark.parametrize("option", ["--output", "--archive"])
def test_never_writes_into_review_inputs(inputs, monkeypatch, option):
    dest = inputs[0] / "new"
    args = ["build", "--review", str(inputs[0]), "--offline", str(inputs[1]),
            "--web", str(inputs[2]), "--rust", str(inputs[3]), option, str(dest)]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as exc:
        packet.main()
    assert exc.value.code == 2 and not dest.exists()
