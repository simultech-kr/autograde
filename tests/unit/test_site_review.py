"""The field checklist can change without changing the server, CLI or old review kit."""
import base64
import hashlib
from pathlib import Path
import re
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_site_review as site
finally:
    sys.path.pop(0)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def test_field_check_takes_exact_same_command_and_checksums(tmp_path):
    before = site.base.files()
    root = tmp_path / site.FOLDER
    new = site.build(root)
    assert new == site.build(root, check=True)
    assert new["production_approved"] is False and new["guide_revision"] == 2
    assert site.FOLDER != site.base.FOLDER
    assert site.base.files() == before
    assert site.PIN == digest(before[site.COMMAND])
    with zipfile.ZipFile(root.with_suffix(".zip")) as package:
        files = {x.name: x.read_bytes() for x in root.iterdir()}
        assert files.keys() == before.keys() == {"START.html", site.COMMAND, "SHA256SUMS"}
        assert files[site.COMMAND] == before[site.COMMAND]
        assert len(package.namelist()) == len(files)
        for name, data in files.items():
            assert package.read(site.FOLDER + "/" + name) == data
            if name != "SHA256SUMS":
                assert f"{digest(data)}  {name}\n".encode() in files["SHA256SUMS"]
        for tag in (b"style", b"script"):
            parts = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", files["START.html"], re.S)
            assert len(parts) == 1
            pin = base64.b64encode(hashlib.sha256(parts[0]).digest())
            assert b"'sha256-" + pin + b"'" in files["START.html"]
        js = files["START.html"].split(b"<script>")[1]
        old = before["START.html"].split(b"<script>")[1]
        assert js.split(b"const tool =")[1].split(b'set("command"')[0] == (
            old.split(b"const tool =")[1].split(b'set("command"')[0])
        assert js.split(b"function parse(raw)")[1].split(b"return row;")[0] == (
            old.split(b"function parse(raw)")[1].split(b"return row;")[0])


@pytest.mark.parametrize("name", ["START.html", site.COMMAND, "SHA256SUMS", "other", "zip"])
def test_review_cannot_accept_or_replace_modified_content(tmp_path, name):
    root = tmp_path / site.FOLDER
    site.build(root)
    item = root.with_suffix(".zip") if name == "zip" else root / name
    item.write_bytes(b"do not overwrite")
    for mode in (False, True):
        with pytest.raises((ValueError, OSError)):
            site.build(root, check=mode)
        assert item.read_bytes() == b"do not overwrite"


def test_field_tool_never_creates_missing_kit_during_verification(tmp_path):
    root = tmp_path / site.FOLDER
    with pytest.raises((ValueError, OSError)):
        site.build(root, check=True)
    assert list(tmp_path.iterdir()) == []


def test_prior_generation_stays_verifiable(tmp_path):
    old = tmp_path / site.base.FOLDER
    receipt = site.base.build(old)
    with pytest.raises(ValueError):
        site.build(old)
    assert site.base.build(old, check=True) == receipt
    assert receipt["zip_sha256"] == "737379f0400cd299c7a04933bb3f3a55176e2d90b3059e21688fba1bf39d6363"
