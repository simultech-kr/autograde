"""Offline installation-to-npm evidence checks using tiny local tarballs."""
from base64 import b64encode
from hashlib import sha256, sha512
import io
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    from portal_notices_npm import collect
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution inspection requires POSIX")
MANIFEST = b'{"name":"@example/portal","version":"1.2.3","license":"MIT"}'


def tar(entries):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as package:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            if isinstance(data, tuple):
                info.type, info.linkname = data
                package.addfile(info)
            else:
                info.size = len(data)
                package.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def fixture(tmp_path, entries=(), *, prefix="package", manifest=MANIFEST, tgz=None):
    data = tgz if tgz is not None else tar([(prefix + "/package.json", manifest), *entries])
    cache = tmp_path.resolve()
    digest = sha512(data).hexdigest()
    blob = cache / "_cacache/content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
    blob.parent.mkdir(parents=True)
    blob.write_bytes(data)
    packages = {"": {"dependencies": {"@example/portal": "1.2.3"}}}
    inventory = dict(schema="autograde.installation-review.v1", passed=True, changed_sources=[],
                     components=[dict(ecosystem="python", path="unrelated")])
    for name, optional in (("@example/portal", False), ("other-platform", True)):
        pin = sha512(b"no local archive" if optional else data).digest()
        path = "node_modules/" + name
        spec = dict(version="1.2.3", license="MIT", optional=optional, dev=False,
                    integrity="sha512-" + b64encode(pin).decode("ascii"))
        url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-1.2.3.tgz"
        packages[path] = dict(spec, resolved=url)
        inventory["components"].append(dict(spec, name=name, path=path, first_party=False, ecosystem="npm",
                                           manifest_sha256=None if optional else sha256(manifest).hexdigest(),
                                           status="optional_absent" if optional else "present"))
    return json.dumps(dict(lockfileVersion=3, packages=packages)).encode(), inventory, cache, blob


def test_scoped_packages_preserve_original_direct_and_embedded_notices_at_unique_safe_paths(tmp_path):
    entries = [("node v24.19/LICENSE.md", b"copyright\r\n"), ("node v24.19/ThirdPartyNoticeText.txt", b"notice"),
               ("node v24.19/lib/LICENSE.md", b"nested text"), ("node v24.19/compiler/LICENCE", b"third party"),
               ("node v24.19/COPYING", b"copying"), ("node v24.19/README.md", b"unrelated"),
               ("node v24.19/postinstall.js", b"never execute"), ("node v24.19/license.js", b"not a notice")]
    lock, inv, cache, blob = fixture(tmp_path, entries, prefix="node v24.19")
    rows, files = collect(lock, inv, cache)
    row, = rows
    assert row["path"] == "node_modules/@example/portal" and row["name"] == "@example/portal"
    assert row["sha256"] == sha256(blob.read_bytes()).hexdigest()
    assert row["version"] == "1.2.3" and row["license"] == "MIT"
    assert len(row["notices"]) == 3 and len(row["nested"]) == 2 and not row["supplements"]
    assert {row["origins"][p]: raw for p, raw in files.items()} == dict(entries[:5])
    assert all(row["origins"][p].count("/") == 1 for p in row["notices"])
    assert all(p.startswith("notices/npm/") and p.endswith(".txt") and ".." not in p for p in files)
    assert len({p.casefold() for p in files}) == len(files)
    assert (rows, files) == collect(lock, inv, cache)


@pytest.mark.parametrize("nested", [True, False])
def test_missing_root_notice_is_preserved_and_never_inferred_from_nested_text(tmp_path, nested):
    lock, inv, cache, _ = fixture(tmp_path, [("package/lib/NOTICE", b"vendor")] if nested else [])
    rows, files = collect(lock, inv, cache)
    row, = rows
    assert row["notices"] == [] and row["license"] == "MIT"
    assert len(files) == len(row["nested"]) == int(nested)


@pytest.mark.parametrize("fault", ["absent", "sha512", "link", "hardlink", "parent_link", "pipe"])
def test_refuse_missing_or_replaced_cache_content(tmp_path, fault):
    lock, inv, cache, blob = fixture(tmp_path)
    target = tmp_path / "outside"
    if fault == "absent":
        blob.unlink()
    elif fault == "sha512":
        blob.write_bytes(b"truncated")
    elif fault == "hardlink":
        target.hardlink_to(blob)
    elif fault == "pipe":
        blob.unlink()
        os.mkfifo(blob)
    else:
        source = blob if fault == "link" else blob.parent
        source.rename(target)
        source.symlink_to(target)
    with pytest.raises(ValueError):
        collect(lock, inv, cache)


@pytest.mark.parametrize("fault", ["failed", "mismatch", "omission", "duplicate", "required_absent",
                                   "modified_manifest", "pin", "path", "license", "optional_present", "source"])
def test_observed_packages_and_lock_must_match_exactly(tmp_path, fault):
    lock, inv, cache, _ = fixture(tmp_path)
    item = inv["components"][1]
    if fault == "failed":
        inv["passed"] = False
    elif fault == "source":
        inv["changed_sources"] = ["web/package-lock.json"]
    elif fault == "omission":
        inv["components"].pop()
    elif fault == "duplicate":
        inv["components"].append(item)
    elif fault == "required_absent":
        item.update(status="optional_absent", manifest_sha256=None)
    elif fault == "modified_manifest":
        item["manifest_sha256"] = "0" * 64
    elif fault == "optional_present":
        inv["components"][-1].update(status="present", manifest_sha256=item["manifest_sha256"])
    elif fault == "pin":
        item["integrity"] = inv["components"][-1]["integrity"]
    elif fault == "path":
        item["path"] = "node_modules/unrelated"
    elif fault == "license":
        item["license"] = "changed"
    else:
        item["status"] = "mismatch"
    with pytest.raises(ValueError):
        collect(lock, inv, cache)


@pytest.mark.parametrize("entry", [
    ("package/LICENSE", (tarfile.SYMTYPE, "../target")), ("package/NOTICE", (tarfile.LNKTYPE, "package/secret")),
    ("package/NOTICE", (tarfile.FIFOTYPE, "")), ("package/../COPYING", b"outside"),
    ("/abs/LICENSE", b"outside"), ("package//LICENSE", b"text"), ("other/NOTICE", b"second root"),
    ("package/NOTICE", b"ab\x00c"), ("package/LICENSE", b"\xff"), ("package/LICENSE", b"a" * (1 + 2**20)),
    ("package/Package.json", b"duplicate"), (r"package\LICENSE", b"text"),
])
def test_unusable_tar_members_are_rejected_before_reporting(tmp_path, entry):
    lock, inv, cache, _ = fixture(tmp_path, [entry])
    with pytest.raises(ValueError):
        collect(lock, inv, cache)


def test_pinned_tar_still_needs_identity_and_license_consistency(tmp_path):
    lock, inv, cache, _ = fixture(tmp_path, manifest=MANIFEST.replace(b"MIT", b"BSD"))
    with pytest.raises(ValueError, match="package.json"):
        collect(lock, inv, cache)


@pytest.mark.parametrize("data", [b"not gzip", tar([("package/README.md", b"no manifest")]),
                                  tar([("package/package.json", MANIFEST)])[:-4]])
def test_corrupt_or_incomplete_pinned_archives_fail(tmp_path, data):
    lock, inv, cache, _ = fixture(tmp_path, tgz=data)
    with pytest.raises(ValueError):
        collect(lock, inv, cache)
