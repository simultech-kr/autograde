"""Synthetic npm origins and package matches. No registry, Git checkout or IDE needed."""
import base64
from hashlib import sha1, sha512
import importlib.util
import io
from pathlib import Path
import tarfile
import zipfile

import pytest

spec = importlib.util.spec_from_file_location("npm_proof",
    Path(__file__).resolve().parents[2] / "scripts/ide/verify_npm_origins.py")
proof = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proof)
npm = proof.npm

URL = "https://registry.npmjs.org/test/-/test-1.tgz"
MANIFEST = b'{"name":"test","version":"1","license":"MIT"}'


def tgz(extra="package/test.js", *, symlink=False):
    buf = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buf) as tar:
        for name, raw in [("package/package.json", MANIFEST), (extra, b"do not run")]:
            info = tarfile.TarInfo(name)
            if symlink and name == extra:
                info.type = tarfile.SYMTYPE
                info.linkname = "../../outside"
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    raw = buf.getvalue()
    integrity = " ".join(h.name + "-" + base64.b64encode(h.digest()).decode()
                         for h in [sha1(raw, usedforsecurity=False), sha512(raw)])
    return raw, dict(owner="test@1", integrity=integrity, source_sha256=npm.digest(raw))


def test_manifest_ownership_and_nested_dependencies(monkeypatch):
    lock = "extensions/ex/server/package-lock.json"
    record = dict(version="1", resolved=URL, integrity="sample")
    locks = {lock: {"node_modules/other/node_modules/test": record}}
    monkeypatch.setattr(npm, "PACKAGE_PINS", {"test@1": "1" * 64})
    path = "extensions/ex/server/node_modules/other/node_modules/test/example/package.json"
    child = npm.resolve(path, locks)
    assert child["lockfile"] == lock and child["source_path"] == "example/package.json"
    assert child["owner"] == "test@1"
    record["resolved"] = "https://example.org/not-allowed.tgz"
    with pytest.raises(ValueError):
        npm.resolve(path, locks)


@pytest.mark.parametrize("name", ["package/../test", "package/x//a", "other/name", "package/package.json",
                                   "package/./same", "package/x\\y", "package/link"])
def test_reject_unsafe_or_ambiguous_packages(name):
    raw, source = tgz(name, symlink=name.endswith("link"))
    with pytest.raises(ValueError, match="구성 오류"):
        npm.unpack(raw, source)


def test_both_integrity_values_and_independent_pin_required():
    raw, source = tgz()
    hashes, texts, package = npm.unpack(raw, source)
    assert texts == {"package.json": MANIFEST}
    assert package["name"] == "test" and hashes["test.js"] == npm.digest(b"do not run")
    a, b = source["integrity"].split()
    for bad in (a, "sha1-AAAA " + b, a + " sha512-AAAA"):
        with pytest.raises(ValueError):
            npm.unpack(raw, dict(source, integrity=bad))
    for bad in (dict(source, owner="other@1"), dict(source, source_sha256="0" * 64)):
        with pytest.raises(ValueError):
            npm.unpack(raw, bad)


def test_cache_does_not_fetch_or_repair_unknown_bytes(tmp_path, monkeypatch):
    raw, source = tgz()
    pin = source["source_sha256"]
    cached = tmp_path / (pin + ".tgz")
    monkeypatch.setattr(npm.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected fetch"))
    with pytest.raises(ValueError, match="--fetch"):
        npm.cached(tmp_path, pin, URL, False)
    for bad in (URL.replace("https:", "http:"), URL.replace("test/", "../"),
                "https://raw.githubusercontent.com/sample/project/main/LICENSE"):
        with pytest.raises(ValueError):
            npm.cached(tmp_path, pin, bad, True)
    cached.write_bytes(raw)
    assert npm.cached(tmp_path, pin, URL, False) == raw
    cached.write_bytes(b"wrong")
    with pytest.raises(ValueError):
        npm.cached(tmp_path, pin, URL, True)
    assert cached.read_bytes() == b"wrong"


def test_no_partial_download_published(tmp_path, monkeypatch):
    raw, source = tgz()
    def partial(cmd, **kwargs):
        assert cmd[0:2] == ["curl", "-q"] and "--location" not in cmd and cmd[-1] == URL
        return npm.subprocess.CompletedProcess(cmd, 0, stdout=raw[:-5])
    monkeypatch.setattr(npm.subprocess, "run", partial)
    with pytest.raises(ValueError):
        npm.cached(tmp_path, source["source_sha256"], URL, True)
    assert not list(tmp_path.iterdir())


def test_license_text_requires_complete_section_and_preserves_original_bytes():
    assert npm.readme_section(b"## License\n[MIT](LICENSE)") is None
    text = (b"## License\r\nCopyright\r\nPermission is hereby granted\r\n"
            b"THE SOFTWARE IS PROVIDED\r\nDEALINGS IN THE SOFTWARE.\r\n")
    assert npm.readme_section(b"unrelated\n" + text + b"[link]: unrelated\n") == text
    assert npm.readme_section(text[:55]) is None


@pytest.mark.parametrize("kind", ["tar.gz", "zip"])
def test_scan_ignores_separately_installed_children_and_checks_actual_file_bytes(tmp_path, kind):
    path = tmp_path / ("ide." + kind)
    root = "node_modules/test/"
    manifest = root + "package.json"
    entries = {manifest: MANIFEST, root + "test.js": b"modified", root + "new": b"extra",
               root + "node_modules/ignored/child": b"ignored"}
    if kind == "zip":
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in entries.items():
                archive.writestr("app/" + name, content)
    else:
        with tarfile.open(path, "w:gz") as archive:
            for name, content in entries.items():
                info = tarfile.TarInfo("app/" + name)
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
    files, texts = proof.scan(path, "app/", {root}, {manifest})
    assert texts == {manifest: MANIFEST}
    result = proof.compare(files[root], {"package.json": npm.digest(MANIFEST), "test.js": "0" * 64})
    assert result["installed"] == 3 and result["matched"] == result["changed"] == result["missing"] == 1
    assert result["differences"] == ["new", "test.js"]


def test_evidence_is_reproducible_and_does_not_overwrite(tmp_path):
    files = {"index.html": b"ok", "report.json": b"{}", "notices/demo.txt": b"notice"}
    a, b = tmp_path / "first", tmp_path / "second"
    assert proof.write_bundle(a, files) == proof.write_bundle(b, dict(reversed(list(files.items()))))
    with zipfile.ZipFile(a / proof.ZIP) as archive:
        for line in archive.read("SHA256SUMS").decode().splitlines():
            sha, file = line.split("  ")
            assert npm.digest(archive.read(file)) == sha
    with pytest.raises(ValueError):
        proof.write_bundle(a, {})
