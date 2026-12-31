"""Offline field media evidence, including the two distinct ARM64 platforms."""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

import pytest

from scripts.portal_inventory import medium as m


SITES = [ed + "/" + cpu for cpu in ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")
         for ed in ("standard", "google")]
QA = {"pytest", "iniconfig", "packaging", "pluggy", "pygments"}
SERVER = "wheels/demo_core-1.0-py3-none-any.whl"
NPM = "npm/next/next-1.0.tgz"
IMPORT = "node_modules/@types/jsdom/node_modules/undici-types"


def _json(value):
    return json.dumps(value, sort_keys=True).encode()


def _zip(files):
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buf.getvalue()


def _wheel(name, version="1.0"):
    prefix = f"{name}-{version}.dist-info/"
    metadata = f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\nLicense-Expression: MIT\n\n"
    return _zip({prefix + "METADATA": metadata.encode(), prefix + "licenses/CREDITS": b"full license",
                 name + "/example.so": b"example module", name + "/__init__.py": b"raise RuntimeError()"})


def _tar(entries):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as bundle:
        for name, data in entries:
            descriptor = tarfile.TarInfo(name)
            descriptor.size = len(data)
            bundle.addfile(descriptor, BytesIO(data))
    return buf.getvalue()


def _lock(path, data):
    return dict(name=path.split("node_modules/")[-1], version="1.0", license="MIT", path=path,
                integrity="sha512-" + b64encode(sha512(data).digest()).decode(), optional=False, dev=False)


def _pack(files, fault=None):
    pins = {k: "sha512:" + sha512(v).hexdigest() if k.startswith("npm/") else "sha256:" + m.digest(v)
            for k, v in files.items()}
    if fault == "undeclared":
        del pins[SERVER]
    if fault == "wrong_pin":
        pins[NPM] = "sha512:" + "a" * 128
    return _zip({**files, "dependencies.json": _json(dict(files=pins))})


@pytest.fixture
def release(monkeypatch):
    js = _json({"name": "next", "version": "1.0"})
    source = b"throw Error('must never run')"
    monkeypatch.setattr(m.replacement, "NEXT_MANIFEST", m.digest(js))
    monkeypatch.setattr(m.replacement, "ORIGINAL", {"index.js": m.digest(source)})
    qa = {name: _wheel(name) for name in QA}
    monkeypatch.setattr(m, "QA", {name: m.digest(body) for name, body in qa.items()})
    nested = "npm/" + IMPORT.removeprefix("node_modules/") + "/undici-types-1.0.tgz"
    files = {SERVER: _wheel("demo_core"),
             NPM: _tar([("package/package.json", js), ("package/LICENSE", b"full license"),
                        ("package/dist/module.node", b"native"), ("package/dist/compiled/semver/index.js", source)]),
             nested: _tar([("types/package.json", _json({"name": "undici-types", "version": "1.0"}))])}
    files.update({f"wheels/{name}-1.0-py3-none-any.whl": body for name, body in qa.items()})
    npm = [_lock("node_modules/next", files[NPM]), _lock(IMPORT, files[nested]),
           _lock("node_modules/not-installed", b"unused")]
    npm[1]["dev"] = True
    npm[2]["optional"] = True
    editions = {ed: {"python": {"demo-core": dict(version="1.0", allowed_sha256=[m.digest(files[SERVER])])}}
                for ed in ("standard", "google")}
    return files, dict(npm=npm, editions=editions)


def _collect(monkeypatch, release, *, changed=None, fault=None, items=(), sites=SITES):
    files, locks = release
    default = _pack(files)
    last = _pack(changed if changed is not None else files, fault)
    monkeypatch.setattr(m, "packages", lambda _: ((site, site + ".zip", last if site == sites[-1] else default)
                                                 for site in sites))
    notices = {}
    return m.collect(None, locks, items, notices), notices


