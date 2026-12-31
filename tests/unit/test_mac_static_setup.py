"""Finder static-portal releases must not change the historical installer."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_static_setup as static
    from scripts import build_mac_trial_setup as original
finally:
    sys.path.pop(0)


def test_source_revisions_are_private_and_match_the_new_install_path(tmp_path):
    old = original.VERSION, original.BUILD, original.HERE, original.notices.verify
    first = static.finder(tmp_path / "a")
    second = static.finder(tmp_path / "b")
    assert first is not second and first.HERE != second.HERE
    assert (first.VERSION, first.BUILD) == ("10.49.4", "1049.4")
    assert first.notices.verify is static.verify
    for name in static.TEMPLATES:
        raw = (first.HERE / name).read_bytes()
        assert raw == (second.HERE / name).read_bytes()
        if name == "Setup.swift":
            assert raw == (original.HERE / name).read_bytes()
        else:
            assert raw.count(b'"10.49.4"') == raw.count(b'"1049.4"') == 1
            assert b"1049.2" not in raw and b"10.49.2" not in raw
    assert old == (original.VERSION, original.BUILD, original.HERE, original.notices.verify)


def test_source_change_cannot_be_silently_released(tmp_path, monkeypatch):
    monkeypatch.setitem(static.TEMPLATES, "SetupEngine.swift", "0" * 64)
    with pytest.raises(ValueError, match="SetupEngine.swift"):
        static.finder(tmp_path / "changed")


def test_mac_live_lesson_does_not_redirect_existing_finder_installs(tmp_path):
    current = static.finder(tmp_path / "live", release="10.49.7")
    older = static.finder(tmp_path / "old")
    assert (current.VERSION, current.BUILD) == ("10.49.7", "1049.7")
    for path in ("install.py", "SetupEngine.swift"):
        raw = (current.HERE / path).read_bytes()
        assert b'"10.49.7"' in raw and b'"1049.7"' in raw
        assert b'"1049.4"' in (older.HERE / path).read_bytes()
    assert current.notices.verify.keywords["release"] == "10.49.7"
    assert older.notices.verify is static.verify
    with pytest.raises(ValueError):
        static.finder(tmp_path / "unsupported", release="../other")
    assert not (tmp_path / "unsupported").exists()


@pytest.mark.parametrize("change", ["missing", "large", "symlink", "windows", "encrypted", "none"])
def test_check_bootstrap_metadata_before_static_verifier(change, monkeypatch):
    import scripts

    verifier = Mock()
    monkeypatch.setattr(scripts, "build_mac_static_trial", SimpleNamespace(verify=verifier), raising=False)
    item = ZipInfo(".local/python/bin/python3.12")
    item.create_system = 0 if change == "windows" else 3
    item.external_attr = (0o120600 if change == "symlink" else 0o100600) << 16
    item.file_size = (256 << 20) + 1 if change == "large" else 128
    item.flag_bits = int(change == "encrypted")
    archive = SimpleNamespace(infolist=lambda: [] if change == "missing" else [item])
    index = {item.filename: ["0" * 64, True]}
    if change == "none":
        static.verify(archive, index)
        verifier.assert_called_once_with(archive, index)
    else:
        with pytest.raises(ValueError, match="내장 Python"):
            static.verify(archive, index)
        verifier.assert_not_called()


def test_resume_setup_has_new_directory_and_never_rewrites_previous_profile(tmp_path):
    original = static.finder(tmp_path / "prior", release="10.49.7")
    current = static.finder(tmp_path / "new", release="10.49.8")
    assert (current.VERSION, current.BUILD) == ("10.49.8", "1049.8")
    assert current.notices.verify.keywords["release"] == "10.49.8"
    for path in ("install.py", "SetupEngine.swift"):
        raw = (current.HERE / path).read_bytes()
        assert b'"10.49.8"' in raw and b'"1049.8"' in raw and b'"10.49.7"' not in raw
        assert b'"1049.7"' in (original.HERE / path).read_bytes()
