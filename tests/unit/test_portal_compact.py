"""Offline preparation must never publish partial files or run dependency code."""
from hashlib import sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import ZipFile

import pytest

from scripts import build_compact_portal as build
from scripts.portal_compact import main, profile, guide, catalog
from scripts.installed_portal import scan


def pin(body):
    return sha256(body).hexdigest()


def server(name="source/hello.py", *, edition="standard", unsafe=False):
    raw = BytesIO()
    files = {"START-HERE.md": b"example", "RELEASE.json": build.encode(dict(
        trial=True, production_approved=False, google_client_available=edition == "google",
        wheel_sha256=profile.WHEEL)), name: b"# test"}
    files["SHA256SUMS"] = build.sums({k: pin(v) for k, v in files.items()})
    with tarfile.open(mode="w:gz", fileobj=raw) as z:
        for k, v in files.items():
            member = tarfile.TarInfo(main.ROOT + "/" + k)
            if k == name and unsafe:
                member.type, member.linkname = tarfile.SYMTYPE, "../../external"
            else:
                member.size = len(v)
            z.addfile(member, BytesIO(v))
    return raw.getvalue()


def sample(path, *, host=None):
    if host is None:
        host = "macos-arm64"
    path.mkdir()
    packages = {"wheels/test.whl": b"a", "npm/test/test.tgz": b"b"}
    rows = [dict(kind="npm" if k.startswith("npm") else "wheel", sha256=pin(b), member=k,
                 sha512=sha512(b).hexdigest()) for k, b in packages.items()]
    files = {"server.tar.gz": server(), "packages.zip": build.archive(packages), "review.json": b"{}",
             "NOTICES.txt": b"notice", "START.html": b"example", "README.md": b"example"}
    manifest = dict(edition="standard", target=host, release=main.RELEASE, packages=rows,
                    wheel_sha256=profile.WHEEL, files={k: dict(sha256=pin(v), size=len(v)) for k,v in files.items()})
    files["manifest.json"] = build.encode(manifest)
    files.update(build.make_tool(files["manifest.json"], []))
    files["SHA256SUMS"] = build.sums({k: pin(v) for k, v in files.items()})
    for name, raw in files.items():
        (path / name).write_bytes(raw)
    return pin(files["manifest.json"])


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    root = base / "kit"
    digest = sample(root)
    monkeypatch.setattr(scan, "host", lambda: "macos-arm64")
    original = os.umask(0o077)  # The standalone CLI sets this before touching the cache.
    try:
        yield root, digest, base / "class-kit"
    finally:
        os.umask(original)


def test_private_cache_and_quoted_paths(fixture, monkeypatch):
    root, digest, _ = fixture
    monkeypatch.chdir(root)
    dest = Path("../a '한글' $PWD")
    (root / ".DS_Store").write_bytes(b"test")
    main.prepare(root, dest, *main.inputs(root, digest))
    assert dest.stat().st_mode & 0o777 == 0o700
    assert (dest / "wheels/test.whl").read_bytes() == b"a"
    key = sha512(b"b").hexdigest()
    assert (dest / "npm/_cacache/content-v2/sha512" / key[:2] / key[2:4] / key[4:]).read_bytes() == b"b"
    assert (dest / main.ROOT / "source/hello.py").read_bytes() == b"# test"
    assert not any(p.stat().st_mode & 0o077 for p in dest.rglob("*"))
    script = 'set -e; . "$1"; printf "%s\\n" "$PIP_FIND_LINKS" "$npm_config_cache" "$PIP_NO_INDEX" "$npm_config_offline"'
    result = subprocess.check_output(["/bin/sh", "-c", script, "trial", dest / "offline.sh"], text=True)
    assert result.splitlines() == [(dest.resolve() / "wheels").as_uri(), str(dest.resolve() / "npm"), "1", "true"]


@pytest.mark.parametrize("change", ["missing", "extra", "bad_sum", "wrong_manifest", "same_size", "hard", "soft"])
def test_mixed_directories_are_rejected(change, fixture):
    root, digest, dest = fixture
    note = root / "NOTICES.txt"
    if change == "extra":
        (root / "test.whl").write_bytes(b"x")
    elif change == "bad_sum":
        (root / "SHA256SUMS").write_bytes(b"invalid")
    elif change == "wrong_manifest":
        (root / "manifest.json").write_bytes(b"{}")
    elif change == "same_size":
        note.write_bytes(b"abcdef")
    elif change == "missing":
        note.unlink()
    else:
        outside = root.parent / "outside"
        note.rename(outside)
        (note.hardlink_to if change == "hard" else note.symlink_to)(outside)
    with pytest.raises((ValueError, OSError)):
        main.prepare(root, dest, *main.inputs(root, digest))
    assert not dest.exists()