def test_six_targets_remain_distinct_when_package_bytes_are_shared(monkeypatch, release):
    report, notices = _collect(monkeypatch, release)
    assert report["count_by_kind"] == {"npm": 2, "wheel": 6}
    rows = {row["name"]: row for row in report["packages"]}
    assert all(set(row["targets"]) == set(SITES) for row in rows.values())
    assert {k for k, row in rows.items() if row["role"] == "qa"} == QA
    assert rows["demo-core"]["role"] == "python"
    assert rows["demo-core"]["native_files"]["demo_core/example.so"] == m.digest(b"example module")
    assert rows["undici-types"]["lock_path"] == IMPORT and rows["undici-types"]["role"] == "build"
    assert rows["next"]["native_files"]["dist/module.node"] == m.digest(b"native")
    assert rows["next"]["matched_files"]["dist/compiled/semver/index.js"] == m.replacement.ORIGINAL["index.js"]
    assert report["unused_npm_paths"] == ["node_modules/not-installed"]
    assert all(pack["current_media"] == ("/ubuntu-" in site) for site, pack in report["archives"].items())
    assert not report["full_sbom"] and not report["production_approved"] and not report["redistribution_approved"]
    assert notices == {"notices/" + m.digest(b"full license") + ".txt": b"full license"}


@pytest.mark.parametrize("fault", ["undeclared", "wrong_pin", "missing_server", "wrong_platform_lock",
                                   "moved_member", "changed_version", "duplicate_lock", "missing_qa", "changed_qa"])
def test_corruption_or_coverage_gap_in_just_one_transfer_stops_the_review(monkeypatch, release, fault):
    files, locks = release
    changed = dict(files)
    if fault == "missing_server":
        del changed[SERVER]
    elif fault == "changed_version":
        locks["editions"]["google"]["python"]["demo-core"]["version"] = "1.1"
    elif fault == "wrong_platform_lock":
        locks["editions"]["google"]["python"]["demo-core"]["allowed_sha256"] = ["0" * 64]
    elif fault == "moved_member":
        changed["wheels/other.whl"] = changed.pop(SERVER)
    elif fault == "duplicate_lock":
        locks["npm"].append(dict(locks["npm"][0]))
    elif fault == "missing_qa":
        del changed["wheels/pytest-1.0-py3-none-any.whl"]
    elif fault == "changed_qa":
        changed["wheels/pytest-1.0-py3-none-any.whl"] = _wheel("pytest", "2.0")
    with pytest.raises(ValueError):
        _collect(monkeypatch, release, changed=changed, fault=fault)


@pytest.mark.parametrize("package", ["npm", "python"])
def test_unrecognized_package_has_an_actionable_error(monkeypatch, release, package):
    _, locks = release
    if package == "npm":
        # A matching name at the root cannot replace the nested lock entry.
        locks["npm"][1]["path"] = "node_modules/undici-types"
    else:
        del locks["editions"]["google"]["python"]["demo-core"]
    with pytest.raises(ValueError, match="잠금"):
        _collect(monkeypatch, release)


@pytest.mark.parametrize("fault", ["wheel", "nested", "other_npm", "version"])
def test_top_level_evidence_cannot_be_borrowed_from_another_package(monkeypatch, release, fault):
    files, _ = release
    item = dict(group="npm", name="next", version="1.0", installed_files={}, evidence=m.digest(files[NPM]))
    _collect(monkeypatch, release, items=[item])
    if fault == "wheel":
        item["evidence"] = m.digest(files[SERVER])
    elif fault == "version":
        item["version"] = "2.0"
    else:
        item["evidence"] = next(m.digest(value) for key, value in files.items() if "/undici-types/" in key)
        if fault == "nested":
            item["name"] = "undici-types"
    with pytest.raises(ValueError, match="npm 원본"):
        _collect(monkeypatch, release, items=[item])


