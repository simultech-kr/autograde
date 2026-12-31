"""The release desk must reconstruct only files installed by the selected handoff."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_school_comparison as build
finally:
    sys.path.pop(0)


BASE = "Autograde-Institution-Python/source/"
VENDOR = "scripts/deploy/web_vendor/semver/"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
SCOPE = "standard/macos-arm64"


def pin(data):
    return sha256(data).hexdigest()


def tgz(files):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, blob in files:
            item = tarfile.TarInfo(name)
            if blob is None:
                item.type, item.linkname = tarfile.SYMTYPE, "somewhere"
            else:
                item.size = len(blob)
            tar.addfile(item, BytesIO(blob or b""))
    return buf.getvalue()


@pytest.fixture
def kit():
    files = {build.LAB: b"lab", WHEEL: b"wheel", "app.py": b"server"}
    files.update({VENDOR + key: key.encode() for key in ("index.js", "LICENSE", "package.json")})
    manifest = {key: pin(raw) for key, raw in files.items()}
    return files, manifest


def package(files, manifest):
    return tgz([(BASE + key, raw) for key, raw in files.items()] + [
        (BASE + build.MANIFEST, json.dumps(manifest, indent=2).encode()),
        ("Autograde-Institution-Python/README.md", b"manual")])


def test_only_installed_sources_and_normalized_manifest_are_counted(kit):
    files, manifest = kit
    files["docs/manual.md"] = b"not installed"
    table, wheel, vendor = build.source_files(package(files, manifest))
    assert table.keys() == manifest.keys() | {build.MANIFEST}
    assert table[build.LAB] == ["browser", 3, pin(b"lab")]
    assert table["app.py"] == ["source", 6, pin(b"server")]
    assert table[build.MANIFEST][2] == pin(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode())
    assert wheel == b"wheel"
    assert vendor == {k: k.encode() for k in ("index.js", "LICENSE", "package.json")}


@pytest.mark.parametrize("bad", ["../x", "app//x", "app/./x", "/abs", "a\\b", "app.py"])
def test_rejects_paths_and_duplicate_entries(bad):
    with pytest.raises(ValueError):
        build.source_files(tgz([(BASE + "app.py", b"x"), (BASE + bad, b"x")]))


@pytest.mark.parametrize("change", ["unlisted_lab", "changed", "missing", "symlink", "extra_vendor"])
def test_incomplete_or_corrupt_source_is_rejected(kit, change):
    files, manifest = kit
    if change == "unlisted_lab":
        del manifest[build.LAB]
    elif change == "changed":
        files["app.py"] = b"wrong"
    elif change == "missing":
        del files[WHEEL]
    elif change == "symlink":
        files["app.py"] = None
    else:
        files[VENDOR + "other.js"] = b"x"
        manifest[VENDOR + "other.js"] = pin(b"x")
    with pytest.raises(ValueError):
        build.source_files(package(files, manifest))


@pytest.mark.parametrize("item", [WHEEL, VENDOR + "index.js", VENDOR + "sub/index.js"])
def test_package_inputs_must_be_listed_and_use_the_exact_vendor_location(kit, item):
    files, manifest = kit
    if item in manifest:
        del manifest[item]
    else:
        files[item] = b"shadow"
        manifest[item] = pin(files[item])
    with pytest.raises(ValueError):
        build.source_files(package(files, manifest))


def test_vendor_replaces_exactly_the_preinstalled_semver_set(kit):
    vendor = build.source_files(package(*kit))[2]
    paths = {build.EMBEDDED + "/" + key: value for key, value in vendor.items()}
    old = {name: ["next", 3, pin(b"old")] for name in paths}
    for wrong in (dict(old, **{build.EMBEDDED + "/extra": []}), dict(list(old.items())[1:])):
        with pytest.raises(ValueError):
            build.patched(wrong, vendor)
    keep = ["next", 2, pin(b"{}")]
    tree = {**old, "next/package.json": keep}
    build.patched(tree, vendor)
    assert tree == {"next/package.json": keep, **{k: ["next", len(v), pin(v)] for k, v in paths.items()}}


def test_wheel_excludes_qa_only_generated_and_script_files():
    buf = BytesIO()
    info = "demo-1.0.dist-info/"
    meta = b"Name: demo\nVersion: 1.0\n"
    with ZipFile(buf, "w") as archive:
        archive.writestr(info + "METADATA", meta)
        archive.writestr(info + "RECORD", b"regenerated")
        archive.writestr("demo-1.0.data/scripts/tool", b"script")
        archive.writestr("demo/__init__.py", b"abc")
    tree = {}
    assert build.wheel_files(tree, buf.getvalue(), {}) is None and not tree
    with pytest.raises(ValueError):
        build.wheel_files(tree, buf.getvalue(), {"demo": "2"})
    assert build.wheel_files(tree, buf.getvalue(), {"demo": "1.0"}) == "demo"
    assert tree == {info + "METADATA": ["demo", len(meta), pin(meta)], "demo/__init__.py": ["demo", 3, pin(b"abc")]}


def test_npm_uses_scoped_name_and_rejects_bad_links_and_duplicates():
    tree, bins = {}, {}
    pkg = tgz([("package/package.json", b'{"bin":"./cli.js"}'), ("package/cli.js", b"code")])
    build.npm_files(tree, pkg, "@a/tool", bins)
    assert bins == {".bin/tool": "../@a/tool/cli.js"}
    assert tree["@a/tool/cli.js"] == ["@a/tool", 4, pin(b"code")]
    with pytest.raises(ValueError):
        build.npm_files({}, pkg, "@b/tool", bins)
    for item in (("package/script", None), ("package/../out", b"x"),
                 ("package/package.json", b'{"bin":{"../outside":"cli.js"}}')):
        with pytest.raises(ValueError):
            build.npm_files({}, tgz([item]), "demo", {})


@pytest.mark.parametrize("bad", ["", ".", "..", "a\\b", "a/b"])
def test_bin_command_must_be_a_single_safe_name(bad):
    pkg = tgz([("package/package.json", json.dumps({"bin": {bad: "cli.js"}}).encode())])
    with pytest.raises(ValueError):
        build.npm_files({}, pkg, "demo", {})


def test_rows_bind_the_selected_evidence_to_physical_files():
    cases = [
        ("browser", "library", "", build.SOURCE, build.LAB, "browser"),
        ("npm", "@a/tool", "node_modules/@a/tool", build.WEB, "@a/tool/package.json", "@a/tool"),
        ("npm-nested", "nested", "next/dist/meta.json", build.WEB, "next/dist/meta.json", "next"),
        ("server", "school-autograde", "", build.PYTHON, "school-1.dist-info/METADATA", "school-autograde"),
        ("python", "demo", "", build.PYTHON, "demo-1.dist-info/METADATA", "demo"),
    ]
    roots, items, expected = {}, [], []
    for n in range(32):
        group, name, origin, root, entry, owner = cases[n % len(cases)]
        evidence = pin(str(n).encode())
        roots.setdefault(root, {})[entry] = [owner, 1, pin(entry.encode())]
        items.append(dict(group=group, name=name, origin=origin, evidence=evidence, issues=["review"], targets=[SCOPE]))
        expected.append(dict(group=group, name=name, evidence=evidence, owner=owner, root=root, entry=entry,
                             sha256=pin(entry.encode())))
    items.extend([dict(issues=[]), dict(issues=["review"], targets=["google/ubuntu-amd64"])])
    assert build.review_rows(items, SCOPE, roots) == expected
    with pytest.raises(ValueError):
        build.review_rows(items[1:], SCOPE, roots)
    with pytest.raises(ValueError):
        build.review_rows([items[1], *items[1:]], SCOPE, roots)
    del roots[build.WEB]["next/dist/meta.json"]
    with pytest.raises(ValueError):
        build.review_rows(items, SCOPE, roots)


def test_reproducible_verifier_no_overwrite_and_check_never_repairs(tmp_path, monkeypatch):
    payload = {"z.json": b"{}", "__main__.py": b"pass"}
    monkeypatch.setattr(build, "contents", lambda *_: payload)
    first, second = (tmp_path.resolve() / name for name in ("one.pyz", "two.pyz"))
    fingerprint = build.build(None, None, first)
    payload = dict(reversed(payload.items()))
    assert fingerprint == pin(first.read_bytes()) == build.build(None, None, second)
    assert first.read_bytes() == second.read_bytes()
    assert build.build(None, None, first, check=True) == fingerprint
    first.write_bytes(b"changed")
    with pytest.raises(FileExistsError):
        build.build(None, None, first)
    with pytest.raises(ValueError):
        build.build(None, None, first, check=True)
    assert first.read_bytes() == b"changed"


def test_shared_references_match_in_all_four_installs(tmp_path, monkeypatch):
    kits = {"standard": b"s", "google": b"g"}
    scopes = [e + "/" + t for e in kits for t in ("ubuntu-amd64", "macos-arm64")]
    report = dict(release="R10.49.23", components=[
        dict(name=str(n), group="browser", evidence=pin(str(n).encode()), issues=["review"],
             targets=[s for s in scopes if n < 28 or (n < 32) == s.endswith("arm64")]) for n in range(36)])
    monkeypatch.setattr(build.evidence, "_read_pair", lambda path, delivery: (report, kits, None))
    shared = True

    def references(kit, edition, target, bundle):
        assert bundle == tmp_path / edition / (target + ".zip")
        source = {build.LAB: ["browser", 1, pin(kit)]}
        web = {"file": ["next", 1, pin(target.encode() if shared else kit)]}
        return dict(roots={build.SOURCE: source, build.WEB: web, build.PYTHON: {}}, bins={})

    monkeypatch.setattr(build, "dependencies", references)
    files = build.contents(tmp_path, tmp_path)
    for scope in scopes:
        data = json.loads(files[scope + ".json"])
        assert data["scope"] == scope
        assert {r["evidence"] for r in data["review"]} == {
            r["evidence"] for r in report["components"] if scope in r["targets"]}
    shared = False
    with pytest.raises(ValueError):
        build.contents(tmp_path, tmp_path)
