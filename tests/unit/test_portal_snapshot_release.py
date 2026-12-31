"""Review-only portal snapshots use explicit pins and never authorize installation."""
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import check_portal_snapshot as audit
from scripts import ubuntu_release
from test_check_portal_snapshot import fixture

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu and macOS review hosts")
REVIEW_ID = "6927bcf50145"


def test_review_pins_do_not_change_the_ubuntu_release_catalog():
    assert audit._snapshot(REVIEW_ID) == audit.Snapshot(
        revision="6927bcf50145497f8bf3361589fae29e3a448e67",
        candidate="523a7b0bf24ef63969effabb28772fc2a3ce2db4e0eb5cf1de5649638f994fa1",
        installation_files=482,
        inputs_sha256="95856d59f59b61140ed71174967a259d618c63d7599534ff247ed288144ff0b1",
    )
    with pytest.raises(ValueError):
        ubuntu_release.resolve(REVIEW_ID)


@pytest.mark.parametrize("release", [None, "", 0, ubuntu_release.DEFAULT, REVIEW_ID[:-1], audit.REVIEW.revision])
def test_unknown_or_ambiguous_release_is_refused_before_reading_media(monkeypatch, release):
    monkeypatch.setattr(audit.candidate, "verify", lambda *_: pytest.fail("read before release selection"))
    with pytest.raises(ValueError, match="검토판"):
        audit.check(Path("/unused"), release=release)


def test_no_fallback_and_independent_review_pins(tmp_path, monkeypatch):
    root, expected = fixture(tmp_path.resolve(), monkeypatch)
    assert audit.check(root) == audit.check(root, release="7b9bba1fb0d4") == expected
    with pytest.raises(ValueError):
        audit.check(root, release=REVIEW_ID)
    # Exercise the explicit review path with synthetic files only.
    previous = audit._snapshot(audit.FIRST_CLASS)
    pinned = replace(previous, inputs_sha256=expected["inputs_sha256"])
    monkeypatch.setattr(audit, "REVIEW", pinned)
    assert audit.check(root, release=REVIEW_ID) == expected
    monkeypatch.setattr(audit, "_inspect", lambda *_: pytest.fail("Git ran despite an inconsistent inventory"))
    for change in (dict(installation_files=482), dict(inputs_sha256="0" * 64), dict(revision="0" * 40)):
        monkeypatch.setattr(audit, "REVIEW", replace(pinned, **change))
        with pytest.raises(ValueError, match="검토판"):
            audit.check(root, release=REVIEW_ID)


@pytest.mark.skipif(sys.version_info[:2] != (3, 12), reason="isolated review CLI requires Python 3.12")
@pytest.mark.parametrize("options", [
    ["--release", REVIEW_ID, "--release", audit.FIRST_CLASS],
    ["--release", REVIEW_ID, "--release", REVIEW_ID],
    ["--release", ubuntu_release.DEFAULT],
    ["--rel", REVIEW_ID],
])
def test_cli_refuses_invalid_selection(tmp_path, options):
    result = subprocess.run(
        [sys.executable, "-ISB", audit.__file__, "--candidate", str(tmp_path.resolve()), *options],
        capture_output=True, timeout=15, check=False,
    )
    assert result.returncode == 2 and result.stderr and not result.stdout
