"""Version-bound origin comparisons use synthetic files and no network."""
from base64 import b64encode
from hashlib import sha256, sha512
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

_original_path = sys.path[:]
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import portal_origins as origins
    from portal_origins import _copies, _next, _pinned, _saxes, _vips
finally:
    sys.path[:] = _original_path


@pytest.mark.skipif(os.name != "posix", reason="Portal evidence inspection requires POSIX")
def test_pinned_reads_only_the_exact_regular_file(tmp_path):
    path = tmp_path.resolve() / "notice"
    raw = b"synthetic notice\r\n"
    digest = sha256(raw).hexdigest()
    path.write_bytes(raw)
    assert _pinned(path, digest) == raw
    alias = path.with_name("linked")
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        _pinned(alias, digest)
    path.write_bytes(raw.replace(b"\r", b""))
    with pytest.raises(ValueError):
        _pinned(path, digest)


def _manifest(name, version):
    return dict(name=name, version=version, license="MIT", repository={"type": "git", "url": "upstream"})


@pytest.mark.parametrize(("key", "name", "source_version"), [
    ("env", "@next/env", "16.4.6"),
    ("swc", "@next/swc-darwin-arm64", "0.0.0"),
])
def test_next_compares_json_and_allows_only_swc_release_version_substitution(key, name, source_version):
    origin = json.dumps(_manifest(name, source_version), indent=2).encode()
    package = _manifest(name, "16.4.6")
    assert _next(key, origin, json.dumps(package, sort_keys=True).encode()) is None
    for change in (dict(version="16.4.7"), dict(license="other"), dict(repository={"url": "other"}),
                   dict(extra=True), dict(name="unrelated")):
        with pytest.raises(ValueError):
            _next(key, origin, json.dumps(package | change).encode())
    with pytest.raises(ValueError):
        _next(key, json.dumps(_manifest(name, "16.4.5")).encode(), json.dumps(package).encode())


def test_saxes_publish_step_removes_one_exact_line_and_preserves_every_other_byte():
    prefix = b'{\n  "name": "saxes",\n'
    marker = b'  "private": true,\n'
    suffix = b'  "version": "6.0.0",\n  "license": "ISC"\n}\n'
    packaged = prefix + suffix
    assert _saxes(prefix + marker + suffix, packaged) is None
    for wrong in (b"", marker * 2, marker.lstrip(), marker.replace(b"true", b"false")):
        with pytest.raises(ValueError):
            _saxes(prefix + wrong + suffix, packaged)
    with pytest.raises(ValueError):
        _saxes(prefix + marker + suffix, packaged.rstrip())


def _client():
    # The real index.js is an empty marker, distinct from an absent file.
    return {"index.js": b"", "error.js": b"throw Error();\n",
            "package.json": json.dumps(_manifest("client-only", "0.0.1")).encode()}


def test_client_compares_all_three_files_including_empty_entry_point():
    files = _client()
    assert _copies(files, dict(reversed(list(files.items())))) is None
    for name in files:
        with pytest.raises(ValueError):
            _copies(files, files | {name: files[name] + b" "})


@pytest.mark.parametrize("unexpected", [False, True])
def test_even_identical_client_copies_must_have_the_expected_file_set(unexpected):
    files = _client()
    if unexpected:
        files["extra.js"] = b"another module"
    else:
        del files["index.js"]
    with pytest.raises(ValueError):
        _copies(files, dict(files))


def _vips_fixture():
    versions = {f"item{chr(97 + i)}": "1.0.0" for i in range(26)}
    versions.update({"aa-bb": "2.0.0", "vips": "8.18.7"})
    properties = "".join(f"VERSION_{k.upper().replace('-', '_')}={v}\n" for k, v in versions.items())
    body = b"\nThird party acknowledgements.\n"
    return (properties.encode(), b"# Third-party notices\n" + body, json.dumps(versions).encode(),
            b"# Sample package\n\nDescription.\n\n## Licensing\n" + body)


def test_vips_binds_translated_version_keys_and_complete_readme_notice():
    assert _vips(*_vips_fixture()) is None


