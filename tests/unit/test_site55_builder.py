"""Scope the anonymous probe to the reviewed sources. No application or private files in the ZIP."""
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import build_site55 as kit


@pytest.mark.parametrize(("release", "expected"), [
    (55, "9a065a2e0d7b70dd233ab9ee3d822fcb096775d88ba7e2749177496895b2e5d6"),
    (56, "e0314545d4b6d9ec047fe80fa5d6a01ef8496b0699ea1018e9dde83aed568ebd"),
    (57, "044fa4d0d9fef7b26c8b5a593a43b0c006dd7afb70b80dd57d0254664332efb0"),
    (58, "41b4c4e33837e9a7038978281daf896e2ee12a3b4f1d874083ac160ee289e7f8"),
    (59, "85ddd35a509c3da6b0a234d877a432110003bcbd411f85bc5333f156a554b86b"),
    (60, "7d0f4dbdcc4d0fa5f3877403c3ba677b9f52d8cdd064da6cf413b66d12458ab2"),
    (61, "133489c21984c4d3901ed1857d192baaee0143fa42685c161c6ec22db2c3c29a"),
])
def test_reviewed_seat_releases_bind_tool_guide_and_receipt_version(tmp_path, release, expected):
    folder = tmp_path.resolve() / "seats"
    result = kit.build(folder, release=release)
    version = f"R10.49.{release}"
    stem = "Autograde-Seats-" + version
    assert result["release"] == version
    assert kit.digest((folder / (stem + ".zip")).read_bytes()) == expected
    assert kit.build(folder, check=True, release=release) == dict(result, rebuilt=True)
    with pytest.raises(ValueError):
        kit.build(folder, check=True, release=56 if release == 55 else 55)
    cli = (folder / (stem + ".pyz")).read_bytes()
    guide = (folder / "START.html").read_text(encoding="utf-8")
    assert kit.digest(cli) in guide and f'"release":"{version}"' in guide and stem + ".pyz" in guide
    with ZipFile(BytesIO(cli)) as z:
        assert f'VERSION = "{version}"' in z.read("scripts/site55/catalog.py").decode()
    assert kit.files() == kit.files(release=55)


def test_room_kit_contains_only_two_matching_guides_and_reviewed_sources():
    files = kit.files(release=61)
    version, app = kit.identify(61)
    cli = files[app]
    with ZipFile(BytesIO(files[app[:-4] + ".zip"])) as z:
        assert sorted(z.namelist()) == [app, "PAIR.html", "SHA256SUMS", "START.html"]
        assert all(z.read(name) == files[name] for name in z.namelist())
        sums = "".join(f"{kit.digest(files[name])}  {name}\n" for name in [app, "PAIR.html", "START.html"])
        assert files["SHA256SUMS"] == sums.encode()
    for guide in ("PAIR.html", "START.html"):
        assert all(s.encode() in files[guide] for s in (version, app, kit.digest(cli)))
    with ZipFile(BytesIO(cli)) as z, ZipFile(BytesIO(kit.program(release=60))) as pair:
        added = ["scripts/site61/" + name + ".py" for name in ("__init__", "receipt", "cli")]
        assert sorted(z.namelist()) == sorted(pair.namelist() + added)
        assert b"scripts.site61.cli" in z.read("__main__.py")
        for name in pair.namelist():
            if name not in ("__main__.py", "scripts/site55/catalog.py"):
                assert z.read(name) == pair.read(name)


@pytest.mark.parametrize("value", [True, None, 54, 55.0, "58", "59", 60.0, "60", 61.0, "61", 62, "R10.49.55"])
def test_unreviewed_seat_version_does_not_publish(tmp_path, value):
    folder = tmp_path.resolve() / "seats"
    with pytest.raises(ValueError):
        kit.build(folder, release=value)
    assert not folder.exists()


def test_portable_kit_is_exact_and_reproducible(tmp_path):
    folder = tmp_path.resolve() / "release"
    result = kit.build(folder)
    assert result["verified"] and not result["signed"] and not result["production_approved"]
    assert kit.build(folder, check=True) == dict(result, rebuilt=True)
    assert len(result["files"]) == 4
    with ZipFile(folder / f"Autograde-Seats-{kit.VERSION}.zip") as z:
        assert sorted(z.namelist()) == [kit.APPLICATION, "SHA256SUMS", "START.html"]
        for name in z.namelist():
            assert z.read(name) == (folder / name).read_bytes()
        cli = z.read(kit.APPLICATION)
        assert kit.digest(cli).encode() in z.read("START.html")
    with ZipFile(BytesIO(cli)) as z:
        names = {"__main__.py", "scripts/__init__.py", "autograde/__init__.py"}
        names.update(p.removeprefix("src/") for p in kit.SOURCES)
        names.update(f"scripts/site55/{k}.py" for k in ["__init__", "catalog", "cli", "receipt", "probe"])
        assert sorted(z.namelist()) == sorted(names)
        for name, pin in kit.SOURCES.items():
            assert kit.digest(z.read(name.removeprefix("src/"))) == pin


def test_changed_original_prevents_publication(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "release"
    monkeypatch.setitem(kit.SOURCES, "src/autograde/operations_probe.py", "0" * 64)
    with pytest.raises(ValueError):
        kit.build(folder)
    assert not folder.exists()


@pytest.mark.parametrize("case", ["inventory", "guide", "missing", "hardlink"])
def test_verify_without_overwrite(tmp_path, case):
    folder = tmp_path.resolve() / "release"
    kit.build(folder)
    if case == "inventory":
        (folder / "unexpected.json").write_text("private")
    elif case == "guide":
        p = folder / "START.html"
        p.write_bytes(b"X" + p.read_bytes()[1:])
    elif case == "hardlink":
        os.link(folder/kit.APPLICATION, tmp_path/"linked")
    else:
        (folder / kit.APPLICATION).unlink()
    before = {p: p.read_bytes() for p in folder.iterdir()}
    with pytest.raises(ValueError):
        kit.build(folder, check=True)
    with pytest.raises(ValueError):
        kit.build(folder)
    assert before == {p: p.read_bytes() for p in folder.iterdir()}


@pytest.mark.skipif(not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"), reason="Reviewed .55 media required")
def test_probe_transport_and_portal_contract_match_actual_server_contents():
    from scripts.build_station55 import source
    originals = source(Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]))
    with ZipFile(BytesIO(kit.program())) as z:
        for path in kit.SOURCES:
            if path.startswith("src/"):
                assert originals[path] == z.read(path.removeprefix("src/"))
