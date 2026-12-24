"""Prove that building an instructor trial only reads the reviewed dependency set."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_trial as build
finally:
    sys.path.pop(0)


def test_isolated_builder_can_find_its_own_review_modules(tmp_path):
    (tmp_path / "mac_trial_notices.py").write_text("raise RuntimeError('wrong module')")
    subprocess.run([sys.executable, "-IB", str(Path(build.__file__).resolve()), "--help"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=15)


def fake_wheels(folder, monkeypatch):
    monkeypatch.setattr(build, "SERVER_WHEELS", ("python_multipart",))
    monkeypatch.setattr(build, "BROWSER", {"browser.whl": sha256(b"browser").hexdigest()})
    (folder / "browser.whl").write_bytes(b"browser")
    (folder / "private.zip").write_bytes(b"excluded")
    wheel = folder / "python_multipart-1.1-py3-none-any.whl"
    wheel.write_bytes(b"module")
    return wheel


def test_specific_project_version_and_sha_required(tmp_path, monkeypatch):
    wheel = fake_wheels(tmp_path, monkeypatch)
    pin = sha256(wheel.read_bytes()).hexdigest()
    lock = f"python-multipart==1.1 \\\n    --hash=sha256:{pin}\n"
    data = {}
    build.dependencies(tmp_path, lock, data.__setitem__)
    assert data == {"wheels/browser.whl": b"browser", f"wheels/{wheel.name}": b"module"}
    for changed in (lock.replace("==1.1", "==1.10"), lock.replace("python-multipart", "other"),
                    lock.replace(pin, "0" * 64) + f"other==1 --hash=sha256:{pin}"):
        with pytest.raises(ValueError):
            build.dependencies(tmp_path, changed, data.__setitem__)
    wheel.write_bytes(b"modified")
    with pytest.raises(ValueError):
        build.dependencies(tmp_path, lock, data.__setitem__)


def test_no_ambiguous_or_changed_browser_tools(tmp_path, monkeypatch):
    wheel = fake_wheels(tmp_path, monkeypatch)
    wheel.with_name("python_multipart-2-py3-none-any.whl").write_bytes(b"new")
    with pytest.raises(ValueError, match="한 개"):
        build.dependencies(tmp_path, "", lambda *_: None)
    (tmp_path / "browser.whl").write_bytes(b"unverified")
    with pytest.raises(ValueError, match="browser.whl"):
        build.dependencies(tmp_path, "", lambda *_: None)


def test_separate_carrier_verified_before_reading_any_server_input(tmp_path):
    carrier = tmp_path / "changed.zip"
    carrier.write_bytes(b"unreviewed archive")
    target = tmp_path / "trial.pyz"
    args = SimpleNamespace(release=tmp_path / "absent", carrier=carrier)
    with pytest.raises(ValueError, match="changed.zip"):
        build.write_payload(target, tmp_path, args)
    assert not target.exists()
    assert not (tmp_path / ".runtime").exists()


def test_native_dependency_must_be_verified_before_opening(tmp_path):
    path = tmp_path / "arbitrary--nginx--1.31.10.arm64_sequoia.bottle.tar.gz"
    path.write_bytes(b"not a tar file")
    with pytest.raises(ValueError, match="nginx"):
        build.libraries(tmp_path, lambda *_: pytest.fail("unverified data"))


def test_private_python_rejects_bad_archive_before_extraction(tmp_path, monkeypatch):
    monkeypatch.setattr(build.runtime.subprocess, "run", lambda *_a, **_k: pytest.fail("unverified extraction"))
    override = tmp_path / build.runtime.ARTIFACT
    with override.open("wb") as stream:
        stream.truncate(48432148)
    with pytest.raises(ValueError, match="SHA-256"):
        list(build.runtime.files(override))


def test_private_python_tree_requires_reviewed_notices_and_permissions(monkeypatch):
    runtime = build.runtime
    binary = runtime.RUNTIME + runtime.EXE
    notice = runtime.NOTICES + "licenses/LICENSE.cpython.txt"
    expected = {binary: ["a" * 64, True], notice: ["b" * 64, False]}
    monkeypatch.setattr(runtime, "TREE_SHA256", runtime.tree_digest(expected))
    runtime.verify({**expected, "wheels/independent": ["d" * 64, False]})
    for bad in ({binary: expected[binary]}, dict(expected, **{binary: ["a" * 64, False]}),
                dict(expected, **{runtime.RUNTIME + "unexpected": ["a" * 64, False]})):
        with pytest.raises(ValueError, match="전용 Python"):
            runtime.verify(bad)


def test_private_python_includes_offline_pip_but_not_sdk_test_or_global_packages():
    select = build.runtime.select
    assert select("bin/python3.12")
    assert select("lib/python3.12/ensurepip/_bundled/pip-26.3.1-py3-none-any.whl")
    for name in ("test/demo.py", "config-3.12-darwin/libpython.a", "site-packages/anything.py",
                 "lib-dynload/_tkinter.cpython-312-darwin.so", "tkinter/ttk.py", "test/file"):
        assert not select("lib/python3.12/" + name)
