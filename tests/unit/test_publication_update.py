"""R10.49.38 maintenance must be reproducible and limited to the reviewed releases."""
from hashlib import sha256
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder, build_publication_start as start
from scripts import classroom_publication_policy as policy
from scripts.publication_proxy_review import PINS

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT.parent / "output/Autograde-Python-Institution-R10.49.38/server"
KIT = "85edacc1b717345a8c3714cf3be082cf6b1c81b4429f7add2a729f35c66a854c"
TOOLS = {
    "maintain.py": "60f181ed7387c84902d36d338af096aa5f790f28e523e457da2c633aaacf0415",
    "proxy-review.py": "97d46a5aa8c1b1be243acfddfdc03d67e97f793a2584491ff3eb9a54a95ba931",
    "scripts/deploy/upgrade_compatibility.py": "f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938",
    "scripts/deploy/upgrade_release.py": "7e51cad898c63ac3c8f7c29c8a3f7e317eed9f701f188e2921a4f4f70750bee0",
    "scripts/deploy/upgrade_tree.py": "fbfade14b6e9f3f66e7f693a5c6312cb2984bfe18c6f7f871d96d00e1294eec0",
    "scripts/deploy/upgrade_web.py": "834a9c32442c43ac0b0b2e2a9c2e78b2fd4f4e908f12b4e8057d83031476c666",
    **{"proxy/" + name: digest for name, digest in PINS.items()},
}


@pytest.fixture
def kit(tmp_path):
    dest = tmp_path.resolve() / "kit"
    builder.install_tool(dest, target=38)
    return dest, runpy.run_path(str(dest / "maintain.py"))


def test_only_reviewed_tools_and_matching_releases(kit):
    dest, cli = kit
    assert {p.relative_to(dest).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in dest.rglob("*") if p.is_file()} == TOOLS
    assert cli["PUBLICATION"] == policy.PUBLICATION
    assert cli["MANIFESTS"] == policy.RELEASES
    assert sorted(cli["MANIFESTS"].values()) == [(ed, n) for ed in ("google", "standard") for n in range(32, 39)]
    assert set(policy.PAYLOADS) == set(cli["MANIFESTS"].values())
    for name, pin in cli["TOOLS"].items():
        assert TOOLS["scripts/deploy/" + name] == pin


@pytest.mark.parametrize("version", range(32, 38))
def test_upgrade_requires_backup_after_planning(kit, version, monkeypatch):
    previous = runpy.run_path(str(kit[0] / "scripts/deploy/upgrade_tree.py"))
    monkeypatch.setitem(sys.modules, "upgrade_tree", SimpleNamespace(**previous))
    _, cli = kit
    check = cli["check_route"]
    check(version, 38, "upgrade-plan", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        check(version, 38, "upgrade", False)
    check(version, 38, "upgrade", True)
    assert f"publication-r10.49.{version}-r10.49.38" == runpy.run_path(
        str(kit[0] / "scripts/deploy/upgrade_web.py"))["transition"](version)


def test_repeat_is_allowed_but_rollback_and_unknown_builds_refused(kit):
    _, cli = kit
    check = cli["check_route"]
    check(38, 38, "upgrade", False)
    for start, end, action in [(38, 38, "rollback-plan"), (31, 38, "upgrade"),
                               (39, 38, "upgrade-plan"), (38, 37, "upgrade")]:
        with pytest.raises(ValueError):
            check(start, end, action, True)


def test_published_source_must_match_before_reusing_it(tmp_path, monkeypatch):
    altered = tmp_path / "altered.py"
    altered.write_bytes(Path(policy.issued.__file__).read_bytes() + b"\n")
    monkeypatch.setattr(policy.issued, "__file__", str(altered))
    with pytest.raises(ValueError, match="파일이 변경"):
        policy.program()


def test_altered_archive_never_leaves_a_partial_package(tmp_path):
    dest = tmp_path.resolve() / "package.zip"
    for edition in policy.PUBLICATION:
        (dest.parent / f"{edition}.tar.gz").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="파일이 변경"):
        builder.build(dest.parent, dest, target=38)
    assert not dest.exists()


@pytest.mark.skipif(not SERVER.is_dir(), reason="requires the approved offline .38 release pair")
def test_reproducible_package_and_checksums(tmp_path):
    dest = tmp_path.resolve() / "package.zip"
    assert builder.build(SERVER, dest, target=38) == KIT
    with ZipFile(dest) as package:
        names = set(TOOLS) | {"README.md", "server/standard.tar.gz", "server/google.tar.gz"}
        assert sorted(package.namelist()) == sorted(names | {"SHA256SUMS"})
        assert package.read("SHA256SUMS").decode().splitlines() == [
            f"{sha256(package.read(name)).hexdigest()}  {name}" for name in sorted(names, key=Path)]
    with pytest.raises(ValueError, match="새 ZIP"):
        builder.build(SERVER, dest, target=38)
    assert sha256(dest.read_bytes()).hexdigest() == KIT


def test_operator_page_never_overwrites_or_uses_a_changed_archive(tmp_path):
    archive = tmp_path / start.ARCHIVE
    dest = tmp_path / "guide.html"
    dest.write_text("keep")
    with pytest.raises(ValueError, match="파일명"):
        start.build(archive, dest)
    assert dest.read_text() == "keep"
    new = tmp_path / "new.html"
    archive.write_bytes(b"short")
    with pytest.raises(ValueError, match="크기"):
        start.build(archive, new)
    with archive.open("wb") as stream:
        stream.truncate(start.ARCHIVE_BYTES)
    with pytest.raises(ValueError, match="SHA-256"):
        start.build(archive, new)
    assert not new.exists()


@pytest.mark.skipif(not SERVER.is_dir(), reason="requires the approved offline .38 release pair")
def test_operator_uses_reviewed_archive_and_offline_page(tmp_path):
    archive = tmp_path.resolve() / start.ARCHIVE
    assert builder.build(SERVER, archive, target=38) == start.ARCHIVE_SHA256 == KIT
    dest = archive.with_suffix(".html")
    assert start.build(archive, dest) == "1950c439aba8dcce0e7a0e4645f1eba8ff3ffb3d08af0ee1733cea1a13e6ea50"
    page = dest.read_text(encoding="utf-8")
    for expected in (KIT, "connect-src 'none'", "script-src 'sha256-", "style-src 'sha256-"):
        assert expected in page
    assert "%%" not in page