@pytest.mark.parametrize("sites", [SITES[:-1], [*SITES[:-1], "google/other"], [*SITES[:-1], SITES[0]]])
def test_six_archive_count_alone_is_not_coverage(monkeypatch, release, sites):
    with pytest.raises(ValueError):
        _collect(monkeypatch, release, sites=sites)


@pytest.mark.parametrize("case", ["conflict", "absent_parent", "wrong_tarball", "changed_nested_file"])
def test_npm_claims_must_refer_to_observed_and_consistent_files(monkeypatch, release, case):
    item = dict(group="npm-nested", entry="next/dist/compiled/semver/package.json",
                installed_files={"index.js": "0" * 64})
    if case == "absent_parent":
        item["entry"] = "missing/dist/compiled/sub/package.json"
    elif case == "changed_nested_file":
        item["entry"] = "next/dist/package.json"
        item["installed_files"] = {"module.node": "0" * 64}
    elif case == "wrong_tarball":
        item = dict(group="npm", name="next", installed_files={}, evidence="0" * 64)
    with pytest.raises(ValueError):
        _collect(monkeypatch, release, items=[item])


@pytest.mark.parametrize("fault", ["integrity", "name", "version", "traversal", "absolute_member", "duplicate"])
def test_npm_uses_lock_integrity_name_version_and_unambiguous_paths(fault):
    entries = [("package/package.json", _json(dict(name="demo", version="1.0")))]
    if fault == "duplicate":
        entries.append(entries[0])
    elif fault == "traversal":
        entries.append(("package/../LICENSE", b"bad path"))
    elif fault == "absolute_member":
        entries.append(("package//NOTICE", b"bad path"))
    data = _tar(entries)
    lock = _lock("node_modules/demo", data)
    if fault in ("integrity", "name", "version"):
        lock[fault] = "different"
    with pytest.raises(ValueError):
        m._npm(data, lock, {}, {})


@pytest.mark.parametrize("text", [b"", b"bad\0text", b"\xff", b"x" * ((1 << 20) + 1)])
def test_notice_requires_bounded_utf8(text):
    notices = {}
    with pytest.raises(ValueError):
        m._text(notices, text)
    assert notices == {}


def test_reject_untrusted_field_before_opening_as_zip(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / m.FIELD).mkdir()
    (root / m.FIELD / (m.FIELD + ".zip")).write_bytes(b"not a field kit")
    monkeypatch.setattr(m, "ZipFile", lambda *_: pytest.fail("opened unverified ZIP"))
    with pytest.raises(ValueError):
        list(m.packages(root))


def test_real_delivery_when_available():
    folder = Path(__file__).resolve().parents[3] / "output"
    locks = folder / "Autograde-Portal-Inventory-R10.49.49/locks.json"
    reference = folder / "Autograde-Python-Review-R10.49.32.zip"
    if not all(path.is_file() for path in (locks, reference, folder / m.FIELD / (m.FIELD + ".zip"),
                                            *(folder / m.ORIGIN / (site + ".zip") for site in SITES[-2:]))):
        pytest.skip("Provide field ZIP, macOS samples, locks and .32 reference for byte-level comparison")
    with ZipFile(reference) as previous:
        items = json.loads(previous.read("web/index.json"))["items"]
    notices = {}
    report = m.collect(folder, json.loads(locks.read_bytes()), items, notices)
    assert report["count_by_kind"] == {"npm": 74, "wheel": 29}
    assert len(report["unused_npm_paths"]) == 24
    assert len(report["archives"]) == 6 and len(notices) == 75
    assert {p["name"]: p["sha256"] for p in report["packages"] if p["role"] == "qa"} == m.QA
    assert all(len(p["targets"]) == 6 for p in report["packages"] if p["role"] == "qa")
    for site in SITES:
        expected = 93 if site.startswith("google/") else 85
        assert report["archives"][site]["members"] == expected
        assert sum(site in package["targets"] for package in report["packages"]) == expected