def test_host_mismatch_does_not_create_cache(fixture, monkeypatch):
    root, digest, dest = fixture
    monkeypatch.setattr(scan, "host", lambda: "ubuntu-arm64")
    with pytest.raises(ValueError, match="운영체제"):
        main.prepare(root, dest, *main.inputs(root, digest))
    assert not dest.exists()


@pytest.mark.parametrize("name", ["server", "pin", "integrity", "member", "interrupt", "identity", "link", "platform"])
def test_staged_failure_removes_work_only(name, fixture, monkeypatch):
    root, digest, dest = fixture
    data, blobs = main.inputs(root, digest)
    if name == "server":
        blobs["server.tar.gz"] = server("../outside")
    elif name == "link":
        blobs["server.tar.gz"] = server(unsafe=True)
    elif name == "identity":
        blobs["server.tar.gz"] = server(edition="google")
    elif name == "platform":
        data["wheel_sha256"] = "x"
    elif name == "interrupt":
        def fail(*_args):
            raise KeyboardInterrupt()
        monkeypatch.setattr(main, "unpack_cache", fail)
    else:
        attr = {"pin": "sha256", "integrity": "sha512", "member": "member"}[name]
        data["packages"][1][attr] = "x"
    with pytest.raises((ValueError, KeyboardInterrupt)):
        main.prepare(root, dest, data, blobs)
    assert list(dest.parent.iterdir()) == [root]


@pytest.mark.parametrize("kind", ["self", "nested", "existing", "alias", "alias_above", "newline", "appears"])
def test_refuse_output_collision(fixture, monkeypatch, kind):
    root, digest, dest = fixture
    args = main.inputs(root, digest)
    external = root.parent / "external"
    external.mkdir()
    if kind == "self":
        dest = root
    elif kind == "nested":
        dest = root / "nested"
    elif kind == "existing":
        dest.mkdir()
        (dest / "original").write_bytes(b"keep")
    elif kind.startswith("alias"):
        dest.symlink_to(external, target_is_directory=True)
        if kind == "alias_above":
            dest = dest / ".." / "new"
    elif kind == "newline":
        dest = root.parent / "a\nb"
    else:
        original = main.unpack_cache
        def collide(*args):
            original(*args)
            dest.mkdir()
            (dest / "original").write_bytes(b"keep")
        monkeypatch.setattr(main, "unpack_cache", collide)
    with pytest.raises((ValueError, OSError)):
        main.prepare(root, dest, *args)
    assert not list(external.iterdir())
    if kind in ("appears", "existing"):
        assert (dest / "original").read_bytes() == b"keep"
    assert not (dest / "offline.sh").exists()


@pytest.mark.parametrize("path", ["//root", "/root", "", "..", "../other", "a/../../b", "a/./b", "a//b", "a\\b"])
def test_untrusted_paths(path):
    with pytest.raises(ValueError):
        main._relative(path)


def test_deterministic_archive_and_tool_pinning():
    first = build.archive({"a": b"a", "b": b"b"})
    assert first == build.archive({"b": b"b", "a": b"a"})
    files = build.make_tool(b"a", [])
    assert pin(files["tool.pyz"]).encode() in files["prepare.py"]
    with ZipFile(BytesIO(files["tool.pyz"])) as z:
        assert z.read("pin.txt") == pin(b"a").encode()
    assert build.make_tool(b"b", [])["prepare.py"] != files["prepare.py"]


def test_launcher_refuses_changed_tool_before_start(fixture):
    root, _, _ = fixture
    (root / "tool.pyz").write_bytes(b"raise SystemExit(123)")
    child = subprocess.run([sys.executable, "-ISB", "prepare.py", "--output", "../fresh"],
                           cwd=root, capture_output=True)
    assert child.returncode == 2 and not (root.parent / "fresh").exists()


def test_changed_source_and_edition_rejected(tmp_path):
    path = tmp_path.resolve()
    (path / "Autograde-Operations-standard-trial.tar.gz").write_bytes(server())
    with pytest.raises(ValueError, match="지문"):
        profile.server(path, "standard")
    with pytest.raises(ValueError, match="운영체제"):
        build.build(path, path, path / "other", edition="unknown")


