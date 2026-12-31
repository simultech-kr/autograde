"""No downloads, changes to the checkout or execution of vendor JS during testing."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import next_semver_rebuild as n
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="POSIX trial build")
OLD = {"index.js": b"old", "package.json": b"old manifest", "LICENSE": b"ISC"}
NEW = {"index.js": b"new", "package.json": b"new manifest", "LICENSE": b"ISC"}


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    web = tmp_path.resolve() / "web"
    target = web / n.TARGET
    target.mkdir(parents=True)
    for name, data in OLD.items():
        (target / name).write_bytes(data)
    monkeypatch.setattr(n, "ORIGINAL", n.hashes(OLD))
    monkeypatch.setattr(n, "UPDATED", n.hashes(NEW))
    host = web / "node_modules/next/package.json"
    host.write_bytes(b'{"name":"next","version":"16.4.6"}')
    monkeypatch.setattr(n, "NEXT_MANIFEST", n.digest(host.read_bytes()))
    packages = {}
    for name, version, sri in (("next", "16.4.6", n.NEXT_SRI), ("semver", "7.8.6", n.SEMVER_SRI)):
        url = n.NPM + f"{name}/-/{name}-{version}.tgz"
        packages["node_modules/" + name] = dict(version=version, integrity=sri, resolved=url)
    (web / "package-lock.json").write_text(json.dumps(dict(packages=packages)))
    (target.parent / "sibling").write_bytes(b"unrelated")
    candidate = web.parent / "candidate"
    monkeypatch.setattr(n, "rebuild", lambda *args: NEW)
    assert n.build(candidate) == "built"
    return web, candidate, target


def test_provenance_matches_pinned_upstream_reproduction_and_keeps_license():
    proof = n.provenance()
    previous = json.loads(Path(n.__file__).with_name("next-16.4.6.rebuilt.json").read_bytes())
    assert previous["modules"]["semver"] == {"spec": "semver@7.3.2", "files": n.ORIGINAL}
    assert previous["compiler"] == proof["compiler"]
    assert proof["replacement"]["component"] == "semver@7.8.6"
    assert proof["license"] == "ISC" and n.UPDATED["LICENSE"] == n.ORIGINAL["LICENSE"]
    assert not proof["production_approved"]
    assert len(proof["sources_sha256"]) == 5


def test_repeated_build_install_and_read_only_verification(fixture, monkeypatch, capsys):
    web, bundle, target = fixture
    monkeypatch.setattr(n, "rebuild", lambda *args: pytest.fail("prebuilt candidate should be verified offline"))
    assert n.build(bundle) == "already_built"
    args = ["--web", str(web), "--candidate", str(bundle)]
    assert n.main(["verify", *args]) == 1
    assert not json.loads(capsys.readouterr().err)["ok"]
    assert n.tree(target) == OLD
    lock = (web / "package-lock.json").read_bytes()
    assert n.main(["apply", *args]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "applied" and not result["production_approved"]
    assert result["provenance_sha256"] == n.digest((bundle / "provenance.json").read_bytes())
    inode = target.stat().st_ino
    assert n.apply(web, bundle) == "already_applied"
    assert n.apply(web, bundle, verify=True) == "verified"
    assert target.stat().st_ino == inode and n.tree(target) == NEW
    assert (web / "package-lock.json").read_bytes() == lock
    assert (target.parent / "sibling").read_bytes() == b"unrelated"
    assert not target.with_name(n.STAGE).exists()


@pytest.mark.parametrize("name", [*OLD, "extra.js"])
@pytest.mark.parametrize("side", ["candidate", "install"])
def test_no_partial_files_or_extras_even_when_one_file_already_matches(fixture, side, name):
    web, bundle, target = fixture
    location = bundle / "semver" if side == "candidate" else target
    (location / name).write_bytes(NEW[name] if side == "install" and name == "index.js" else b"changed")
    before = {p: p.read_bytes() for p in target.iterdir()}
    with pytest.raises(ValueError):
        n.apply(web, bundle)
    assert {p: p.read_bytes() for p in target.iterdir()} == before
    assert not target.with_name(n.STAGE).exists()


@pytest.mark.parametrize("change", ["host", "lock", "receipt", "busy", "alias", "candidate-link", "hard-link"])
def test_invalid_source_or_alias_aborts_before_exchange(fixture, change):
    web, bundle, target = fixture
    outside = web.parent / "outside"
    if change == "host":
        (web / "node_modules/next/package.json").write_bytes(b'{"name":"next","version":"16.5.3"}')
    elif change == "lock":
        lock = web / "package-lock.json"
        lock.write_text(lock.read_text().replace(n.SEMVER_SRI, "wrong"))
    elif change == "receipt":
        (bundle / "provenance.json").write_text("{}")
    elif change == "busy":
        target.with_name(n.STAGE).mkdir()
    elif change == "alias":
        target.rename(outside)
        target.symlink_to(outside)
    elif change == "candidate-link":
        member = bundle / "semver/index.js"
        member.rename(outside)
        member.symlink_to(outside)
    elif change == "hard-link":
        outside.hardlink_to(target / "index.js")
    with pytest.raises(ValueError):
        n.apply(web, bundle)
    assert {p.name: p.read_bytes() for p in target.iterdir()} == OLD


@pytest.mark.parametrize("failure", ["exchange", "postcheck", "rollback"])
def test_exchange_failures_preserve_the_original(fixture, monkeypatch, failure):
    web, bundle, target = fixture
    exchange, tree = n.exchange, n.tree
    count = 0

    def swap(fd):
        nonlocal count
        count += 1
        if failure == "exchange" or (failure == "rollback" and count == 2):
            raise OSError("swap failed")
        exchange(fd)

    def check(path):
        if path == target and count == 1:
            raise OSError("postcheck failed")
        return tree(path)

    monkeypatch.setattr(n, "exchange", swap)
    monkeypatch.setattr(n, "tree", check)
    with pytest.raises(OSError):
        n.apply(web, bundle)
    if failure == "rollback":
        assert tree(target.with_name(n.STAGE)) == OLD
        with pytest.raises(ValueError, match="흔적"):
            n.apply(web, bundle, verify=True)
    else:
        assert tree(target) == OLD
        assert not target.with_name(n.STAGE).exists()


def test_rejects_mismatched_compiler_inputs_and_does_not_publish_a_partial_candidate(tmp_path, monkeypatch):
    source = next(iter(n.INPUTS))
    (tmp_path / source.split("/")[-1]).write_bytes(b"not the original")
    with pytest.raises(ValueError, match="SHA-256"):
        n.source(source, tmp_path.resolve())
    monkeypatch.setattr(n, "rebuild", lambda *args: OLD)
    output = tmp_path.resolve() / "invalid"
    with pytest.raises(ValueError):
        n.build(output)
    assert not output.exists()


def test_do_not_patch_a_built_site_but_verification_after_build_is_supported(fixture):
    web, bundle, target = fixture
    (web / ".next").mkdir()
    with pytest.raises(ValueError, match="기존 .next"):
        n.apply(web, bundle)
    assert n.tree(target) == OLD
    (web / ".next").rmdir()
    assert n.apply(web, bundle) == "applied"
    (web / ".next").mkdir()
    assert n.apply(web, bundle, verify=True) == "verified"


def test_reject_parallel_exchange(fixture):
    import fcntl
    import os

    web, bundle, target = fixture
    fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            n.apply(web, bundle)
        assert n.tree(target) == OLD
    finally:
        os.close(fd)
