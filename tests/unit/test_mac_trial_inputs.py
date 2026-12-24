"""The build host fetches a fixed, resumable, hash-verified input set."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import fetch_mac_trial_inputs as inputs
finally:
    sys.path.pop(0)


def test_sources_only_contain_the_four_reviewed_upstreams():
    files = list(inputs.sources())
    assert len(files) == len({f[0] for f in files}) == 4
    assert files[0][1].startswith("https://github.com/astral-sh/python-build-standalone/releases/download/")
    for name, url, pin in files[1:]:
        assert name.endswith(".arm64_sequoia.bottle.tar.gz")
        assert url.startswith("https://ghcr.io/v2/homebrew/core/") and url.endswith("sha256:" + pin)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    resources = [(key, "https://example.invalid/" + key, sha256(key.encode()).hexdigest()) for key in ("a", "b")]
    monkeypatch.setattr(inputs, "sources", lambda: iter(resources))
    monkeypatch.setattr(inputs, "fetch", lambda *_: pytest.fail("unexpected network access"))
    return tmp_path / "cache"


def test_verify_is_read_only_and_existing_damage_is_never_replaced(sample):
    with pytest.raises(ValueError):
        inputs.prepare(sample, offline=True)
    assert not sample.exists()
    sample.mkdir()
    (sample / "a").write_bytes(b"do not discard")
    with pytest.raises(ValueError, match="SHA-256"):
        inputs.prepare(sample, offline=False)
    assert (sample / "a").read_bytes() == b"do not discard"


def test_partial_fetch_is_never_published_and_verified_files_are_reused(sample, monkeypatch):
    calls = []

    def fetch(url, target):
        calls.append(target.name)
        target.write_text("damaged" if calls == ["a", "b"] else target.name)

    monkeypatch.setattr(inputs, "fetch", fetch)
    with pytest.raises(ValueError, match="SHA-256"):
        inputs.prepare(sample, offline=False)
    assert list(sample.iterdir()) == [sample / "a"]
    inputs.prepare(sample, offline=False)
    inputs.prepare(sample, offline=True)
    assert calls == ["a", "b", "b"]


def test_linked_files_are_rejected_even_with_the_right_bytes(sample):
    sample.mkdir()
    other = sample.parent / "external"
    other.write_bytes(b"a")
    (sample / "a").symlink_to(other)
    with pytest.raises(ValueError, match="경로"):
        inputs.prepare(sample, offline=False)
    assert other.read_bytes() == b"a"
