"""Operator receives only their edition, matching offline tools and an intact installer."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import shutil
import stat
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("Institutional installer packaging uses POSIX file operations.", allow_module_level=True)

from scripts import build_service_kit as kit

MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS") or os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
             or kit.ROOT.parent / "output")


@pytest.fixture(scope="module")
def media():
    if not MEDIA.exists() and not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply maintenance trial media.")
    return MEDIA.resolve()


@pytest.mark.parametrize(("edition", "other"), [("standard", "google"), ("google", "standard")])
def test_one_edition_no_other_files(media, tmp_path, edition, other):
    out = tmp_path.resolve() / (kit.name(edition) + ".zip")
    result = kit.build(media, edition, out)
    assert result == kit.build(media, edition, out, verify=True)
    assert result["production_approved"] is False
    assert out.read_bytes() == (media / out.name).read_bytes()
    with ZipFile(out) as z:
        assert z.testzip() is None and len(z.infolist()) == 11
        prefix = kit.name(edition) + "/"
        for member in z.infolist():
            assert member.filename.startswith(prefix) and ".." not in Path(member.filename).parts
            assert stat.S_ISREG(member.external_attr >> 16)
        data = {name[len(prefix):]: z.read(name) for name in z.namelist()}
    assert len(data) == 11
    checks = data.pop("SHA256SUMS").decode().splitlines()
    assert checks == [sha256(data[key]).hexdigest() + "  " + key for key in sorted(data)]
    (installer,) = (k for k in data if k.endswith(".zip"))
    assert installer.endswith(f"/Autograde-Portal-{edition}.zip")
    assert data[installer] == (media / installer).read_bytes()
    assert data[f"{kit.update.FOLDER}/{kit.update.NAME}"] == kit.update.package()
    assert data[kit.rehearsal.NAME] == (media / kit.rehearsal.NAME).read_bytes()
    with ZipFile(BytesIO((media / (kit.check.NAME + ".zip")).read_bytes())) as checker:
        assert len(checker.namelist()) == 4
        for entry in checker.namelist():
            assert data[entry] == checker.read(entry)
    for key in ("Mac.html", "START.html"):
        text = data[key].decode()
        assert installer in text and kit.release.INSTALLERS[edition, 2] in text
        assert kit.release.INSTALLERS[other, 2] not in text and f"Portal-{other}.zip" not in text
        assert "check_grading.pyz" in text and "check_transfers.py" in text
    assert sha256(out.read_bytes()).hexdigest() == result["sha256"]
    with pytest.raises(ValueError):
        kit.build(media, edition, out)
    assert sha256(out.read_bytes()).hexdigest() == result["sha256"]


@pytest.mark.parametrize("change", ["missing", "mix", "extra", "tool", "link", "edition", "diagnostic"])
def test_no_unsafe_or_ambiguous_publication(tmp_path, media, change):
    tmp_path = tmp_path.resolve()
    names = ("Autograde-Portal-Review-81c570880dc0/candidate/portal/Autograde-Portal-standard.zip",
             kit.update.FOLDER + "/" + kit.update.NAME, kit.rehearsal.NAME, kit.check.NAME + ".zip")
    for key in names:
        target = tmp_path / key
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(media / key, target)
    out = tmp_path / (kit.name("standard") + ".zip")
    if change == "extra":
        (tmp_path / "student_roster.csv").write_bytes(b"private-marker")
        (tmp_path / "personal").symlink_to(media, target_is_directory=True)
        result = kit.build(tmp_path, "standard", out)
        assert result["sha256"] == sha256((media / out.name).read_bytes()).hexdigest()
        return
    if change == "missing":
        (tmp_path / names[0]).unlink()
    elif change == "mix":
        shutil.copyfile(media / names[0].replace("standard", "google"), tmp_path / names[0])
    elif change == "tool":
        (tmp_path / names[1]).write_bytes(b"replaced")
    elif change == "diagnostic":
        (tmp_path / names[3]).write_bytes(b"replaced")
    elif change == "link":
        (tmp_path / names[2]).unlink()
        (tmp_path / names[2]).symlink_to(media / names[2])
    with pytest.raises((ValueError, OSError)):
        kit.build(tmp_path, "google" if change == "edition" else "standard", out)
    assert not os.path.lexists(out)
    assert not list(tmp_path.glob(".service-*"))


def test_refuse_recheck_of_altered_zip(media, tmp_path):
    out = tmp_path.resolve() / (kit.name("google") + ".zip")
    original = (media / out.name).read_bytes()
    out.write_bytes(original[:-1])
    with pytest.raises(ValueError):
        kit.build(media, "google", out, verify=True)
    assert out.read_bytes() == original[:-1]