@pytest.mark.parametrize("fault", [
    "duplicate-property", "missing-both", "wrong-release-both", "mismatched-dependency",
    "renamed-key", "different-body", "missing-heading", "truncated-readme", "extra-readme-line",
])
def test_vips_rejects_incomplete_or_mismatched_origin(fault):
    props, notices, versions, readme = _vips_fixture()
    if fault == "duplicate-property":
        props += b"VERSION_AA_BB=2.0.0\n"
    elif fault == "missing-both":
        props = props.replace(b"VERSION_AA_BB=2.0.0\n", b"")
        subset = json.loads(versions)
        del subset["aa-bb"]
        versions = json.dumps(subset).encode()
    elif fault == "wrong-release-both":
        props = props.replace(b"8.18.7", b"8.18.6")
        versions = versions.replace(b"8.18.7", b"8.18.6")
    elif fault == "mismatched-dependency":
        versions = versions.replace(b"2.0.0", b"2.0.1")
    elif fault == "renamed-key":
        versions = versions.replace(b"aa-bb", b"aa_bb")
    elif fault == "different-body":
        notices = notices.replace(b"Third party", b"Different")
    elif fault == "missing-heading":
        readme = readme.replace(b"## Licensing", b"## Other")
    elif fault == "truncated-readme":
        readme = readme[:-1]
    elif fault == "extra-readme-line":
        readme += b"extra\n"
    with pytest.raises(ValueError):
        _vips(props, notices, versions, readme)


@pytest.mark.parametrize("document", [
    b'{"version":"16.4.6","version":"16.4.6"}',
    b'{"repository":{"type":"git","type":"git"}}',
    b"null", b"[]",
])
def test_next_rejects_ambiguous_or_non_object_records_even_when_identical(document):
    with pytest.raises(ValueError):
        _next("env", document, document)


def _tar(entries):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, raw in entries:
            info = tarfile.TarInfo(name)
            if isinstance(raw, tuple):
                info.type, = raw
                info.linkname = "package/error.js"
                tar.addfile(info)
            else:
                info.size = len(raw)
                tar.addfile(info, io.BytesIO(raw))
    return data.getvalue()


def test_members_ignores_unrelated_next_files_but_compares_its_entire_client_copy():
    expected = {"package.json": b"{}", "license.md": b"notice",
                **{origins.COPY + name: data for name, data in _client().items()}}
    good = [("package/" + name, raw) for name, raw in expected.items()]
    assert origins._members(_tar(good + [("package/dist/server.js", b"unrelated")]), "next") == expected
    with pytest.raises(ValueError):
        origins._members(_tar(good + [("package/" + origins.COPY + "changed.js", b"new")]), "next")


@pytest.mark.parametrize("error", [
    "missing", "unexpected", "duplicate", "symlink", "hardlink", "no-prefix", "traversal", "oversized",
])
def test_standalone_member_list_is_exact_and_regular(error):
    files = _client()
    entries = [("package/" + k, v) for k, v in files.items() if k != "index.js"]
    entries += {
        "missing": [], "unexpected": [("package/index.js", b""), ("package/extra", b"bad")],
        "duplicate": [("package/index.js", b"")] * 2,
        "symlink": [("package/index.js", (tarfile.SYMTYPE,))], "hardlink": [("package/index.js", (tarfile.LNKTYPE,))],
        "no-prefix": [("index.js", b"")], "traversal": [("package/../index.js", b"")],
        "oversized": [("package/index.js", b"a" * 100_001)],
    }[error]
    with pytest.raises(ValueError):
        origins._members(_tar(entries), "client")


@pytest.fixture
def fake_fetch(monkeypatch, tmp_path):
    """Drive the real staging logic without allowing even one external curl."""
    calls, catalog, replies = [], {}, {}
    monkeypatch.setattr(origins, "_sources", lambda: catalog)

    def fake_curl(command, *, check):
        assert check and command[:2] == ["curl", "-q"]
        assert command[command.index("--proto") + 1] == "=https"
        assert not {"-L", "--location", "--location-trusted", "-k", "--insecure"}.intersection(command)
        assert "--max-time" in command and "--max-filesize" in command
        dest = Path(command[command.index("--output") + 1])
        assert not dest.exists()
        calls.append(command[-1])
        reply = replies[command[-1]]
        if isinstance(reply, int):
            dest.write_bytes(b"partial download")
            raise subprocess.CalledProcessError(reply, command)
        dest.write_bytes(reply)

    monkeypatch.setattr(origins.subprocess, "run", fake_curl)
    return tmp_path.resolve() / "cache", catalog, replies, calls


_GNU = "https://www.gnu.org/licenses/lgpl-3.0.txt"
_TEXT = b"Reference copy\n"


def _entry(url):
    return {"url": url, "sha256": sha256(_TEXT).hexdigest()}


