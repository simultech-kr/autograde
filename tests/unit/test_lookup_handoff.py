"""Check the four offline handoff archives without installing or changing source media."""
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("The handoff verifier requires POSIX file metadata", allow_module_level=True)

from scripts import check_lookup_handoff as handoff
from scripts import build_lookup_continuity as continuity
from scripts.portal_update import lookup_install as release


CLASSROOM = "Autograde-Classroom-R10.49.62"
PRIOR = f"{CLASSROOM}-standard-ubuntu-amd64.zip"
REPLACEMENT = "Autograde-Replacement-R10.49.63.zip"
PINS = {
    PRIOR: "ef1dc5274065126ff646f5c6991dfbea32f0bb3e386115cad5f683ff05912778",
    release.UPDATE: release.DELIVERIES[release.UPDATE],
    REPLACEMENT: release.REPLACEMENT_ZIP_PIN,
    continuity.NAME: continuity.ARCHIVE_PIN,
}


@pytest.fixture(scope="module")
def media():
    source = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not source:
        pytest.skip("Supply the .62 classroom and all three .63 handoff archives")
    return Path(source).resolve(strict=True)


def verify(media, prior, *, edition="standard", target="ubuntu-amd64"):
    return handoff.check(media, prior, edition=edition, target=target)


def test_source_name_binds_the_reviewed_release_and_platform():
    assert handoff._source(Path(PRIOR), "standard", "ubuntu-amd64") == (PINS[PRIOR], 164690124)
    compact = Path("Autograde-Compact-standard-ubuntu-amd64.zip")
    assert handoff._source(compact, "standard", "ubuntu-amd64") == (
        "fa84836be9f0cbcda6ef473aa3f5a4f38559d80166981a968a05387dc99c0f7d", None)
    for invalid in (PRIOR.replace(".62", ".63"), PRIOR + ".bak", compact.name.replace("amd64", "arm64")):
        with pytest.raises(ValueError):
            handoff._source(Path(invalid), "standard", "ubuntu-amd64")


def test_exact_handoff_and_no_source_changes(media):
    previous = media / CLASSROOM / PRIOR
    originals = [previous, *(media / Path(name).stem / name for name in PINS if name != PRIOR)]

    def identity():
        return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                for s in (path.lstat() for path in originals)]

    before = identity()
    result = verify(media, previous)
    assert result == dict(checked=True, production_approved=False, signed=False, release="R10.49.63",
                          publisher_verified=False, installation_tested=False, restore_tested=False,
                          edition="standard", target="ubuntu-amd64", sha256=PINS,
                          bytes_checked=sum(row[2] for row in before))
    assert result["checked"] is True and result["production_approved"] is result["signed"] is False
    assert identity() == before


@pytest.mark.parametrize("edition,target", [
    ("google", "ubuntu-amd64"), ("standard", "ubuntu-arm64"), ("standard", "macos-arm64"),
    ("standard", "ubuntu-x64"), ("all", "ubuntu-amd64"),
])
def test_refuses_mismatched_or_unknown_profiles(media, edition, target):
    with pytest.raises(ValueError):
        verify(media, media / CLASSROOM / PRIOR, edition=edition, target=target)


@pytest.mark.parametrize("kind", ["hardlink", "symlink", "parent-link", "directory", "truncated"])
def test_prior_must_be_a_single_regular_file(media, tmp_path, monkeypatch, kind):
    root = tmp_path.resolve()
    candidate = root / PRIOR
    if kind == "hardlink":
        # Only link a tiny, private fixture. Linking the issued ZIP would change its metadata.
        other = root / "source"
        other.write_bytes(b"PK")
        os.link(other, candidate)
    elif kind == "symlink":
        candidate.symlink_to(media / CLASSROOM / PRIOR)
    elif kind == "parent-link":
        (root / "alias").symlink_to(media / CLASSROOM, target_is_directory=True)
        candidate = root / "alias" / PRIOR
    elif kind == "directory":
        candidate.mkdir()
    else:
        candidate.write_bytes(b"PK")
    if kind != "truncated":
        original = os.open

        def guarded(path, *args, **kwargs):
            if path == candidate or path == str(candidate):
                pytest.fail("A linked or nonregular archive was opened")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(os, "open", guarded)
    with pytest.raises(ValueError, match="Autograde-Classroom"):
        verify(media, candidate)


@pytest.mark.parametrize("name", [REPLACEMENT, continuity.NAME])
def test_changed_recovery_tool_rejected_even_when_length_matches(media, monkeypatch, name):
    regular = handoff._regular
    changed = []

    @contextmanager
    def corrupt_one(path):
        with regular(path) as (stream, size):
            if path.name != name:
                yield stream, size
                return
            # Keep the issued file and inode untouched, including the hard-link count.
            assert 0 < size < 6 << 20
            with BytesIO(stream.read()) as copy:
                copy.write(bytes([copy.getvalue()[0] ^ 1]))
                copy.seek(0)
                changed.append(path.name)
                yield copy, size

    monkeypatch.setattr(handoff, "_regular", corrupt_one)
    with pytest.raises(ValueError) as error:
        verify(media, media / CLASSROOM / PRIOR)
    assert changed == [name] and name in str(error.value)
