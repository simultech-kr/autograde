"""The classroom proxy should travel with its libraries, never an installed prefix."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_proxy_runtime as proxy
finally:
    sys.path.pop(0)


def _otool(entries):
    return "path:\n" + "".join(f"\t{item} (compatibility version 1, current version 1)\n" for item in entries)


def test_link_graph_must_resolve_to_apple_or_a_specific_sibling():
    for name, expected in proxy.LINKS.items():
        proxy._check_links(name, _otool(expected))
        for unexpected in ("/opt/homebrew/lib/libssl.4.dylib", "@loader_path/../../shared/libssl.4.dylib",
                           "@rpath/unverified.dylib", "/usr/lib/unknown.dylib", proxy.SYSTEM):
            with pytest.raises(ValueError, match="라이브러리"):
                proxy._check_links(name, _otool([*expected, unexpected]))
        with pytest.raises(ValueError, match="라이브러리"):
            proxy._check_links(name, _otool(expected - {proxy.SYSTEM}))


@pytest.fixture
def mac(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    inputs = parent / "local-bottles"
    inputs.mkdir()
    monkeypatch.setattr(proxy, "INPUTS", inputs)
    monkeypatch.setattr(proxy.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(proxy.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(proxy.os, "geteuid", lambda: 501, raising=False)
    return parent / "proxy"


def test_never_overwrites_an_existing_target(mac):
    mac.write_bytes(b"existing")
    with pytest.raises(ValueError, match="새 시연"):
        proxy.stage(mac)
    assert mac.read_bytes() == b"existing"


def test_unpinned_bottle_fails_closed(mac):
    (proxy.INPUTS / "bad--nginx--1.31.10.arm64_sequoia.bottle.tar.gz").write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="nginx"):
        proxy.stage(mac)
    assert not mac.exists()


@pytest.mark.parametrize("problem", ["missing-notice", "extra-file", "bad-signature"])
def test_incomplete_or_unverified_runtime_is_never_published(mac, monkeypatch, problem):
    def parts(_, add):
        for item in sorted(proxy.NOTICES):
            if problem != "missing-notice" or not item.endswith("/LICENSE.txt"):
                add(item, b"notice")
        for name in proxy.LINKS:
            add(".local/nginx/" + name.replace("libexec/", "bin/"), b"native", name == "libexec/nginx")
        add(".local/nginx/commands/nginx", b"wrapper", True)
        if problem == "extra-file":
            add(".local/nginx/lib/../../../outside", b"bad")

    def verify(root):
        assert problem == "bad-signature"
        assert (root / "bin/nginx").read_bytes() == proxy.ENTRY
        raise ValueError("signature")

    monkeypatch.setattr(proxy.native, "libraries", parts)
    monkeypatch.setattr(proxy, "_verify", verify)
    with pytest.raises(ValueError, match="고지|목록|signature"):
        proxy.stage(mac)
    assert set(mac.parent.iterdir()) == {proxy.INPUTS}


@pytest.mark.skipif(platform.system() != "Darwin" or platform.machine() != "arm64"
                    or not proxy.INPUTS.is_dir(), reason="Uses reviewed Apple Silicon offline inputs")
def test_native_binary_remains_signed_and_runnable_after_copy_to_korean_path(tmp_path):
    root = tmp_path.resolve()
    dest = root / "new"
    info = proxy.stage(dest)
    moved = root / "교수자 실습"
    dest.rename(moved)
    assert info["production_approved"] is False and info["signature"] == "ad-hoc"
    assert proxy._verify(moved) == info["macos_targets"]
    assert all(not p.is_symlink() for p in moved.rglob("*"))
    assert info["sha256"] == {p.relative_to(moved).as_posix(): sha256(p.read_bytes()).hexdigest()
                              for p in moved.rglob("*") if p.is_file()}
    provenance = json.loads((moved / "notices/private-nginx/SOURCES.json").read_bytes())
    assert provenance["bottles"] == {k: v[0] for k, v in proxy.native.BOTTLES.items()}
    command = moved / info["executable"]
    probe = subprocess.run([command, "-v"], capture_output=True, check=True, timeout=10,
                           env={"PATH": "/usr/bin:/bin", "OPENSSL_CONF": "/invalid/openssl.cnf"})
    assert b"nginx/1.31.10" in probe.stderr
    for args in ([], ["-t"], ["-p", os.fspath(root)]):
        # Never fall back to the machine's own nginx config.
        assert subprocess.run([command, *args], cwd=root, timeout=10).returncode == 2