@pytest.mark.parametrize("key,url", [
    ("../private", _GNU), (".hidden", _GNU), ("site", "http://registry.npmjs.org/item"),
    ("site", "https://registry.npmjs.org.example.org/item"), ("site", "https://www.gnu.org@evil.example/item"),
])
def test_invalid_source_is_refused_before_subprocess(fake_fetch, key, url):
    cache, catalog, _, calls = fake_fetch
    catalog[key] = _entry(url)
    with pytest.raises(ValueError):
        origins.fetch(cache)
    assert not calls


@pytest.mark.skipif(os.name != "posix", reason="Portal evidence inspection requires POSIX")
@pytest.mark.parametrize("status", [6, 7, 28])
def test_gnu_transport_failure_allows_only_pinned_mirror_and_discards_partial_file(fake_fetch, status):
    cache, catalog, replies, calls = fake_fetch
    catalog["lgpl3"] = _entry(_GNU)
    replies.update({_GNU: status, origins.LGPL_MIRROR: _TEXT})
    assert origins.fetch(cache)["captured"] == 1
    assert calls == [_GNU, origins.LGPL_MIRROR]
    assert [p.name for p in cache.iterdir()] == ["lgpl3"]
    assert (cache / "lgpl3").read_bytes() == _TEXT
    with pytest.raises(FileExistsError):
        origins.fetch(cache)
    assert len(calls) == 2


@pytest.mark.parametrize(("key", "status"), [("lgpl3", 22), ("lgpl3", 60), ("next-license", 28)])
def test_no_fallback_for_http_or_certificate_errors_or_other_documents(fake_fetch, key, status):
    cache, catalog, replies, calls = fake_fetch
    catalog[key] = _entry(_GNU)
    replies[_GNU] = status
    with pytest.raises(subprocess.CalledProcessError):
        origins.fetch(cache)
    assert calls == [_GNU] and not list(cache.iterdir())


@pytest.mark.skipif(os.name != "posix", reason="Portal evidence inspection requires POSIX")
@pytest.mark.parametrize("mirror", [False, True])
def test_changed_bytes_never_fall_back_or_publish_an_incomplete_catalog(fake_fetch, mirror):
    cache, catalog, replies, calls = fake_fetch
    registry = "https://registry.npmjs.org/demo"
    catalog.update({"lgpl3": _entry(_GNU), "demo": _entry(registry)})
    replies.update({registry: _TEXT, _GNU: 28 if mirror else b"redirect body", origins.LGPL_MIRROR: b"changed"})
    with pytest.raises(ValueError):
        origins.fetch(cache)
    assert calls.count(origins.LGPL_MIRROR) == int(mirror)
    assert not list(cache.iterdir())


def _encoded(value):
    return json.dumps(value).encode()


@pytest.mark.skipif(os.name != "posix", reason="Portal evidence inspection requires POSIX")
@pytest.mark.parametrize("fault", [
    None, "name", "license", "version", "integrity", "commit", "attestation", "subject", "manifest", "archive",
])
def test_verified_announcement_binds_registry_inventory_and_cached_package(tmp_path, fault):
    root = tmp_path.resolve()
    manifest = _encoded(_manifest("@next/env", "16.4.6"))
    tarball = _tar([("package/package.json", manifest)])
    checksum = sha512(tarball)
    key = checksum.hexdigest()
    blob = root / "_cacache/content-v2/sha512" / key[:2] / key[2:4] / key[4:]
    blob.parent.mkdir(parents=True)
    blob.write_bytes(tarball)
    row = dict(name="@next/env", version="16.4.6", license="MIT",
               integrity="sha512-" + b64encode(checksum.digest()).decode(),
               sha256=sha256(tarball).hexdigest(), manifest_sha256=sha256(manifest).hexdigest())
    registry = dict(name=row["name"], version=row["version"], license=row["license"],
                    dist={"integrity": row["integrity"]})
    if fault in ("name", "license", "version"):
        registry[fault] = "changed"
    elif fault == "integrity":
        registry["dist"]["integrity"] = "sha512-changed"
    elif fault == "archive":
        row["sha256"] = "f" * 64
    elif fault == "manifest":
        row["manifest_sha256"] = "0" * 64
    subject = {"digest": {"sha512": key if fault != "subject" else "0" * 128}}
    payload = b64encode(_encoded({"subject": [subject]})).decode()
    entry = {"predicateType": "https://slsa.dev/provenance/v1", "bundle": {"dsseEnvelope": {"payload": payload}}}
    att = _encoded({"attestations": [entry]})
    verified = {"env": dict(attestation_sha256=sha256(att).hexdigest(),
                            commit="0" * 40 if fault == "commit" else origins.NEXT)}
    cache = {"env.json": _encoded(registry), "env.att": att + b" " if fault == "attestation" else att}
    if fault is None:
        assert origins._registry("env", row, cache, verified, root) == {"package.json": manifest}
    else:
        with pytest.raises(ValueError):
            origins._registry("env", row, cache, verified, root)


