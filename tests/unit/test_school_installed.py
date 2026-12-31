"""Pack only the checked school reader and six matched installation references."""
from base64 import b64decode, b64encode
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
    pytest.skip("School server packer requires POSIX", allow_module_level=True)

from scripts import build_school_installed as kit


@pytest.fixture(scope="module")
def media():
    source = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    path = Path(source or kit.ROOT.parent / "output").resolve()
    if not source and not (path / (kit.school.FOLDER + ".zip")).is_file():
        pytest.skip("Use the original release media")
    return path


@pytest.fixture(scope="module")
def files(media):
    return kit.files(media)


def test_only_main_changed(media, files):
    with ZipFile(BytesIO(kit._inspector(media))) as old, ZipFile(BytesIO(files[kit.PROGRAM])) as current:
        assert len(old.namelist()) == 21
        assert old.namelist() == current.namelist()
        assert [n for n in old.namelist() if old.read(n) != current.read(n)] == ["__main__.py"]
        assert current.read("__main__.py") == (kit.RESOURCES / "command.py").read_bytes()
        assert kit.VERSION.encode() in current.read("selections.py") or kit.VERSION.encode() in current.read("current_site.py")


def test_csp_pins_and_profiles(files):
    page = files["START.html"]
    for tag in (b"style", b"script"):
        body, = re.findall(b"<"+tag+b">(.*?)</"+tag+b">", page, re.S)
        assert b"sha256-"+b64encode(sha256(body).digest()) in page
    assert b"connect-src 'none'" in page and b"/* MODEL */" not in page
    data = json.loads(b64decode(page.split(b'<template id="packet">')[1].split(b"</template>")[0], validate=True))
    assert data["release"] == kit.VERSION and data["tool"] == kit.digest(files[kit.PROGRAM])
    assert data["expected"].keys() == data["catalogue"]["profiles"].keys() and len(data["expected"]) == 6
    for key, item in data["expected"].items():
        props = {row["name"]: row["value"] for row in item["metadata"]["properties"]}
        assert props["autograde:release"] == kit.VERSION
        assert key == props["autograde:edition"] + "-" + props["autograde:target"]


@pytest.mark.parametrize("what", ["school", "inspector", "selection", "model"])
def test_refuse_unreviewed_inputs(monkeypatch, media, what):
    original = kit._read

    def changed(path, limit):
        data = original(path, limit)
        if what == "school" and path.suffix == ".zip" or what == "inspector" and path.name == "Inspect.pyz":
            return data + b" "
        if what == "model" and path.name == "index.js":
            return data.replace(b"/* MODEL */", b"")
        return data

    monkeypatch.setattr(kit, "_read", changed)
    if what == "selection":
        monkeypatch.setattr(kit.inputs.sources, "select", lambda *_: {})
    with pytest.raises(ValueError):
        if what == "model":
            kit.page({}, "")
        else:
            kit.application(media)


def test_atomic_create_and_check(tmp_path, monkeypatch, files):
    root = tmp_path.resolve()
    monkeypatch.setattr(kit, "files", lambda *a, **kw: files)
    result = kit.run(root, check=False)
    assert result == kit.run(root, check=True)
    assert not result["production_approved"] and not result["document_signed"]
    path = root / kit.ZIP
    with pytest.raises(ValueError):
        kit.run(root, check=False)
    assert kit.digest(path.read_bytes()) == result["zip_sha256"]
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.run(root, check=True)
    assert path.read_bytes() == b"changed" and list(root.iterdir()) == [path]


@pytest.mark.parametrize("case", ["symlink", "alias", "wrong-name", "inside-school", "missing-parent"])
def test_invalid_destination_stops_before_packaging(tmp_path, monkeypatch, case):
    root = tmp_path.resolve()
    media = root / "media"
    media.mkdir()
    folder = media / kit.school.FOLDER
    folder.mkdir()
    output = root / kit.ZIP
    if case == "symlink":
        output.symlink_to(media / "missing")
    elif case == "alias":
        (root / "alias").symlink_to(media)
        output = root / "alias" / kit.ZIP
    elif case == "wrong-name":
        output = media / "test.zip"
    elif case == "inside-school":
        output = folder / kit.ZIP
    else:
        output = root / "missing" / kit.ZIP
    monkeypatch.setattr(kit, "files", lambda *a, **kw: pytest.fail("read inputs too early"))
    with pytest.raises(ValueError):
        kit.run(media, check=False, output=output)
    assert list(media.iterdir()) == [folder] and not list(folder.iterdir())