def test_view_text_and_links():
    values = dict(release=main.RELEASE, edition="standard", target="ubuntu-amd64", included=78,
                  saved_bytes=5488509, review_count=1, rows=[
                      dict(title="<img>", version="", remaining="<script>raw", group="web", id="id-1")])
    page = guide.render(values).decode()
    assert "&lt;img&gt;" in page and "&lt;script&gt;raw" in page and "버전 미확인" in page
    assert page.index('href="#prepare"') < page.index('href="#install"') < page.index('href="#review"')
    with pytest.raises(ValueError):
        guide.render(dict(values, review_count=0))


def test_single_edition_picker_has_only_valid_local_targets():
    item = dict(target="macos-arm64", edition="google", release=main.RELEASE, size=24, sha256="a" * 64)
    path = "Autograde-Compact-google-macos-arm64.zip"
    page = catalog.render({path: item}).decode()
    assert page.count("data-edition=") == 1 and f'href="{path}"' in page
    assert 'value="google" checked' in page and 'value="macos-arm64" checked' in page
    for changes in ({"release": "R10.49.50"}, {"target": "windows"}, {"size": 0}, {"sha256": "unknown"}):
        with pytest.raises(ValueError):
            catalog.render({path: {**item, **changes}})
    with pytest.raises(ValueError):
        catalog.render({"../" + path: item})
    with pytest.raises(ValueError):
        catalog.render({path: item, "Autograde-Compact-standard-ubuntu-amd64.zip":
                        dict(item, edition="standard", target="ubuntu-amd64")})


def test_inspection_tracks_unexpected_and_changed_files(tmp_path):
    root = tmp_path.resolve()
    (root / scan.SITE).mkdir(parents=True)
    source = root / "source"
    source.mkdir()
    file = source / "test"
    file.write_bytes(b"ok")
    rows = [profile.baseline._component("source", "example", "test", "a" * 64,
                                       {"source/test": (2, pin(b"ok"))})]
    data = dict(target="ubuntu-arm64", edition="standard", files={"server.tar.gz": {"sha256": "b" * 64}})
    def report():
        return main.inspect(root, build.encode(rows), data)
    assert report()["ok"] is True
    unknown = source / "extra"
    unknown.write_bytes(b"x")
    assert not report()["ok"] and report()["unexpected"]["source"] == 1
    unknown.unlink()
    file.write_bytes(b"no")
    assert report()["differences"][0]["issues"][0]["reason"] == "content"
    file.unlink()
    assert not report()["ok"]


def test_review_keeps_unresolved_cases_separate_and_replaces_server_id():
    old_pin = "c" * 64
    keys = ["component-0261"] + [f"fixture-{i}" for i in range(49)]
    note = "notices/" + pin(b"original") + ".txt"
    refs = [dict(id=key, sha256=old_pin, keys=["selected" if i < 33 else "other"]) for i,key in enumerate(keys)]
    records = [dict(id=key, title=key, sha256=old_pin, version="", remaining="to verify",
                    group="web", topic="source", related=[], sources=[], notices=[]) for key in keys]
    components = [dict(reference_id=key, name=key, group="browser", version="", notices=[note]) for key in keys]
    data = dict(ref={"review": refs}, review={"rows": records}, inventory={"components": components},
                packages={"packages": []}, texts={note: b"original"})
    review, text = profile.evidence(data, "standard/macos-arm64", {"selected"}, [])
    assert review["rows"][0]["sha256"] == profile.WHEEL and review["rows"][0]["previous_sha256"] == old_pin
    assert review["outside_profile"] == keys[33:] and review["redistribution_approved"] is False
    assert text.count(b"original") == 1
    data["texts"][note] = b"changed"
    with pytest.raises(ValueError, match="고지"):
        profile.evidence(data, "standard/macos-arm64", {"selected"}, [])
    refs[1]["sha256"] = "d" * 64
    with pytest.raises(ValueError, match="지문"):
        profile.evidence(data, "standard/macos-arm64", {"selected"}, [])


def test_select_requires_authenticated_offline_bundle():
    source = dict(packages={"archives": {"standard/ubuntu-arm64": {"sha256": "a" * 64}}}, ref={})
    with pytest.raises(ValueError, match="지문"):
        profile.select(source, "standard/ubuntu-arm64", b"unverified", [], {}, {})