@pytest.mark.parametrize(("key", "kind"), [
    ("sx", "revision"), ("client", "copy"), ("vips", "attested"), ("swc", "attested"), ("env", "attested"),
])
def test_attaching_comparisons_preserves_all_original_categories_and_evidence(key, kind):
    files = {"notices/npm/0001/0001.txt": b"original package data"}
    original = next(iter(files))
    row = dict(name=origins.NAMES[key], version="synthetic", integrity="sha512-synthetic",
               sha256="a" * 64, manifest_sha256="b" * 64, status="direct notice missing",
               origins={original: "package/README.md"}, supplements=[original], notices=[], nested=[])
    rows = {key: row, "next": {"sha256": "c" * 64}}
    verified = {k: {"workflow": "demo.yml", "commit": origins.COMMITS[k]} for k in ("env", "swc", "next", "vips")}
    copies = {name: sha256(data).hexdigest() for name, data in _client().items()}
    labels = {name for name, _ in origins.PUBLISH[key]}
    sources = {label: label.encode() for label in labels}
    names = labels | {key + ".json", key + ".att", key + "-manifest", "next.json", "next.att",
                      "libvips-meson", "sx-readme"}
    catalog = {name: {"url": f"https://example.org/{name}", "sha256": sha256(name.encode()).hexdigest()}
               for name in names}
    origins._attach(key, rows, verified, sources, catalog, files, copies)
    assert row["comparison"]["kind"] == kind and row["comparison"]["remaining"]
    assert row["status"] == "direct notice missing"
    assert row["supplements"] == [original] and not row["notices"] and not row["nested"]
    assert files[original] == b"original package data" and row["origins"][original] == "package/README.md"
    assert set(row["upstream"]) == set(files) - {original}
    assert set(row["origins"]) == set(files)
    check = files[f"notices/origins/check-{key}.txt"].decode()
    assert row["integrity"] in check and row["manifest_sha256"] in check
    for label in labels:
        assert files[f"notices/origins/{label}.txt"] == sources[label]
        assert catalog[label]["url"] in check and catalog[label]["sha256"] in check
    if key == "client":
        assert all(value in check for value in copies.values())
        assert not row["comparison"]["commit"] and len(row["upstream"]) == 1
    else:
        assert row["comparison"]["commit"] == origins.COMMITS[key] and origins.COMMITS[key] in check
    with pytest.raises(ValueError):
        origins._attach(key, rows, verified, sources, catalog, files, copies)


@pytest.mark.skipif(os.name != "posix", reason="Portal evidence inspection requires POSIX")
@pytest.mark.parametrize("changed", ["catalog", "source", "verified", "missing-signature"])
def test_assembly_checks_frozen_inputs_before_reading_package_cache(tmp_path, monkeypatch, changed):
    root = tmp_path.resolve()
    monkeypatch.setattr(origins, "_original", lambda path: ({}, {}))
    lock = root / "catalog"
    data = _encoded({"lgpl3": _entry(_GNU)})
    monkeypatch.setattr(origins, "LOCK", lock)
    monkeypatch.setattr(origins, "LOCK_PIN", sha256(data).hexdigest())
    lock.write_bytes(data + b" " if changed == "catalog" else data)
    (root / "lgpl3").write_bytes(b"updated" if changed == "source" else _TEXT)
    verified = root / "verified"
    record = _encoded({"verified": [{"key": k} for k in ("env", "swc", "next", "vips")
                                    if not (changed == "missing-signature" and k == "next")]})
    monkeypatch.setattr(origins, "VERIFICATION_PIN", sha256(record).hexdigest())
    verified.write_bytes(record + b" " if changed == "verified" else record)
    with pytest.raises(ValueError):
        origins.assemble(root / "original", root, verified, root / "unused")


def test_build_will_not_replace_a_prior_review(tmp_path):
    old = tmp_path / (origins.NAME + ".zip")
    old.write_bytes(b"previous review")
    with pytest.raises(ValueError):
        origins.build(old)
    assert old.read_bytes() == b"previous review"
