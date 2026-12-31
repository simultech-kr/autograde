"""Test the Ubuntu transport ZIP with small stand-ins, never the operator's delivery."""
from hashlib import sha256
import os
from pathlib import Path
import stat
import sys
from zipfile import ZIP_STORED, ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import package_ubuntu_lab_4919 as package
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu and macOS packaging hosts")
LAB = b"synthetic operator helper"
HELP = "교수자 안내\n".encode()
HTML = "점검기 @@LAB_SHA@@ · 설치 @@SETUP_SHA@@ · 재확인 @@LAB_SHA@@"


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(package, "ROOT", root)
    monkeypatch.setattr(package.lab, "archive", lambda: LAB)
    for name, data in ((package.PAGE, HTML.encode()), (package.GUIDE, HELP)):
        path = root / name
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
    ops = root / "배포 원본" / "operations"
    for name in package.ORIGINALS:
        file = ops / name
        file.parent.mkdir(parents=True, exist_ok=True)
        data = b"synthetic-" + name.encode()
        file.write_bytes(data)
        monkeypatch.setitem(package.ready.PINS, name, (len(data), digest(data)))
    # Neither neighboring material nor a pre-existing helper should be copied.
    (ops / "Ubuntu-Lab.pyz").write_bytes(b"stale helper")
    (ops / "private.txt").write_bytes(b"do not copy")
    (ops / "offline/standard/macos-arm64.zip").write_bytes(b"not for Ubuntu")
    return ops, root / "Ubuntu 실습.zip"


def test_exact_seven_files_permissions_digests_and_deterministic_cli(source, tmp_path, monkeypatch, capsys):
    ops, out = source
    work = tmp_path.resolve() / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    args = ["--operations", "../배포 원본/operations"]
    package.main([*args, "--output", "../" + out.name])
    pin = digest(out.read_bytes())
    assert capsys.readouterr().out == f"{pin} {out.name}\n"
    info = out.stat()
    assert info.st_mode & 0o777 == 0o600 and info.st_nlink == 1
    with ZipFile(out) as z:
        entries = z.infolist()
        assert len(entries) == 7
        for item in entries:
            assert item.compress_type == ZIP_STORED
            assert item.external_attr >> 16 == stat.S_IFREG | 0o600
            assert item.create_system == 3 and item.date_time == (1980, 1, 1, 0, 0, 0)
        expected = {"GUIDE.md": HELP, "operations/Ubuntu-Lab.pyz": LAB,
                    "START.html": HTML.replace("@@LAB_SHA@@", digest(LAB)).replace(
                        "@@SETUP_SHA@@", digest((ops / package.ready.SETUP).read_bytes())).encode()}
        for path in ("Autograde-Python-Setup-R10.49.19.zip", "offline/standard/ubuntu-amd64.zip",
                     "offline/google/ubuntu-amd64.zip"):
            expected["operations/" + path] = (ops / path).read_bytes()
        expected["SHA256SUMS"] = "".join(f"{digest(expected[k])}  {k}\n" for k in sorted(expected)).encode()
        assert {item.filename: z.read(item) for item in entries} == expected
    os.utime(ops / package.ready.SETUP, (1, 1))
    package.main([*args, "--check", str(out)])
    assert capsys.readouterr().out == f"{pin} {out.name}\n"
    assert out.stat().st_ino == info.st_ino and out.stat().st_mtime_ns == info.st_mtime_ns
    second = work / "again.zip"
    assert package.build(ops, second) == pin
    assert out.read_bytes() == second.read_bytes()


