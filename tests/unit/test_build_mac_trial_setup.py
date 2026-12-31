"""Mac Finder packaging must reject unreviewed inputs and publish atomically."""
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import runpy
import shutil
from struct import pack
import sys
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_trial_setup as setup
finally:
    sys.path.pop(0)


ICON = b"icns\x00\x00\x00\x0cdata"
PRIVATE = ".local/python/bin/python3.12"
SERVER = b"synthetic server"


@pytest.fixture(autouse=True)
def test_tree(monkeypatch):
    monkeypatch.setattr(setup.runtime, "TREE_SHA256", setup.runtime.tree_digest(
        {PRIVATE: [sha256(b"private").hexdigest(), True]}))


def test_finder_and_isolated_checks_target_the_same_release_as_the_installer():
    engine = (setup.HERE / "SetupEngine.swift").read_text()
    assert f'static let version = "{setup.VERSION}"' in engine
    assert f'static let build = "{setup.BUILD}"' in engine
    pytest.importorskip("pwd", reason="Mac setup checks use POSIX user accounts")
    for script in ("check_mac_trial_setup.py", "check_mac_trial_first_install.py"):
        check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "isolated" / script))
        assert (check["VERSION"], check["BUILD"], check["INSTALL"]) == (
            setup.VERSION, setup.BUILD, setup.install.INSTALL_DIR)


def payload(path, *, version=setup.VERSION, build=setup.BUILD, extra=b"", corrupt=False, icon=ICON, private=b"private"):
    info = dict(CFBundleShortVersionString=version, CFBundleVersion=build, LSMinimumSystemVersion="15.0", CFBundleIconFile="Class.icns",
                CFBundleIdentifier="kr.simultech.autograde.python.trial", CFBundleExecutable="AutogradeTrial")
    parts = {setup.CLASS + "Info.plist": plistlib.dumps(info), setup.CLASS + "Resources/Class.icns": icon,
             setup.CLASS + "MacOS/AutogradeTrial": b"executable", ".local/" + setup.install.GRADER: b"grader",
             setup.notices.SERVER_WHEEL: SERVER}
    if private is not None:
        parts[PRIVATE] = private
    index = json.dumps({k: [sha256(v).hexdigest(), v == b"executable" or k == PRIVATE]
                        for k, v in parts.items()}).encode()
    entry = (setup.HERE / "install.py").read_bytes()
    with ZipFile(path, "x") as out:
        out.writestr("__main__.py", entry.replace(setup.install.INDEX.encode(), sha256(index).hexdigest().encode()) + extra)
        out.writestr("index.json", index)
        for name, content in parts.items():
            out.writestr(name, b"wrong" if corrupt and content == b"grader" else content)
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def builder(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "platform", SimpleNamespace(
        machine=lambda: "arm64", system=lambda: "Darwin", mac_ver=lambda: ("27.2.1", "", "")))
    monkeypatch.setattr(setup, "sys", SimpleNamespace(version_info=(3, 12)))
    source = tmp_path / "offline installer.pyz"
    return source, payload(source), tmp_path / "new package.zip"


def test_original_icon_and_independent_digest_required(builder, monkeypatch):
    path, pin, _ = builder
    with pytest.raises(ValueError, match="서버 패키지"):
        setup.reviewed_icon(path, pin)
    monkeypatch.setitem(setup.notices.WHEEL_PINS, setup.VERSION, sha256(SERVER).hexdigest())
    with pytest.raises(ValueError, match="고지"):
        setup.reviewed_icon(path, pin)
    with patch.object(setup.notices, "verify") as verified:
        assert setup.reviewed_icon(path, pin) == ICON
        verified.assert_called_once()
    with pytest.raises(ValueError, match="SHA-256"):
        setup.reviewed_icon(path, "0" * 64)


def test_classroom_branch_never_accepts_a_self_attested_parent(builder):
    path, pin, _ = builder
    with pytest.raises(ValueError, match="SHA-256"):
        setup.reviewed_icon(path, pin, classroom_source=path)


@pytest.mark.parametrize("kwargs, text", [
    ({"private": None}, "전용 Python"), ({"private": b"substitute"}, "전용 Python"),
    ({"version": "10.41.1"}, "버전"), ({"version": "10.46.0"}, "버전"), ({"version": "10.46.1"}, "버전"), ({"version": "10.47.0"}, "버전"),
    ({"version": "10.49.0"}, "버전"), ({"build": "1049.0"}, "버전"),
    ({"extra": b"\nraise SystemExit(7)"}, "프로그램"),
    ({"corrupt": True}, "내용"), ({"icon": b"icns"}, "아이콘"),
])
def test_rejects_changed_payload_even_with_recomputed_outer_digest(tmp_path, kwargs, text):
    path = tmp_path / "changed.pyz"
    pin = payload(path, **kwargs)
    with pytest.raises((ValueError, setup.install.InstallationError), match=text):
        setup.reviewed_icon(path, pin)


