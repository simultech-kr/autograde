"""Offline fixtures for the Mac classroom's web component review."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_web_notices as report
finally:
    sys.path.pop(0)


ROOT = report._ROOT
NEXT = ROOT + "node_modules/next/"
COMPILED = ROOT + report._COMPILED
PREFIX = "notices/npm/"
INTEGRITY = "sha512-" + b64encode(bytes(range(64))).decode()


def encode(value):
    return json.dumps(value).encode()


def manifest(name, version="1.0.0"):
    return dict(name=name, version=version, license="MIT")


def fixture():
    packages = {"": {"dependencies": {"next": "1.0.0"}, "devDependencies": {"ui": "1.0.0"}}}
    files = {ROOT + "package.json": encode(packages[""])}
    for path in ("next", "ui", "ui/node_modules/deep", "@optional/absent"):
        name = path.split("node_modules/")[-1]
        leaf = name.split("/")[-1]
        record = manifest(name)
        packages["node_modules/" + path] = dict(
            **record, resolved=f"https://registry.npmjs.org/{name}/-/{leaf}-1.0.0.tgz",
            integrity=INTEGRITY, dev=path.startswith("ui"), optional=name.startswith("@optional/"))
        if not name.startswith("@optional/"):
            files[ROOT + "node_modules/" + path + "/package.json"] = encode(record)
    files[ROOT + "package-lock.json"] = encode(dict(lockfileVersion=3, packages=packages))
    files[COMPILED + "example/package.json"] = encode({"name": "example", "license": "ISC"})
    files[COMPILED + "example-other/package.json"] = encode({"name": "example", "version": "0.8.2"})
    files[COMPILED + "@babel/runtime/helpers/esm/package.json"] = encode({"type": "module", "dependencies": {}})
    files[COMPILED + "no-text/package.json"] = encode({"name": "no-text"})
    files[ROOT + "node_modules/ui/node_modules/deep/addon.node"] = b"opaque native payload"
    for i, path in enumerate((COMPILED + "@vercel/og/satori/LICENSE", COMPILED + "example-other/LICENSE",
                              COMPILED + "example/LICENSE", NEXT + "license.md"), 1):
        files[path] = files[PREFIX + f"0001/{i:04d}.txt"] = f"Notice number {i}".encode()
    files[ROOT + "node_modules/ui/LICENSE"] = files[PREFIX + "0002/0001.txt"] = b"UI"
    files[ROOT + "node_modules/ui/node_modules/deep/NOTICE"] = files[PREFIX + "0003/0001.txt"] = b"Deep dep"
    return files


def inspect(data, *, stale=None):
    stream = BytesIO()
    index = {}
    with ZipFile(stream, "w") as archive:
        for key, contents in data.items():
            archive.writestr(key, contents)
            index[key] = [sha256(contents).hexdigest(), False]
    if stale:
        index[stale][0] = "0" * 64
    with ZipFile(stream) as archive:
        return report.collect(archive, index)


def test_derive_from_installed_manifests_and_shipped_text_only():
    data = fixture()
    rows, new_files = inspect(data)
    assert not new_files
    assert len(rows) == 7
    assert all(set(r) == {"group", "name", "version", "license", "source", "notices"} for r in rows)
    assert all(r["source"] in data for r in rows)
    assert {t for r in rows for t in r["notices"]} == {path.removeprefix("notices/") for path in data if path.startswith(PREFIX)}
    assert [r["name"] for r in rows if r["group"] == "npm"] == ["next", "ui", "deep"]
    assert rows[0]["notices"] == ["npm/0001/0004.txt"]
    assert rows[2]["notices"] == ["npm/0003/0001.txt"]
    compiled = {r["source"].removeprefix(COMPILED): r for r in rows if r["group"] == "next"}
    assert compiled["example/package.json"]["version"] == ""
    assert compiled["example/package.json"]["license"] == "ISC"
    assert compiled["example/package.json"]["notices"] == ["npm/0001/0003.txt"]
    assert compiled["example-other/package.json"]["version"] == "0.8.2"
    assert compiled["example-other/package.json"]["license"] == ""
    assert not compiled["no-text/package.json"]["notices"]
    assert compiled["@vercel/og/satori/LICENSE"]["notices"] == ["npm/0001/0001.txt"]


def test_signatures_and_member_order_do_not_change_notices():
    data = fixture()
    before = inspect(data)
    data[ROOT + "node_modules/ui/node_modules/deep/addon.node"] = b"signed binary"
    assert inspect(dict(reversed(data.items()))) == before


@pytest.mark.parametrize("key", [NEXT + "package.json", COMPILED + "example/package.json",
                                 COMPILED + "example/LICENSE", PREFIX + "0001/0003.txt"])
def test_index_must_match_source_and_copy(key):
    with pytest.raises(ValueError):
        inspect(fixture(), stale=key)


@pytest.mark.parametrize("path,value", [
    (NEXT + "license.md", None),
    (PREFIX + "0001/0001.txt", b"Different"),
    (PREFIX + "0001/0005.txt", b"Extra"),
    (ROOT + "node_modules/ui/package.json", None),
    (NEXT + "package.json", encode(manifest("other"))),
    (NEXT + "package.json", encode(manifest("next", "9.9.9"))),
    (NEXT + "package.json", encode(dict(manifest("next"), license="ISC"))),
    (NEXT + "package.json", b'{"name":"next","version":"1.0.0","name":"next","license":"MIT"}'),
    (ROOT + "node_modules/not-in-lock/package.json", encode(manifest("not-in-lock"))),
    (ROOT + "node_modules/@optional/absent/README", b"Missing manifest"),
    (COMPILED + "example/package.json", None),
    (COMPILED + "example/package.json", b'{"name":"<html>"}'),
    (COMPILED + "example/package.json", b'{"name":"example","version":false}'),
    (COMPILED + "example/package.json", b'{"name":"example","license":["MIT"]}'),
    (COMPILED + "@babel/runtime/helpers/esm/package.json", b'{"type":"module","license":"MIT"}'),
    (COMPILED + "no-text/package.json", b'{"type":"module"}'),
    (COMPILED + "no-text/package.json", b" " * (1 + (1 << 20))),
    (ROOT + "package-lock.json", b'{"lockfileVersion":2}'),
])
def test_ambiguous_or_changed_evidence_is_rejected(path, value):
    data = fixture()
    if value is None:
        del data[path]
    else:
        data[path] = value
    with pytest.raises(ValueError):
        inspect(data)


def upstream():
    project = dict(dependencies={"@next/env": "1.0.0"})
    record = manifest("@next/env")
    lock = {"": project, "node_modules/@next/env": dict(
        **record, resolved="https://registry.npmjs.org/@next/env/-/env-1.0.0.tgz", integrity=INTEGRITY)}
    text = b"Project source text"
    return {ROOT + "package.json": encode(project),
            ROOT + "node_modules/@next/env/package.json": encode(record),
            ROOT + "package-lock.json": encode(dict(lockfileVersion=3, packages=lock)),
            "notices/origins/check-env.txt": f"@next/env 1.0.0\n{INTEGRITY}\n{sha256(text).hexdigest()}".encode(),
            "notices/origins/next-license.txt": text}


def test_pinned_upstream_document_link_excludes_the_check_sheet():
    rows, _ = inspect(upstream())
    assert rows[0]["notices"] == ["origins/next-license.txt"]


def test_upstream_partial_digest_match_is_not_accepted():
    data = upstream()
    data["notices/origins/check-env.txt"] += b"0"
    with pytest.raises(ValueError):
        inspect(data)


@pytest.mark.parametrize("key", ["@next/env", "1.0.0", INTEGRITY, sha256(b"Project source text").hexdigest()])
def test_upstream_name_version_integrity_and_text_have_to_match(key):
    data = upstream()
    path = "notices/origins/check-env.txt"
    data[path] = data[path].replace(key.encode(), b"bogus")
    with pytest.raises(ValueError):
        inspect(data)


def test_isolated_import_from_trusted_scripts_path(tmp_path):
    result = subprocess.run([sys.executable, "-IB", "-c",
                             "import sys; sys.path.insert(0,sys.argv[1]); import mac_trial_web_notices",
                             str(Path(report.__file__).parent)], cwd=tmp_path, capture_output=True, timeout=15)
    assert result.returncode == 0
