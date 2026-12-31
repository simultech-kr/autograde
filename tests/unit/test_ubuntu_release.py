"""Changing the selected course release must not silently mix operators, media or catalogs."""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from types import ModuleType
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX Ubuntu release tools", allow_module_level=True)

from scripts import build_publication_handoff as pub, ubuntu_release as releases


@pytest.mark.parametrize("invalid", [None, [], True, "../delivery", "ac34029ae9c", "AC34029AE9C2", "latest", ""])
def test_release_requires_reviewed_identifier(invalid):
    with pytest.raises(ValueError):
        releases.resolve(invalid)
    with pytest.raises(ValueError):
        pub.filename("google", "amd64", release=invalid)


@pytest.mark.parametrize("version", releases.PROFILES)
def test_exact_snapshot_and_independent_reproducibility(version, monkeypatch):
    profile = releases.resolve(version)
    profile.check_evidence()
    with pytest.raises(FrozenInstanceError):
        profile.candidate = "changed"
    with pytest.raises(TypeError):
        profile.archives["standard"] = "changed"
    with pytest.raises(TypeError):
        releases.PROFILES[version] = None
    launcher = pub.installer.build(release=version)
    assert sha256(launcher).hexdigest() == profile.installer
    module = ModuleType("scripts.portal_installer.offline_inputs")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    with ZipFile(BytesIO(launcher)) as archive:
        exec(compile(archive.read("scripts/portal_installer/offline_inputs.py"), "<inputs>", "exec"), module.__dict__)
    assert module.RELEASE == version and module.RUNTIMES == pub.installer.PINS
    assert module.ARCHIVES == profile.archives and module.SERVERS == profile.servers
    ops = pub.ops.contents(release=version)
    original = pub.ops.review.first._archive(ops, profile.kit + "/")
    assert sha256(original).hexdigest() == profile.operations
    assert profile.kit.encode() in ops["START.html"]
    with ZipFile(BytesIO(ops[pub.ops.TOOL])) as check:
        assert check.read("portal_boot.py") == ops["portal_boot.py"]
        restart = check.read("reboot_check.py")
        assert sha256(ops["portal_boot.py"]).hexdigest().encode() in restart
    for tag, candidate in releases.PROFILES.items():
        for ed, digest in candidate.manifests.items():
            binding = f'"{digest}": ("{tag}", "{ed}")'.encode()
            assert (binding in restart) == (binding in ops["portal_boot.py"]) == (tag == version)
            assert (candidate.archives[ed].encode() in launcher) == (tag == version)
            assert (candidate.servers[ed].encode() in launcher) == (tag == version)
        if tag != version:
            assert tag.encode() not in ops["START.html"]
            assert tag.encode() not in launcher


@pytest.mark.parametrize("key", ["candidate", "revision", "archives", "servers", "evidence"])
def test_wrong_evidence_rejected(key):
    profile = releases.resolve(releases.COURSE)
    original = getattr(profile, key)
    if isinstance(original, str):
        replacement = "0" * len(original)
    else:
        replacement = {**original, next(iter(original)): "0" * 64}
    with pytest.raises(ValueError):
        replace(profile, **{key: replacement}).check_evidence()


@pytest.mark.parametrize("version", releases.PROFILES)
@pytest.mark.parametrize("prefix", ["Autograde-Portal-Review-", "Autograde-Ubuntu-Delivery-"])
def test_no_release_may_write_inside_any_other_release_tree(tmp_path, version, prefix):
    root = tmp_path.resolve()
    protected = root / (prefix + version)
    protected.mkdir()
    other = next(key for key in releases.PROFILES if key != version)
    with pytest.raises(ValueError, match="원본"):
        pub.pack(root, root / "catalog", protected / "new", "standard", "amd64", release=other)
    assert not list(protected.iterdir())


def test_foreign_catalog_and_foreign_kit_rejected_without_reading_runtime(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    course = releases.resolve(releases.COURSE)
    old = releases.resolve(releases.DEFAULT)
    (folder / (course.kit + ".zip")).write_bytes(pub.ops.review.first._archive(pub.ops.contents(), old.kit + "/"))
    monkeypatch.setattr(pub.installer, "runtime", lambda *_: pytest.fail("must verify kit first"))
    with pytest.raises(ValueError, match="운영 도구"):
        pub.assemble(folder, "google", "arm64", release=course.release)
    raw = json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=[
        dict(audience="institution", release=old.release, name=pub.filename("standard", "amd64"),
             size=12, sha256="a" * 64)])).encode()
    with pytest.raises(ValueError):
        pub._approved_files(raw, course)


def test_first_release_default_never_changes_after_selecting_course():
    before = pub.installer.build()
    current = pub.installer.build(release=releases.COURSE)
    assert before != current and pub.installer.build() == before


def test_order_page_binds_script_and_offers_only_this_catalog(tmp_path):
    from base64 import b64encode
    from scripts import ubuntu_choice

    folder = tmp_path.resolve()
    version = releases.COURSE
    items = [dict(name=pub.filename(ed, cpu, release=version), sha256=sha256((ed + cpu).encode()).hexdigest(),
                  size=68, audience="institution", release=version)
             for ed in pub.EDITIONS for cpu in pub.ARCHES]
    files = pub.shared._files(json.dumps(dict(artifacts=items, production_approved=False,
                                             schema="autograde.delivery.v1")).encode())
    for name, data in files.items():
        (folder / name).write_bytes(data)

    # A self-consistent but unreviewed catalog may never authorize an order.
    with pytest.raises(ValueError):
        ubuntu_choice.render(folder, version)
    from unittest.mock import patch
    profile = replace(releases.resolve(version), verification=sha256(files["SHA256SUMS"]).hexdigest())
    with patch.object(pub, "resolve", return_value=profile):
        output = ubuntu_choice.render(folder, version)
        script = output.split(b"<script>")[1].split(b"</script>")[0]
        assert b"sha256-" + b64encode(sha256(script).digest()) in output
        assert all(row["name"].encode() in script and row["sha256"].encode() in script for row in items)
        assert releases.DEFAULT.encode() not in output and b"@@" not in output
        assert b"connect-src 'none'" in output
        (folder / "Verify.pyz").write_bytes(b"modified")
        with pytest.raises(ValueError):
            ubuntu_choice.render(folder, version)
