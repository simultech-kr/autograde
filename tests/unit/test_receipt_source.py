"""Independent checks for .62 source selection, Git restoration and rebuilt server contents."""
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile

import pytest

if os.name != "posix":
    pytest.skip("The server source archive requires a POSIX build host", allow_module_level=True)

from scripts import build_receipt_source as builder
from scripts.check_receipt_update import base, current
from scripts.receipt_source import repository as repo, replay

LIST = (builder.SOURCE / repo.LIST).read_bytes()
DATA = builder.ROOT / "docs/testing/assets/source77"


def media():
    value = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not value:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original release media")
    return Path(value).resolve(strict=True)


def test_scope_and_independent_reference():
    items = repo.entries(LIST)
    assert sorted(items) == list(items)
    assert len({key.casefold() for key in items}) == len(items)
    assert not any(k.endswith((".pyz", ".whl", ".bundle", ".sqlite3", ".tar.gz", ".key", ".pem"))
                   or ".git" in Path(k).parts for k in items)
    assert replay.ORIGINALS == current.ARCHIVES and replay.UPDATE == current.DELIVERIES[current.UPDATE]
    assert replay.SETUPTOOLS == builder_tools().SETUPTOOLS_WHEEL
    assert replay.TOOL_PIN == builder_tools().SETUPTOOLS_SHA256
    with pytest.raises(ValueError):
        repo.entries(LIST + b"0" * 64 + b"  extra.py\n")


def builder_tools():
    from scripts import build_python_institution
    return build_python_institution


def test_bundle_excludes_ambient_files_and_git_history(tmp_path, monkeypatch):
    env = tmp_path.resolve()
    source = env / "unrelated"
    source.mkdir()
    (source / "student_roster.csv").write_text("do not collect")
    (source / ".env").write_text("do not collect")
    (source / ".git").mkdir()
    monkeypatch.setenv("GIT_DIR", str(source / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(source))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.autocrlf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "true")
    files = {f"p/{n}.txt": f"source {n}\n".encode() for n in range(457)}
    listing = "".join(f"{repo.digest(v)}  {k}\n" for k, v in files.items()).encode()
    monkeypatch.setattr(repo, "LIST_PIN", repo.digest(listing))
    (source / "p").mkdir()
    for k, v in files.items():
        (source / k).write_bytes(v)
    work = env / "Git 사본"
    work.mkdir()
    ref = repo.create(source, listing, work)
    checked = env / "inspection"
    checked.mkdir()
    restored = repo.restore(work / repo.BUNDLE, listing, checked, ref)
    assert repo.git(restored, "rev-list", "--count", "--all") == b"1\n"
    assert len(repo.git(restored, "ls-files", "-z").strip(b"\0").split(b"\0")) == 457
    assert not repo.git(restored, "remote")
    assert not any((restored / k).exists() for k in (".env", "student_roster.csv"))
    assert list((source / ".git").iterdir()) == []
    (restored / "p/1.txt").write_bytes(b"modified")
    with pytest.raises(ValueError):
        repo.verify_tree(restored, listing)


@pytest.mark.parametrize("issue", ["wrong", "symlink", "hardlink"])
def test_reject_untrusted_bundle_before_git(tmp_path, monkeypatch, issue):
    home = tmp_path.resolve()
    original = home / "input"
    original.write_bytes(b"test data")
    alias = home / repo.BUNDLE
    if issue == "wrong":
        alias.write_bytes(b"Test data")
    elif issue == "symlink":
        alias.symlink_to(original)
    else:
        alias.hardlink_to(original)
    monkeypatch.setattr(repo.history, "_init", lambda *_a, **_kw: pytest.fail("unexpected Git invocation"))
    with pytest.raises(ValueError):
        repo.restore(alias, LIST, home, dict(repo.REFERENCE, sha256=repo.digest(b"test data")))
    assert original.read_bytes() == b"test data" and not (home / "verified.bundle").exists()


def archive(files, mode=0o600):
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as out:
        sums = "".join(f"{repo.digest(files[n])}  {n}\n" for n in sorted(files)).encode()
        for name, data in {**files, "SHA256SUMS": sums}.items():
            info = tarfile.TarInfo(replay.PREFIX + name)
            info.mode = mode
            info.size = len(data)
            out.addfile(info, BytesIO(data))
    return raw.getvalue()


def test_tar_rejects_parent_and_mode_even_when_checksums_match():
    assert replay.read_server(archive({"a": b"ok"})) == {"a": b"ok"}
    for data in [archive({"../a": b"x"}), archive({"a": b"x"}, 0o644)]:
        with pytest.raises(ValueError):
            replay.read_server(data)


