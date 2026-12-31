"""Offline tests for the additional Mac notice evidence, using synthetic inputs."""
from io import BytesIO
import json
import os
from pathlib import Path
import plistlib
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_notice_inputs as notices
finally:
    sys.path.pop(0)


def test_trace_is_bound_to_the_existing_font_build():
    receipt = notices.font.read_receipt()
    module = receipt["modules"]["@next/font"]["files"]
    assert module["dist/fontkit/index.js"] == notices.lineage.FILES["fontkit"]["index.js"]
    assert receipt["compiler"] == "@vercel/ncc@0.38.4"
    assert receipt["packages"]["brotli@1.3.3"]["integrity"].startswith("sha512-")
    assert len(notices.lineage.NOTICES) == 5


@pytest.fixture(params=["10.49.0", "10.49.2"])
def evidence(tmp_path, monkeypatch, request):
    installed = tmp_path.resolve() / "installed"
    checker = notices.lineage.tool.original
    shelf = checker.notices
    release = request.param
    pair = shelf.publication([], {}, release=release)
    (installed / "notices").mkdir(parents=True)
    for name in (shelf.CATALOG, shelf.SBOM):
        (installed / name).write_bytes(pair[name])
    pins = checker.integrated_pins()
    pins[release] = (notices.digest(pair[shelf.CATALOG]), notices.digest(pair[shelf.SBOM]), *pins[release][2:])
    monkeypatch.setattr(checker, "integrated_pins", lambda: pins)
    info = installed / "Autograde Python.app/Contents/Info.plist"
    info.parent.mkdir(parents=True)
    info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": release}))
    wheel = installed / shelf.SERVER_WHEEL
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(release.encode())
    monkeypatch.setitem(shelf.WHEEL_PINS, release, notices.digest(wheel.read_bytes()))
    modules = installed / notices.font.versions.ROOT / "node_modules"
    expected = {}
    for number, name in notices.lineage.NOTICES.items():
        folder = modules if number == 65 else modules / "next/dist/compiled"
        folder /= "@next/font/dist/fontkit" if name == "fontkit" else name
        folder.mkdir(parents=True)
        expected[name] = {fn: notices.digest(fn.encode()) for fn in notices.lineage.FILES[name]}
        for fn in expected[name]:
            (folder / fn).write_bytes(fn.encode())
    monkeypatch.setattr(notices.lineage, "FILES", expected)
    files = {"Apache-2.0.txt": b"synthetic"}
    raw = json.dumps({"file_sha256": {k: notices.digest(v) for k, v in files.items()}}).encode()
    monkeypatch.setattr(notices, "REPORT", notices.digest(raw))
    monkeypatch.setattr(notices, "collect", lambda: {**files, "evidence.json": raw})
    target = tmp_path.resolve() / "report"
    assert notices.run(installed, target, verify=False) == release
    monkeypatch.setattr(notices, "collect", lambda: pytest.fail("unexpected collection"))
    return installed, modules, target


def test_verification_offline_and_write_protection(evidence):
    installed, _, target = evidence
    notices.run(installed, target, verify=True)
    with pytest.raises(FileExistsError):
        notices.run(installed, target, verify=False)
    with pytest.raises(ValueError):
        notices.run(installed, installed / "notices/extra", verify=False)
    assert not (installed / "notices/extra").exists()


@pytest.mark.parametrize("changed", ["catalog", "sbom", "plist", "wheel"])
def test_file_matches_do_not_authorize_another_mac_release(evidence, changed):
    installed, _, target = evidence
    shelf = notices.lineage.tool.original.notices
    if changed == "plist":
        info = installed / "Autograde Python.app/Contents/Info.plist"
        current = plistlib.loads(info.read_bytes())["CFBundleShortVersionString"]
        other = "10.49.0" if current == "10.49.2" else "10.49.2"
        info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": other}))
    else:
        name = {"catalog": shelf.CATALOG, "sbom": shelf.SBOM, "wheel": shelf.SERVER_WHEEL}[changed]
        (installed / name).write_bytes(b"changed")
    with pytest.raises(ValueError):
        notices.run(installed, target, verify=True)


@pytest.mark.parametrize("changed", ["report", "extra", "absent", "content", "alias", "hardlink",
                                     "client-only", "compiled/client-only", "compiled/server-only",
                                     "compiled/unistore", "compiled/@next/font/dist/fontkit"])
def test_verification_rejects_incomplete_or_mismatched_evidence(evidence, changed):
    installed, modules, target = evidence
    file = target / "Apache-2.0.txt"
    if changed == "report":
        (target / "evidence.json").write_bytes(b"{}")
    elif changed == "extra":
        (target / "extra").touch()
    elif changed == "absent":
        file.unlink()
    elif changed == "content":
        file.write_bytes(b"substitute")
    elif changed == "alias":
        original = file.rename(target.parent / "original")
        file.symlink_to(original)
    elif changed == "hardlink":
        os.link(file, target.parent / "copy")
    else:
        base = modules / "next/dist" if changed.startswith("compiled") else modules
        next((base / changed).iterdir()).write_bytes(b"changed")
    with pytest.raises(ValueError):
        notices.run(installed, target, verify=True)


def package(version, include):
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        parts = {"package.json": json.dumps(dict(version=version, name="unistore", license="MIT")).encode(),
                 "README.md": b"https://oss.ninja/mit/developit"}
        if include:
            parts["LICENSE"] = b"historical only"
        for name, payload in parts.items():
            info = tarfile.TarInfo("package/" + name)
            info.size = len(payload)
            tar.addfile(info, BytesIO(payload))
    return data.getvalue()


@pytest.mark.parametrize("changed", ["none", "missing", "added", "pin"])
def test_history_does_not_assign_an_older_license_to_a_new_version(monkeypatch, changed):
    payloads = {v: package(v, (v == "3.0.3" and changed != "missing") or
                           (v == "3.4.1" and changed == "added")) for v in notices.UNISTORE}
    monkeypatch.setattr(notices, "UNISTORE", {v: notices.digest(b if changed != "pin" else b"x")
                                             for v, b in payloads.items()})
    monkeypatch.setattr(notices.sources, "_fetch", lambda url: payloads[url.rsplit("-", 1)[1].removesuffix(".tgz")])
    files = {}
    if changed == "none":
        rows = notices.history(files)
        assert [row["license_file"] for row in rows] == [True, False, False]
        assert files == {"unistore-3.0.3-historical-LICENSE.txt": b"historical only"}
    else:
        with pytest.raises(ValueError):
            notices.history(files)
