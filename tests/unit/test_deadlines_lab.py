"""Verify the released school guide, its executables and the actual files being shipped."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School delivery needs a POSIX build host", allow_module_level=True)

from scripts import build_deadlines_lab as lab
from scripts.classroom_accept import package as old
from scripts.school_intake import package as earlier
from test_deadlines_delivery import media

ARCHIVES = (lab.intake.ZIP, lab.intake.school.FOLDER + ".zip")
NAMES = {"tool/School-Intake.pyz", "tool/SHA256SUMS", "tool/START.html",
         "tool/lab/START.html", "tool/lab/Seat.pyz", "tool/lab/Lab.pyz"}


@pytest.fixture
def copies(tmp_path, media):
    folder = tmp_path.resolve() / "origin"
    folder.mkdir(mode=0o700)
    for name in ARCHIVES:
        (folder / name).write_bytes((media / name).read_bytes())
    return folder


def test_new_lab_uses_real_current_inputs_and_preserves_signed_receiver(copies, media):
    target = copies.parent / "kit.zip"
    assert lab.RELEASE == "3d1ca87cd4ba" and old.intake.RELEASE == "3405e7cc80d5"
    meta = lab.build(copies, target)
    assert meta == lab.build(copies, target, check=True) == lab.build(media, media / lab.ZIP, check=True)
    assert target.read_bytes() == (media / lab.ZIP).read_bytes()
    assert meta["intake_sha256"] == lab.intake.PIN and not meta["includes_order"]
    assert not meta["production_approved"] and not meta["redistribution_approved"]
    with ZipFile(target) as z, ZipFile(copies / lab.intake.ZIP) as prior:
        assert len(z.namelist()) == 6 and set(z.namelist()) == NAMES
        assert z.read("tool/School-Intake.pyz") == prior.read("tool/School-Intake.pyz")
        manifest = "".join(f"{sha256(z.read(f)).hexdigest()}  {f[5:]}\n"
                           for f in sorted(NAMES - {"tool/SHA256SUMS"}))
        assert z.read("tool/SHA256SUMS") == manifest.encode()
        assert b'href="lab/START.html"' in z.read("tool/START.html")
        for name in ("tool/START.html", "tool/lab/START.html"):
            page = z.read(name)
            for tag in ([b"style", b"script"] if "lab/" in name else [b"style"]):
                raw, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
                assert tag+b"-src 'sha256-"+b64encode(sha256(raw).digest())+b"'" in page
        assert lab.RELEASE.encode() in page and earlier.RELEASE.encode() not in page
        for edition, fingerprint in lab.MANIFESTS.items():
            assert fingerprint[:16].encode() in page and edition.encode() in page
        for task, _ in lab.site.TASKS:
            assert task.encode() in page
        assert b"autograde.classroom-review.v2" in page and b"autograde.classroom-practice.v1" in page
        assert b"localStorage" not in page and b"sessionStorage" not in page
        for cmd in ("Lab", "Seat"):
            raw = z.read("tool/lab/" + cmd + ".pyz")
            ident = sha256(raw).hexdigest()
            assert ident == meta[cmd.lower() + "_sha256"] and ident.encode() in page
            with ZipFile(BytesIO(raw)) as program:
                entry = "server" if cmd == "Lab" else "seat"
                module = program.read("scripts/classroom_accept/" + entry + ".py")
                assert lab.RELEASE.encode() in module and earlier.RELEASE.encode() not in module
                if cmd == "Seat":
                    assert set(program.namelist()) == set(old.CLIENT) | {
                        "scripts/classroom_accept/__init__.py","scripts/classroom_accept/seat.py","__main__.py"}
                else:
                    assert "current_site.py" in program.namelist()
                    assert lab.RELEASE.encode() in program.read("current_site.py")
    assert old.intake is earlier and old.intake.RELEASE == "3405e7cc80d5"


@pytest.mark.parametrize("name", ARCHIVES)
@pytest.mark.parametrize("mode", ("wrong", "linked", "hardlinked", "previous"))
def test_wrong_source_does_not_publish(copies, media, name, mode):
    source = copies / name
    if mode == "wrong":
        source.write_bytes(source.read_bytes() + b"changed")
    elif mode == "linked":
        source.symlink_to(source.rename(copies.parent / "other.zip"))
    elif mode == "hardlinked":
        os.link(source, copies.parent / "second.zip")
    else:
        source.write_bytes((media / name.replace(lab.RELEASE, earlier.RELEASE)).read_bytes())
    with pytest.raises(ValueError):
        lab.build(copies, copies / lab.ZIP)
    assert not (copies / lab.ZIP).exists()


@pytest.mark.parametrize("bad", ("alias", "used", "wrong_name", "source"))
def test_never_overwrite_or_follow(copies, bad):
    path = copies / lab.ZIP
    if bad == "alias":
        path.symlink_to(copies.parent / "missing")
    elif bad == "used":
        path.write_bytes(b"retain")
    elif bad == "wrong_name":
        path = copies / "different.zip"
    else:
        path = copies / ARCHIVES[0]
    expected = {p.name: ("link" if p.is_symlink() else p.read_bytes()) for p in copies.iterdir()}
    for check in (True,False):
        with pytest.raises((ValueError, FileNotFoundError)):
            lab.build(copies, path, check=check)
    assert expected == {p.name: ("link" if p.is_symlink() else p.read_bytes()) for p in copies.iterdir()}
    assert not (copies.parent / "missing").exists()


def test_current_tools_reject_unreviewed_inspector(copies):
    with ZipFile(copies / ARCHIVES[1]) as archive:
        raw = archive.read(lab.intake.school.FOLDER + "/site/Inspect.pyz")
    with pytest.raises(ValueError):
        lab.tools(raw + b"changed")


def test_recorded_installers_and_zip_are_the_ones_checked(media):
    record = json.loads((lab.ROOT/"docs/testing/assets/grade213/kit.json").read_text())
    assert record == lab.build(media, media/lab.ZIP,check=True)