@pytest.mark.parametrize("name", package.ORIGINALS)
@pytest.mark.parametrize("damage", ["same-size", "longer", "shorter", "missing", "symlink", "hardlink", "directory"])
def test_each_input_must_be_a_single_original_file(source, name, damage):
    ops, out = source
    path = ops / name
    raw = path.read_bytes()
    if damage == "same-size":
        path.write_bytes(b"!" + raw[1:])
    elif damage == "longer":
        path.write_bytes(raw + b"!")
    elif damage == "shorter":
        path.write_bytes(raw[:-1])
    elif damage == "missing":
        path.unlink()
    elif damage == "symlink":
        path.symlink_to(path.rename(path.with_suffix(".bak")))
    elif damage == "hardlink":
        os.link(path, path.with_suffix(".copy"))
    else:
        path.unlink()
        path.mkdir()
    before = set(out.parent.iterdir())
    with pytest.raises((ValueError, OSError)):
        package.build(ops, out)
    assert not out.exists() and before == set(out.parent.iterdir())


@pytest.mark.parametrize("link", ["operations", "offline", "edition", "out-folder", "out-file"])
def test_aliases_are_not_followed_in_either_mode(source, link):
    ops, out = source
    package.build(ops, out)
    original = out.read_bytes()
    if link == "out-file":
        out.symlink_to(out.rename(out.with_suffix(".original")))
    elif link == "out-folder":
        alias = out.parent / "out-link"
        alias.symlink_to(out.parent, target_is_directory=True)
        out = alias / out.name
    else:
        path = {"operations": ops, "offline": ops / "offline", "edition": ops / "offline/google"}[link]
        path.symlink_to(path.rename(path.with_name("backup")), target_is_directory=True)
    for check in (False, True):
        with pytest.raises((ValueError, OSError)):
            package.build(ops, out, check=check)
    assert out.read_bytes() == original


@pytest.mark.parametrize("bad", ["@@LAB_SHA@@", "@@SETUP_SHA@@", HTML + " @@OTHER@@"])
def test_unrenderable_start_page_never_publishes(source, bad):
    ops, out = source
    (package.ROOT / package.PAGE).write_text(bad)
    with pytest.raises(ValueError):
        package.build(ops, out)
    assert not out.exists()


def test_check_builds_from_current_sources_and_never_modifies_the_existing_file(source, monkeypatch):
    ops, out = source
    with pytest.raises(OSError):
        package.build(ops, out, check=True)
    assert not out.exists()
    package.build(ops, out)
    raw = out.read_bytes()
    with pytest.raises(FileExistsError):
        package.build(ops, out)
    with monkeypatch.context() as patch:
        patch.setattr(package.lab, "archive", lambda: b"candidate helper")
        with pytest.raises(ValueError):
            package.build(ops, out, check=True)
    assert out.read_bytes() == raw
    os.link(out, out.with_suffix(".backup"))
    with pytest.raises(ValueError):
        package.build(ops, out, check=True)
    out.with_suffix(".backup").unlink()
    changed = raw[:-1] + bytes([raw[-1] ^ 1])
    out.write_bytes(changed)
    with pytest.raises(SystemExit, match="2"):
        package.main(["--operations", str(ops), "--check", str(out)])
    assert out.read_bytes() == changed


def test_intervening_file_wins_and_private_staging_is_cleaned(source, monkeypatch):
    ops, out = source
    before = set(out.parent.iterdir())
    original = package.pack

    def collide(source, staged):
        original(source, staged)
        out.write_bytes(b"operator's file")
    monkeypatch.setattr(package, "pack", collide)
    with pytest.raises(FileExistsError):
        package.build(ops, out)
    assert out.read_bytes() == b"operator's file"
    assert before | {out} == set(out.parent.iterdir())


@pytest.mark.parametrize("options", [[], ["--out", "test.zip"], ["--output", "bad.pyz"],
                                      ["--output", "first.zip", "--check", "second.zip"]])
def test_cli_requires_one_explicit_zip_mode(source, monkeypatch, options):
    ops, out = source
    monkeypatch.chdir(out.parent)
    with pytest.raises(SystemExit, match="2"):
        package.main(["--operations", str(ops), *options])
    assert not list(out.parent.glob("*.zip"))