def test_no_unapproved_host_or_overwrite(builder):
    source, pin, output = builder
    with pytest.raises(ValueError, match="64자리"):
        setup.build(source, "123", output)
    with pytest.raises(ValueError, match="zip"):
        setup.build(source, pin, output.with_suffix(".app"))
    output.write_bytes(b"preserve")
    with pytest.raises(ValueError, match="zip"):
        setup.build(source, pin, output)
    assert output.read_bytes() == b"preserve"
    setup.platform.mac_ver = lambda: ("14.8", "", "")
    with pytest.raises(ValueError, match="macOS"):
        setup.build(source, pin, output.with_name("other.zip"))
    setup.platform.mac_ver = lambda: ("15.0", "", "")
    setup.platform.machine = lambda: "x86_64"
    with pytest.raises(ValueError, match="Apple Silicon"):
        setup.build(source, pin, output.with_name("other.zip"))


@pytest.mark.parametrize("change", ["digest", "payload", "signature", "source", "race", "target", "plist",
                                    "old_version", "old_build", "none"])
def test_only_verified_round_trip_can_be_published(builder, monkeypatch, change):
    source, pin, output = builder
    calls = []
    sources = output.parent / "sources"
    sources.mkdir()
    monkeypatch.setattr(setup, "HERE", sources)

    def assemble(stage, installer, expected, *, classroom_source=None):
        assert classroom_source is None
        assert (installer, expected) == (source, pin)
        contents = stage / setup.APP / "Contents"
        (contents / "Resources").mkdir(parents=True)
        (contents / "MacOS").mkdir()
        info = {"LSMinimumSystemVersion": "27.0" if change == "plist" else "15.0",
                "CFBundleShortVersionString": "10.49.0" if change == "old_version" else setup.VERSION,
                "CFBundleVersion": "1049.0" if change == "old_build" else setup.BUILD}
        for name, key in setup.SOURCES.items():
            (sources / name).write_text(name)
            info[key] = setup.digest(sources / name)
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        binary = contents / "MacOS" / setup.EXECUTABLE
        min_os = 27 if change == "target" else 15
        binary.write_bytes(pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 2, 1, 24, 0, 0)
                           + pack("<6I", 0x32, 24, 1, min_os << 16, 27 << 16, 0))
        binary.chmod(0o700)
        shutil.copyfile(source, contents / "Resources/Trial.pyz")
        (contents / "Resources/Trial.sha256").write_bytes(pin.encode())
        return contents.parent

    def run(tool, *args):
        if tool == "/usr/bin/ditto" and args[0] == "-c":
            assert "--keepParent" in args
            args[-1].write_bytes(b"archive")
            calls.append("pack")
        elif tool == "/usr/bin/ditto" and args[0] == "-x":
            dest = args[-1] / setup.APP
            shutil.copytree(args[-2].parent / setup.APP, dest)
            calls.append("unpack")
            if change in {"digest", "payload"}:
                name = "Trial.pyz" if change == "payload" else "Trial.sha256"
                (dest / "Contents/Resources" / name).write_bytes(b"bad")
            if change == "source":
                (sources / "SetupEngine.swift").write_text("changed")
        else:
            assert tool == "/usr/bin/codesign" and args[:2] == ("--verify", "--strict")
            calls.append("verify")
            if change == "signature":
                raise ValueError("signature")
            if change == "race":
                output.write_bytes(b"other")

    monkeypatch.setattr(setup, "assemble", assemble)
    monkeypatch.setattr(setup, "run", run)
    if change == "none":
        assert setup.build(source, pin, output) == sha256(b"archive").hexdigest()
        assert output.read_bytes() == b"archive"
    elif change == "race":
        with pytest.raises(FileExistsError):
            setup.build(source, pin, output)
        assert output.read_bytes() == b"other"
    else:
        with pytest.raises(ValueError):
            setup.build(source, pin, output)
        assert not output.exists()
    assert calls == ["pack", "unpack", "verify"]
    assert set(output.parent.iterdir()) <= {source, output, sources}
