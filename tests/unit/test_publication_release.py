"""A stored packaging check never extracts or runs a wheel, even on mismatch."""
from pathlib import Path
import json
import sys

import pytest

pytest.importorskip("pwd")
original = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_publication_release as check
finally:
    sys.path[:] = original


@pytest.mark.parametrize("change", ["ok", "edition", "files", "skipped", "pin", "removed", "temporary",
                                     "switched", "verified", "approved", "receipt", "extra"])
def test_replay_uses_verified_inputs_and_cleanup_receipts(tmp_path, monkeypatch, change):
    pin = "1" * 64
    source = tmp_path / "media"
    expected = {"standard": "a", "google": "b"}
    item = dict(passed=True, synthetic=True, production_approved=False, actual_google_signin=False,
                candidate_sha256=pin, editions=expected.copy(), temporary_file_bytes=100)
    outcome = dict(item, scratch_removed=True)
    if change == "edition":
        del outcome["editions"]["google"]
    elif change == "files":
        outcome["editions"]["standard"] = "old"
    elif change == "skipped":
        outcome["passed"] = False
    elif change == "pin":
        outcome["candidate_sha256"] = "2" * 64
    elif change == "removed":
        outcome["scratch_removed"] = 1
    elif change == "temporary":
        item["temporary_file_bytes"] = outcome["temporary_file_bytes"] = True
    elif change == "switched":
        outcome["editions"] = dict(google="a", standard="b")
    elif change == "verified":
        item["synthetic"] = False
    elif change == "approved":
        item["production_approved"] = outcome["production_approved"] = True
    elif change == "receipt":
        item["temporary_file_bytes"] += 1
    elif change == "extra":
        outcome["private"] = True
    for name, entry in (("verified", item), ("summary", outcome)):
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(entry))
        path.chmod(0o600)

    def examine(path, digest, scratch):
        assert path == source and digest == pin and scratch is None
        return expected

    monkeypatch.setattr(check, "examine", examine)
    if change == "ok":
        check.replay(source, pin, tmp_path)
    else:
        with pytest.raises(ValueError):
            check.replay(source, pin, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["summary.json", "verified.json"]


def test_examine_receipts_never_extracts_or_executes_a_wheel(tmp_path, monkeypatch):
    calls = []
    pin = "3" * 64
    meta = dict(trial=True, production_approved=False, source_commit="release",
                editions={k: dict(zip_sha256=k) for k in check.candidate.EDITIONS})
    monkeypatch.setattr(check.candidate, "verify", lambda path, key: calls.append((path, key)))
    monkeypatch.setattr(check, "_read", lambda path, limit: json.dumps(meta))
    monkeypatch.setattr(check.release, "read_archive", lambda file, key: ({}, dict(
        edition=key, source_commit="release", wheel_sha256="wheel")))
    monkeypatch.setattr(check.release, "packaged_files", lambda *args: ({}, 2))
    monkeypatch.setattr(check.release, "_stage", lambda *args: pytest.fail("unexpected extraction"))
    monkeypatch.setattr(check.subprocess, "run", lambda *args, **kw: pytest.fail("unexpected process"))
    assert set(check.examine(tmp_path, pin, None)) == {"standard", "google"}
    assert calls == [(tmp_path, pin)] * 2
    assert not list(tmp_path.iterdir())
