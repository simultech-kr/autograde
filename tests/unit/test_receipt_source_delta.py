"""Development-only replay. Synthetic files and a fresh, isolated Git archive."""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.maintenance import receipt_source_delta as delta


def _put(root, files):
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def _pins(files):
    return {name: delta.repo.digest(content) for name, content in files.items()}


def _select(monkeypatch, names):
    def snapshot(root, *, trial):
        assert trial
        selected = {n: (root / n).read_bytes() for n in names if delta.builder.deploy._source_name(n)}
        return _pins(selected), "local", True
    monkeypatch.setattr(delta.builder, "snapshot", snapshot)


def test_private_round_trip_from_457_files(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    checkout, media = base / "source", base / "media"
    original = {name: b"value = 1\n" for name in delta.CHANGES}
    original.update({f"web/fixture-{i}.txt": b"unmodified\n" for i in range(452)})
    original["scripts/example.sh"] = b"#!/bin/sh\n"
    _put(checkout, original)
    listing = delta.sums(_pins(original))
    repo = delta.repo
    monkeypatch.setattr(repo, "LIST_PIN", repo.digest(listing))
    _put(checkout, {repo.LIST: listing, "replay.py": b"# fixture\n", ".env": b"private input"})
    monkeypatch.setattr(delta.source, "SOURCE", checkout)
    monkeypatch.setattr(delta, "ROOT", checkout)
    _select(monkeypatch, original)
    fixture = base / "fixture"
    fixture.mkdir()
    monkeypatch.setattr(repo, "REFERENCE", repo.create(checkout, listing, fixture))
    contents = delta.source.contents((fixture / repo.BUNDLE).read_bytes(), listing)
    raw = delta.archive(contents)
    monkeypatch.setattr(delta.institution, "PRIVATE", repo.digest(raw))
    archive = media / Path(delta.source.NAME).stem / delta.source.NAME
    _put(archive.parent, {archive.name: raw})
    change = {name: b"value = 2\n" for name in delta.CHANGES}
    _put(checkout, change)
    output = base / "result"
    proof = delta.run(media, output)
    assert proof["passed"] and proof["scratch_removed"]
    assert proof["internal_only"] and not proof["production_approved"] and not proof["redistribution_approved"]
    assert proof["inputs"] == 457 and proof["unchanged"] == 453 and proof["development"] == 86
    assert proof["inputs_sha256"] == repo.digest(delta.sums(_pins(original | change)))
    assert proof["changes"] == {name: {"previous_sha256": repo.digest(original[name]), "sha256": repo.digest(body)}
                                for name, body in change.items()}
    assert proof == dict(json.loads((output / "verified.json").read_bytes()), scratch_removed=True)
    assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json", delta.NAME}
    saved = (output / delta.NAME).read_bytes()
    assert repo.digest(saved) == proof["sha256"]
    with ZipFile(BytesIO(saved)) as z:
        assert set(z.namelist()) == delta.CHANGES | {delta.MANIFEST}
        assert all(z.read(n) == data for n, data in change.items())
        assert json.loads(z.read(delta.MANIFEST))["changes"] == proof["changes"]
    assert saved == delta.archive({**change, delta.MANIFEST: delta.encode(
        delta._manifest(_pins(original), _pins(original | change)))})
    assert archive.read_bytes() == raw
    with pytest.raises(FileExistsError):
        delta.run(media, output)


@pytest.mark.parametrize("fault", ["fifth change", "unchanged", "missing", "link", "syntax", "added"])
def test_checkout_requires_exact_reviewed_changes(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    unchanged = "scripts/support.txt"
    key = sorted(delta.CHANGES)[0]
    old = {n: b"value = 1\n" for n in delta.CHANGES | {unchanged}}
    _put(root, old | {n: b"value = 2\n" for n in delta.CHANGES})
    names = set(old)
    if fault == "fifth change":
        _put(root, {unchanged: b"altered"})
    if fault == "unchanged":
        _put(root, {key: old[key]})
    if fault in ("missing", "link"):
        (root / key).unlink()
        if fault == "link":
            (root / key).symlink_to(root / sorted(delta.CHANGES)[1])
    if fault == "syntax":
        _put(root, {key: b"def broken(\n"})
    if fault == "added":
        names.add("src/new.py")
        _put(root, {"src/new.py": b"# added\n"})
    _select(monkeypatch, names)
    with pytest.raises((ValueError, OSError, SyntaxError)):
        delta._snapshot(root, _pins(old))


@pytest.mark.parametrize("fault", ["bytes", "extra", "manifest", "base"])
def test_reconstruction_refuses_substitution(tmp_path, fault):
    base = tmp_path.resolve()
    old = {name: b"before" for name in delta.CHANGES | {"extra.txt"}}
    _put(base, old)
    changed = {name: b"after" for name in delta.CHANGES}
    previous, current = _pins(old), _pins(old | changed)
    files = {**changed, delta.MANIFEST: delta.encode(delta._manifest(previous, current))}
    if fault == "bytes":
        files[sorted(changed)[0]] = b"wrong"
    if fault == "extra":
        files["../other.py"] = b"unrelated"
    if fault == "manifest":
        files[delta.MANIFEST] = b"{}"
    if fault == "base":
        _put(base, {"extra.txt": b"different"})
    with pytest.raises(ValueError):
        delta._reconstruct(base, base / "rebuild", delta.archive(files), previous, current)
    assert not (base / "other.py").exists()


def test_wrong_internal_archive_keeps_attempt_and_publishes_nothing(tmp_path):
    root = tmp_path.resolve()
    media = root / "media"
    _put(media / Path(delta.source.NAME).stem, {delta.source.NAME: b"unverified"})
    output = root / "result"
    with pytest.raises(ValueError):
        delta.run(media, output)
    assert [p.name.startswith("work-") for p in output.iterdir()] == [True]
