"""Small, local .50 installation fixtures. Never open an operator ZIP or an actual server."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.installed_portal import scan


SITE = scan.SITE
NPM = scan.NPM
NEXT = NPM + "/next"
WASM = NPM + "/@img/sharp-wasm32"
SOURCE = "source/src/example.py"
PACKAGE = NEXT + "/package.json"
MODULE = SITE + "/sample/native.so"
INFO = SITE + "/sample-1.0.dist-info"
NO_EXTRA = {"source": 0, "npm": 0, "python": 0}


def digest(contents):
    return sha256(contents).hexdigest()


def component(name, group, entries, **settings):
    return dict(name=name, version="1.0", group=group, origin_sha256=digest(name.encode()), native=0, notices=0,
                files={path: [len(data), digest(data)] for path, data in entries.items()}, **settings)


def put(root, name, data=b"private-value"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def tree(tmp_path):
    if os.name != "posix":
        pytest.skip("The installed portal scanner requires a POSIX host")
    root = tmp_path.resolve() / "private-install"
    rows = []

    def add(name, group, data, **kw):
        rows.append(component(name, group, data, **kw))
        for path, content in data.items():
            put(root, path, content)

    add("portal", "source", {SOURCE: b"raise AssertionError('never imported')", "source/web/package.json": b"{}"})
    add("sample", "python", {MODULE: b"native", INFO + "/METADATA": b"metadata"})
    add("next", "npm", {PACKAGE: b"not parsed", NEXT + "/index.js": b"a" * (2 ** 20 + 1)})
    add("semver", "semver", {NEXT + "/dist/compiled/semver/index.js": b"new"})
    add("@img/sharp-wasm32", "npm", {WASM + "/package.json": b"{}", WASM + "/mod.wasm": b""},
        fallback=True, lock_path="node_modules/@img/sharp-wasm32")
    rows[1]["native"] = 1
    return root, rows


@pytest.mark.parametrize("system,machine,os_id,release,expected", [
    ("darwin", "arm64", None, None, "macos-arm64"),
    ("linux", "x86_64", "ubuntu", "24.04", "ubuntu-amd64"),
    ("linux", "aarch64", "ubuntu", "24.04", "ubuntu-arm64"),
    ("linux", "x86_64", "debian", "24.04", None),
    ("linux", "x86_64", "ubuntu", "22.04", None),
    ("linux", "aarch64", "ubuntu", None, None),
    ("linux", "i686", "ubuntu", "24.04", None),
    ("darwin", "x86_64", None, None, None),
    ("win32", "x86_64", "ubuntu", "24.04", None),
])
def test_only_supported_review_profiles(monkeypatch, system, machine, os_id, release, expected):
    monkeypatch.setattr(scan, "sys", SimpleNamespace(platform=system))
    monkeypatch.setattr(scan, "platform", SimpleNamespace(
        machine=lambda: machine,
        freedesktop_os_release=lambda: {"ID": os_id, "VERSION_ID": release}))
    if expected:
        assert scan.host() == expected
    else:
        with pytest.raises(ValueError):
            scan.host()


@pytest.mark.parametrize("path", [
    "", "/source/file", "web/file", "source", "source2/a", "source/./a", "source/../data/db",
    "source//file", "source/folder/", "source/b\\c", "source/a\nb", "source/a\x00b",
    ".venv/bin/python", SITE + "-else/file", SITE + "/../secret", "data/students.db", "pilot.csv",
])
def test_reference_must_not_name_unreviewed_locations(path):
    with pytest.raises(ValueError):
        scan._tree([component("bad", "npm", {path: b"data"})])


@pytest.mark.parametrize("one,two", [
    (PACKAGE, PACKAGE), ("source/abc", "source/abc/d"), (SITE + "/a/b", SITE + "/a"),
    ("source/FILE", "source/file"),
])
def test_overlapping_reference_components_rejected_independent_of_order(one, two):
    with pytest.raises(ValueError):
        scan._tree([component("a", "npm", {one: b"a"}), component("b", "npm", {two: b"b"})])


def test_clean_install_does_not_execute_code_or_read_runtime_data(tree, monkeypatch):
    root, rows = tree
    ignored = [
        "deployment.json", "installation.json", "pilot.csv", "data/students.db", "logs/access.log",
        "source/web/.next/server.js", NPM + "/.bin/executable", NPM + "/.package-lock.json",
        "source/src/__pycache__/example.pyc", SITE + "/pip-24.2.dist-info/metadata",
        SITE + "/pip/main.py", INFO + "/INSTALLER", INFO + "/REQUESTED", INFO + "/RECORD",
        INFO + "/direct_url.json", "source/.DS_Store",
    ]
    for item in ignored:
        put(root, item)
    opened, real = [], scan._file

    def inspected(parent, name, *args):
        opened.append(name)
        return real(parent, name, *args)

    monkeypatch.setattr(scan, "_file", inspected)
    matched, extra, excluded = scan.compare(root, rows)
    assert sorted(opened) == sorted(Path(p).name for row in rows for p in row["files"])
    assert not excluded and extra == NO_EXTRA
    assert [m["name"] for m in matched] == [row["name"] for row in rows]
    assert matched[1]["native"] == 1
    assert all(not m["issues"] and not m["failed"] and m["files"] == len(row["files"])
               for row, m in zip(rows, matched, strict=True))
    assert "private-value" not in json.dumps(matched)


@pytest.mark.parametrize("fault,reason", [
    ("missing", "missing"), ("truncate", "size"), ("alter", "content"), ("symlink", "unsafe"),
    ("hardlink", "unsafe"), ("fifo", "unsafe"), ("directory", "unsafe"),
])
def test_changed_single_file_classification(tree, fault, reason):
    root, rows = tree
    file = root / MODULE
    file.unlink()
    outside = put(root.parent, "other-person", b"native")
    if fault == "truncate":
        file.write_bytes(b"n")
    if fault == "alter":
        file.write_bytes(b"NATIVE")
    if fault == "symlink":
        file.symlink_to(outside)
    if fault == "hardlink":
        file.hardlink_to(outside)
    if fault == "fifo":
        os.mkfifo(file)
    if fault == "directory":
        file.mkdir()
    results, extra, excluded = scan.compare(root, rows)
    assert results[1]["issues"] == [dict(path=MODULE, reason=reason)]
    assert sum(m["failed"] for m in results) == 1 and not excluded and extra == NO_EXTRA
    assert "other-person" not in json.dumps(results)
    assert outside.read_bytes() == b"native"


@pytest.mark.parametrize("path", ["source", ".venv", "root", "parent", "dotdot"])
def test_only_real_installation_roots(tree, path):
    root, rows = tree
    if path in {"source", ".venv"}:
        new = root.parent / "outside"
        (root / path).rename(new)
        (root / path).symlink_to(new, target_is_directory=True)
    elif path == "dotdot":
        root = root / "source" / ".."
    else:
        alias = root.parent / "alias"
        alias.symlink_to(root if path == "root" else root.parent, target_is_directory=True)
        root = alias if path == "root" else alias / root.name
    with pytest.raises(ValueError):
        scan.compare(root, rows)


@pytest.mark.parametrize("path,group", [
    ("source/extra.txt", "source"), (SITE + "/other-package", "python"),
    (NEXT + "/.bin", "npm"), (NEXT + "/hidden/file.txt", "npm"),
    (SITE + "/sample/RECORD", "python"), ("source/src/.next/config", "source"),
    (SITE + "/pip-extra.dist-info/METADATA", "python"),
])
def test_count_unexpected_entries_without_disclosing_names_or_contents(tree, path, group):
    root, rows = tree
    put(root, path)
    summary = scan.compare(root, rows)
    assert summary[1] == {**NO_EXTRA, group: 1}
    assert "private-value" not in json.dumps(summary) and path not in json.dumps(summary)


@pytest.mark.parametrize("path,group", [
    ("source/.DS_Store", "source"), ("source/web/.next", "source"), (NPM + "/.bin", "npm"),
    (NPM + "/.package-lock.json", "npm"), (SITE + "/pip", "python"), (INFO + "/REQUESTED", "python"),
])
def test_generated_path_exemption_does_not_hide_links(tree, path, group):
    root, rows = tree
    (root / path).symlink_to(root.parent / "private")
    assert scan.compare(root, rows)[1] == {**NO_EXTRA, group: 1}


@pytest.mark.parametrize("condition", ["absent", "scope_absent", "partial", "empty", "linked", "file"])
def test_optional_dependencies_require_complete_absence_or_matching_files(tree, condition):
    root, rows = tree
    path = root / WASM
    if condition == "partial":
        (path / "mod.wasm").unlink()
    else:
        path.rename(root.parent / "outside")
        if condition == "scope_absent":
            path.parent.rmdir()
        if condition == "empty":
            path.mkdir()
        if condition == "linked":
            path.symlink_to(root.parent / "outside", target_is_directory=True)
        if condition == "file":
            path.write_bytes(b"unexpected")
    items, extra, excluded = scan.compare(root, rows)
    assert extra == NO_EXTRA
    if condition in ("absent", "scope_absent"):
        assert excluded == ["@img/sharp-wasm32"] and len(items) == 4
        assert not any(item["failed"] for item in items)
    else:
        assert excluded == [] and items[-1]["failed"] == (1 if condition == "partial" else 2)
        reasons = {entry["reason"] for entry in items[-1]["issues"]}
        assert reasons == ({"unsafe"} if condition in {"linked", "file"} else {"missing"})


def test_full_missing_count_but_only_bounded_examples(tree):
    root, rows = tree
    count = scan.NUM_ISSUES + 3
    rows.append(component("missing", "source", {f"source/absent/f{i}": b"" for i in range(count)}))
    missing = scan.compare(root, rows)[0][-1]
    assert missing["failed"] == count and len(missing["issues"]) == scan.NUM_ISSUES
    assert all(item["reason"] == "missing" for item in missing["issues"])


def test_too_many_entries_cannot_look_like_a_clean_root(tree, monkeypatch):
    monkeypatch.setattr(scan, "MAX_ENTRIES", 1)
    with pytest.raises(ValueError):
        scan.compare(*tree)


@pytest.mark.parametrize("action", ["open_file", "open_dir", "stat"])
def test_unreadable_expected_items_are_recorded(tree, monkeypatch, action):
    root, rows = tree
    api = "stat" if action == "stat" else "open"
    original = getattr(os, api)
    name = "sample" if action == "open_dir" else "native.so"

    def blocked(path, *args, **kwargs):
        if path == name and kwargs.get("dir_fd") is not None:
            raise PermissionError("private-value")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(scan.os, api, blocked)
        result = scan.compare(root, rows)
    assert result[0][1]["issues"] == [dict(path=MODULE, reason="unreadable")]
    assert "private-value" not in json.dumps(result)


@pytest.mark.parametrize("change", ["extra", "remove", "replace", "root", "write"])
def test_changes_between_the_two_passes_never_yield_a_stale_success(tree, monkeypatch, change):
    root, rows = tree
    walk = scan._walk

    def changing(*args, **kwargs):
        result = walk(*args, **kwargs)
        if kwargs["hashed"]:
            if change == "extra":
                put(root, SITE + "/new.txt")
            elif change == "remove":
                (root / PACKAGE).unlink()
            elif change == "replace":
                replacement = put(root.parent, "copy", (root / MODULE).read_bytes())
                replacement.replace(root / MODULE)
            elif change == "write":
                (root / MODULE).write_bytes(b"native-changed")
            else:
                root.rename(root.parent / "moved")
                root.mkdir()
        return result

    monkeypatch.setattr(scan, "_walk", changing)
    with pytest.raises(ValueError):
        scan.compare(root, rows)


def test_parent_directory_changed_during_read_is_rejected(tree, monkeypatch):
    root, rows = tree
    original = scan._file

    def changed(parent, name, *args):
        if name == "native.so":
            put(root, SITE + "/sample/late.txt")
        return original(parent, name, *args)

    monkeypatch.setattr(scan, "_file", changed)
    with pytest.raises(ValueError):
        scan.compare(root, rows)


def test_read_cut_short_does_not_return_success(tree, monkeypatch):
    root, rows = tree
    original = os.read

    def short(fd, count):
        return b"" if count == len(b"native") else original(fd, count)

    monkeypatch.setattr(scan.os, "read", short)
    assert scan.compare(root, rows)[0][1]["issues"] == [dict(path=MODULE, reason="changed")]


def test_inspection_report_is_scoped_to_the_pinned_edition(tree, monkeypatch):
    root, rows = tree
    target = "macos-arm64"
    review = [dict(keys=keys) for keys in ([0], [1], [4], [], [5])]
    raw = json.dumps(dict(release=scan.RELEASE, profiles={"standard/" + target: list(range(len(rows)))},
                          components=rows, index_sha256="b" * 64, server_sha256={"standard": "c" * 64},
                          operator_sha256="d" * 64, review=review, evidence_sha256="e" * 64)).encode()
    monkeypatch.setattr(scan, "REFERENCE", digest(raw))
    monkeypatch.setattr(scan, "host", lambda: target)
    with pytest.raises(ValueError):
        scan.inspect(root, "standard", raw + b" ")
    with pytest.raises(ValueError):
        scan.inspect(root, "google", raw)
    report = scan.inspect(root, "standard", raw)
    assert report["passed"] and report["target"] == target and report["reference_sha256"] == digest(raw)
    assert report["evidence_sha256"] == "e" * 64
    assert report["review"] == [dict(status=state) for state in
                                ("parent_matched", "matched", "matched", "test_only", "other_profile")]
    for k in ("generated_web_assets_checked", "license_review_complete", "full_sbom",
              "production_approved", "redistribution_approved", "signed"):
        assert report[k] is False
    put(root, NPM + "/unrecognized.js")
    (root / MODULE).unlink()
    (root / WASM).rename(root.parent / "absent")
    report = scan.inspect(root, "standard", raw)
    assert not report["passed"] and report["unexpected"] == {**NO_EXTRA, "npm": 1}
    assert report["review"][1:3] == [dict(status="difference"), dict(status="absent_optional")]
    assert root.name not in json.dumps(report) and "unrecognized.js" not in json.dumps(report)