def _example():
    files = {f"source/{i}": str(i).encode() for i in range(445)}
    files[replay.WHEEL] = b"wheel"
    requirements = "source/release/server-requirements.txt"
    files[requirements] = b"requirements"
    manifest = {k.removeprefix("source/"): repo.digest(v) for k, v in files.items()}
    files[replay.MANIFEST] = json.dumps(manifest).encode()
    files.update({f"example{n}": b"example" for n in range(10)})
    metadata = dict(modified=True, production_approved=False, trial=True, source_files=447,
                    source_commit="before", wheel_sha256=repo.digest(files[replay.WHEEL]),
                    requirements_sha256=repo.digest(files[requirements]),
                    manifest_sha256=repo.digest(files[replay.MANIFEST]))
    files["RELEASE.json"] = (json.dumps(metadata, indent=2) + "\n").encode()
    updated = dict(metadata, modified=False, source_commit=repo.REFERENCE["commit"])
    return files, dict(files, **{"RELEASE.json": (json.dumps(updated, indent=2) + "\n").encode()})


@pytest.mark.parametrize("fault", ["none", "delete", "replace", "add", "wrong_edition", "modified",
                                   "source_commit", "trial", "production_approved"])
def test_rebuilt_server_only_two_metadata_fields_may_change(fault):
    old, new = _example()
    if fault == "none":
        result = replay.compare("standard", old, archive(new))
        assert result["unchanged_files"] == 458
        assert result["clean"] and result["trial"] and not result["production_approved"]
        return
    if fault == "delete":
        del new["example1"]
    elif fault == "replace":
        new[replay.WHEEL] = b"different"
    elif fault == "add":
        new["unexpected"] = b"data"
    elif fault != "wrong_edition":
        meta = json.loads(new["RELEASE.json"])
        meta[fault] = "wrong" if fault == "source_commit" else not meta[fault]
        new["RELEASE.json"] = (json.dumps(meta, indent=2) + "\n").encode()
    with pytest.raises(ValueError):
        replay.compare("google" if fault == "wrong_edition" else "standard", old, archive(new))


def test_first_party_records_and_server_sources_match():
    pkg = json.loads((DATA / "package.json").read_text())
    offline = json.loads((DATA / "standalone.json").read_text())
    web = json.loads((DATA / "web.json").read_text())
    for row in (pkg, offline, web):
        assert row["scratch_removed"] and row["passed"] and row["production_approved"] is False
    assert pkg["sha256"][repo.BUNDLE] == repo.REFERENCE["sha256"]
    assert pkg["sha256"][builder.NAME] == offline["archive_sha256"]
    assert offline["sandbox_network_denied"] is True and offline["digest_checked"] == 461
    assert offline["guide_commands"] == 3 and offline["clone_remotes"] == 0
    assert web["source"] == pkg["replay"]["source"] == repo.REFERENCE
    assert web["typechecked"] and web["built"] and web["tests"]["pass"] == 573
    assert web["sandbox_network_denied"] and web["source_unchanged"] and web["checked_files"] == 457
    assert pkg["replay"]["editions"] == offline["replay"]["editions"]
    for ed, row in offline["replay"]["editions"].items():
        assert row["clean"] and row["source_commit"] == repo.REFERENCE["commit"]
        assert row["trial"] and row["production_approved"] is False
        assert row["original_sha256"] == current.ARCHIVES[ed]
        assert row["wheel_sha256"] == current.WHEEL and row["manifest_sha256"] == current.ARCHIVE_MANIFESTS[ed]
        assert row["original_sha256"] != row["rebuilt_sha256"]
        assert row["differing_files"] == ["RELEASE.json", "SHA256SUMS"]


def test_real_source_archive_can_restore_without_any_prior_checkout(tmp_path):
    root = media()
    package = root / Path(builder.NAME).stem / builder.NAME
    proof = json.loads((DATA / "package.json").read_text())
    checked = builder.check_zip(repo.pinned(package, 8 << 20, proof["sha256"][builder.NAME]))
    assert checked[repo.LIST] == LIST
    work = tmp_path.resolve()
    (work / repo.BUNDLE).write_bytes(checked[repo.BUNDLE])
    checkout = repo.restore(work / repo.BUNDLE, LIST, work, repo.REFERENCE)
    assert repo.git(checkout, "rev-list", "--count", "--all") == b"1\n"
    source = repo.entries(LIST)
    inputs = {k: v for k, v in source.items() if builder_tools().deploy._source_name(k)}
    assert len(inputs) == 444
    for _ed, raw in base._archives(root, current):
        original = replay.read_server(raw)
        published = json.loads(original[replay.MANIFEST])
        assert {k for k, v in inputs.items() if published.get(k) != v} == {"README.md", "web/README.md"}
        assert len(published.keys() - inputs.keys()) == 3
