"""Frozen installation records are independent of active deployments or newer receipts."""
import os
from pathlib import Path

import pytest

from scripts import check_portal_accounts as records

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX QA station")


def test_no_candidate_means_records_only(monkeypatch):
    monkeypatch.setattr(records, "check", lambda *_a, **_kw: pytest.fail("unexpected media access"))
    result = records.compare()
    assert result["records_match"] and result["candidate_checked"] is False
    assert not result["installed_now"] and result["production_approved"] is False
    assert result["source_commit"].startswith("6927bcf50145")
    prior = result["prior_installations"]
    assert set(prior) == {"standard", "google"}
    assert prior["standard"]["zip_sha256"] != prior["google"]["zip_sha256"]
    assert all((r["current"], r["prior_best"]) == (60, 100) for r in prior.values())


def test_requested_media_cannot_fall_back_to_records(monkeypatch):
    def reject(path, *, release):
        assert path == Path("/missing") and release == "6927bcf50145"
        raise ValueError("media")

    monkeypatch.setattr(records, "check", reject)
    with pytest.raises(ValueError, match="media"):
        records.compare(Path("/missing"))


@pytest.mark.parametrize("name", ["standard", "google", "candidate", "landing"])
@pytest.mark.parametrize("change", ["missing", "added-field", "swapped"])
def test_incomplete_or_different_trials_do_not_count(tmp_path, monkeypatch, name, change):
    folder = tmp_path.resolve()
    for file in records.PINS:
        if file == name and change == "missing":
            continue
        source = file
        if file == name and change == "swapped":
            source = "standard" if name != "standard" else "google"
        content = (records.RECORDS / (source + ".json")).read_bytes()
        if file == name and change == "added-field":
            content = content.replace(b"{", b'{"installed_now":true,', 1)
        (folder / (file + ".json")).write_bytes(content)
    monkeypatch.setattr(records, "RECORDS", folder)
    monkeypatch.setattr(records, "check", lambda *_a, **_kw: pytest.fail("unneeded media access"))
    with pytest.raises((OSError, ValueError)):
        records.compare(Path("/unused"))
