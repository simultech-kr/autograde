"""Check the evaluation receipt and its file boundary without the private kit."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import feedback_receipt_manifest as receipt
finally:
    sys.path.pop(0)


def test_reviewed_manifest_is_exact_portable_and_consumable_without_sources(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    raw = receipt.pinned_manifest()
    assert len(raw) == 3741
    assert sha256(raw).hexdigest() == "8fb881b6ca4a9609e0d163aea6dfa507e7b5c7a80c0b24493ed4232115852cdc"
    data = json.loads(raw)
    assert data["schema"] == "autograde.delivery.v1" and data["production_approved"] is False
    rows = data["artifacts"]
    assert Counter(row["audience"] for row in rows) == dict(student=1, instructor=4, institution=6)
    assert list(receipt.PATHS) == [row["name"] for row in rows]
    for row in rows:
        name = row["name"]
        path = Path(receipt.PATHS[name])
        assert path.name == name and not path.is_absolute() and ".." not in path.parts
        assert row["release"] == receipt.RELEASE == "R10.49.16"
        select = receipt.handoff.CLI["_select"]
        assert select(raw, name, row["audience"]) == row
        if row["audience"] == "student":
            assert name == "Autograde-Student-Bicycle.zip"
        else:
            with pytest.raises(ValueError):
                select(raw, name, "student")
        if name == "Autograde-Python-Institution-R10.49.16.zip":
            assert row["size"] == 114854297 and len(row["chunks"]) == 14
        else:
            assert row["size"] <= 32 << 20 and "chunks" not in row
    assert not list(tmp_path.iterdir())


def test_receiver_refuses_drift_in_chunks(monkeypatch):
    monkeypatch.setattr(receipt, "_SERVER_CHUNKS", tuple(reversed(receipt._SERVER_CHUNKS)))
    with pytest.raises(ValueError, match="목록"):
        receipt.pinned_manifest()


def test_guided_receipt_checks_both_large_zips_and_nested_workshop():
    version = receipt.GUIDED
    raw = receipt.pinned_manifest(version)
    assert len(raw) == 4111
    assert sha256(raw).hexdigest() == "a83593ee01466bee399967ddb76f5166a867634d3511fca91e120b9c3115a210"
    document = json.loads(raw)
    assert not document["production_approved"]
    rows = document["artifacts"]
    assert Counter(r["audience"] for r in rows) == dict(student=1, instructor=4, institution=6)
    assert {r["name"]: len(r["chunks"]) for r in rows if "chunks" in r} == {
        "Autograde-Python-Demo-R10.49.17-Instructor-Only.zip": 5,
        "Autograde-Python-Institution-R10.49.17.zip": 14,
    }
    paths = receipt.paths(version)
    assert paths["workshop.html"] == "Autograde-Python-Classroom-R10.49.17/faculty/workshop.html"
    assert list(paths) == [item["name"] for item in rows]
    for row in rows:
        name, role = row["name"], row["audience"]
        assert row["release"] == version
        assert version in paths[name] and receipt.RELEASE not in paths[name]
        assert receipt.handoff.CLI["_select"](raw, name, role) == row
        if role != "student":
            with pytest.raises(ValueError):
                receipt.handoff.CLI["_select"](raw, name, "student")
    with pytest.raises(ValueError):
        receipt.pinned_manifest("R10.49.17-snapshot")


@pytest.mark.parametrize("archive", list(receipt._GUIDED_CHUNKS))
def test_guided_chunk_substitution_cannot_enter_manifest(monkeypatch, archive):
    original = receipt._GUIDED_CHUNKS[archive]
    monkeypatch.setitem(receipt._GUIDED_CHUNKS, archive, (*original[:-1], "f" * 64))
    with pytest.raises(ValueError, match="목록"):
        receipt.pinned_manifest(receipt.GUIDED)
    assert sha256(receipt.pinned_manifest()).hexdigest() == receipt.MANIFEST_SHA256


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    """Replace only release constants. The production file reader runs for every fixture."""
    if os.name != "posix":
        pytest.skip("Publisher checks run on macOS and Ubuntu")
    base = tmp_path.resolve() / "수업 원본"
    specs, rows = [], []
    for audience, relative, _, _ in receipt._FILES:
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = path.name.encode("ascii")
        digest = sha256(payload).hexdigest()
        path.write_bytes(payload)
        specs.append((audience, relative, len(payload), digest))
        row = dict(name=path.name, release=receipt.RELEASE, audience=audience, size=len(payload), sha256=digest)
        rows.append(row)
    monkeypatch.setattr(receipt, "_FILES", tuple(specs))
    monkeypatch.setattr(receipt, "_SERVER", "")
    payload = dict(artifacts=rows, schema="autograde.delivery.v1", production_approved=False)
    raw = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("ascii")
    monkeypatch.setattr(receipt, "MANIFEST_SHA256", sha256(raw).hexdigest())
    return base, raw


def test_checked_files_are_independent_of_containing_path_and_extraneous_data(corpus, monkeypatch):
    base, raw = corpus
    (base / "SHA256SUMS").write_bytes(b"not a trust source")
    (base / "delivery.json").write_bytes(b"not a trust source")
    (base / "other.zip").write_bytes(b"not reviewed")
    assert receipt.manifest(base) == raw
    sibling = base.parent / "publisher"
    sibling.mkdir()
    monkeypatch.chdir(sibling)
    assert receipt.manifest(Path("..") / base.name) == raw


@pytest.mark.parametrize("name", receipt.PATHS)
def test_changed_same_size_files_rejected_even_with_supplied_hash(corpus, name):
    base, _ = corpus
    path = base / receipt.PATHS[name]
    changed = b"x" * path.stat().st_size
    path.write_bytes(changed)
    (path.parent / "SHA256SUMS").write_text(f"{sha256(changed).hexdigest()}  {name}\n")
    with pytest.raises(ValueError) as error:
        receipt.manifest(base)
    assert name in str(error.value)


@pytest.mark.parametrize("change", ["link", "hardlink", "directory-link", "root-link", "previous", "truncated", "folder"])
def test_unavailable_or_aliased_artifacts_are_not_accepted(corpus, change):
    base, _ = corpus
    path = base / receipt.PATHS["Autograde-Student-Bicycle.zip"]
    if change == "link":
        original = path.rename(base / path.name)
        path.symlink_to(original)
    elif change == "hardlink":
        os.link(path, base / path.name)
    elif change == "directory-link":
        folder = path.parent
        original = folder.rename(base / "original")
        folder.symlink_to(original, target_is_directory=True)
    elif change == "root-link":
        alias = base.parent / "redirect"
        alias.symlink_to(base, target_is_directory=True)
        base = alias
    elif change == "previous":
        folder = path.parents[2]
        folder.rename(folder.with_name(folder.name.replace("49.16", "49.15")))
    elif change == "truncated":
        path.write_bytes(b"")
    elif change == "folder":
        path.unlink()
        path.mkdir()
    with pytest.raises(ValueError):
        receipt.manifest(base)


def test_partial_receipt_cannot_be_issued_after_mismatched_readback(corpus, monkeypatch):
    base, _ = corpus
    reader = receipt.handoff._record

    def mismatch(path, pin, release):
        row = reader(path, pin, release)
        if path.name == "Autograde-Python-Institution-R10.49.16.zip":
            row["chunks"] = ["0" * 64]
        return row

    monkeypatch.setattr(receipt.handoff, "_record", mismatch)
    with pytest.raises(ValueError, match="항목"):
        receipt.manifest(base)
