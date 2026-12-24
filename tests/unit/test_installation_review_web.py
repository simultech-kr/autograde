"""No production packages, npm commands or network needed."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution servers run on POSIX")
audit = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/installation_review/web.py"))
inspect = audit["inspect"]
MODULE = "node_modules"
NESTED = f"{MODULE}/@group/tool/{MODULE}/lib"
INTEGRITY = "sha512-" + b64encode(b"n" * 64).decode()


def encode(obj):
    return json.dumps(obj).encode()


def record(name, **fields):
    return dict(version="1.0.0", license="MIT", integrity=INTEGRITY,
                resolved=f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-1.0.0.tgz", **fields)


def install(path, name, version="1.0.0"):
    path.mkdir(parents=True, exist_ok=True)
    manifest = path / "package.json"
    manifest.write_bytes(encode(dict(name=name, version=version, description="DO_NOT_EXPORT",
                                     scripts={"install": "exit 1"}, license="UNTRUSTED")))
    return manifest


@pytest.fixture
def site(tmp_path):
    root = tmp_path.resolve() / "web"
    project = {"dependencies": {"@group/tool": "1.0.0"}, "devDependencies": {"dev": "1.0.0"}}
    packages = {"": project,
                "node_modules/@group/tool": record("@group/tool"),
                "node_modules/dev": record("dev", dev=True),
                NESTED: record("lib"),
                "node_modules/extra": record("extra", optional=True)}
    install(root / MODULE / "@group/tool", "@group/tool")
    install(root / NESTED, "lib")
    install(root / MODULE / "dev", "dev")
    binaries = root / MODULE / ".bin"
    binaries.mkdir()
    (binaries / "tool").symlink_to("/missing")
    (root / MODULE / ".package-lock.json").write_text("{}")
    return root, encode(dict(lockfileVersion=3, packages=packages)), encode(project)


def test_correct_scoped_and_nested_package_manifest_hashes(site):
    root, _, _ = site
    rows = inspect(*site)
    assert [r["status"] for r in rows] == ["present", "present", "present", "optional_absent"]
    assert rows[1] == dict(path=NESTED, name="lib", version="1.0.0", dev=False, optional=False,
                           license="MIT", integrity=INTEGRITY, status="present",
                           manifest_sha256=sha256((root / NESTED / "package.json").read_bytes()).hexdigest())
    assert rows[2]["dev"] is True and rows[3]["optional"] is True and rows[3]["manifest_sha256"] is None
    assert all(text not in str(rows) for text in ("DO_NOT_EXPORT", "UNTRUSTED", "exit 1", str(root)))
    assert rows == inspect(*site)


def test_wrong_path_even_for_matching_name_and_version_and_anonymous_unknowns(site):
    root, _, _ = site
    (root / NESTED).rename(root / MODULE / "lib")
    install(root / MODULE / "@private/school-internal", "secret-name", "unreleased-version")
    install(root / MODULE / "dev", "dev", "unapproved-version")
    install(root / MODULE / "extra", "not-extra")
    rows = inspect(*site)
    assert [r["status"] for r in rows] == ["present", "missing", "mismatch", "mismatch", "unexpected", "unexpected"]
    assert rows[1]["manifest_sha256"] is None
    assert rows[2]["version"] == "1.0.0" and rows[3]["name"] == "extra"
    for i, row in enumerate(rows[-2:], 1):
        assert row["path"] == f"node_modules/unexpected-{i:04d}" and row["name"] == f"unexpected-{i:04d}"
        assert row["version"] == row["integrity"] == row["license"] == ""
        assert len(row["manifest_sha256"]) == 64
    for text in ("private", "school-internal", "secret-name", "unreleased-version", "unapproved-version", "not-extra"):
        assert text not in str(rows)


@pytest.mark.parametrize("path", [
    ".", "node_modules", "node_modules/@group", "node_modules/@group/tool",
    "node_modules/@group/tool/node_modules", NESTED, f"{NESTED}/package.json",
    "node_modules/.package-lock.json", "node_modules/.bin",
])
def test_symlink_at_each_level_is_rejected_before_use(site, path):
    root = site[0]
    target = root / path
    other = root.parent / "private"
    target.rename(other)
    target.symlink_to(other)
    with pytest.raises(ValueError) as failure:
        inspect(*site)
    assert "private" not in str(failure.value) and str(root) not in str(failure.value)


@pytest.mark.parametrize("case", ["missing", "hardlink", "fifo", "oversized", "duplicate", "not-object", "no-name"])
def test_directory_present_without_reliable_manifest_fails_closed(site, case):
    root = site[0]
    manifest = root / NESTED / "package.json"
    if case == "hardlink":
        (root.parent / "alias").hardlink_to(manifest)
    elif case == "oversized":
        manifest.write_bytes(manifest.read_bytes() + b" " * (1 << 20))
    elif case == "duplicate":
        manifest.write_bytes(b'{"name":"lib","name":"lib","version":"1.0.0"}')
    elif case == "not-object":
        manifest.write_bytes(b"[]")
    elif case == "no-name":
        manifest.write_bytes(b'{"version":"1.0.0"}')
    else:
        manifest.unlink()
        if case == "fifo":
            os.mkfifo(manifest)
    with pytest.raises(ValueError):
        inspect(*site)


@pytest.mark.parametrize("case", ["traversal", "direct", "registry", "sri", "flag", "orphan", "wrong-type"])
def test_lock_shape_is_checked_before_use(site, case):
    root, raw, project = site
    lock = json.loads(raw)
    packages = lock["packages"]
    if case == "traversal":
        packages["node_modules/../lib"] = packages.pop(NESTED)
    elif case == "direct":
        packages[""]["dependencies"]["@group/tool"] = "2.0.0"
    elif case == "registry":
        packages[NESTED]["resolved"] = "file:///tmp/local.tgz"
    elif case == "sri":
        packages[NESTED]["integrity"] = "sha512-bad"
    elif case == "flag":
        packages[NESTED]["dev"] = 1
    elif case == "orphan":
        packages["node_modules/missing/node_modules/lib"] = packages.pop(NESTED)
    elif case == "wrong-type":
        packages[NESTED]["version"] = []
    with pytest.raises(ValueError):
        inspect(root, encode(lock), project)


def test_manifest_replaced_mid_read_is_not_reported_as_present(site, monkeypatch):
    manifest = site[0] / NESTED / "package.json"
    saved = manifest.stat()
    original = os.read

    def change(fd, size):
        if os.path.samestat(saved, os.fstat(fd)):
            manifest.unlink()
            manifest.write_bytes(b"{}")
        return original(fd, size)

    monkeypatch.setattr(os, "read", change)
    with pytest.raises(ValueError):
        inspect(*site)
