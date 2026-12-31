"""Isolated Git snapshots only. No institution media, checkout, imports or app startup."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from scripts import check_portal_snapshot as audit

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu and macOS review hosts")
builder = audit.candidate


def digest(raw):
    return sha256(raw).hexdigest()


@pytest.fixture
def home():
    with TemporaryDirectory(prefix="ag-snapshot-case-") as directory:
        yield Path(directory).resolve()


def fixture(home, monkeypatch, issue=None):
    """Generate an independent pin even for intentionally inconsistent inventories."""
    root = home / "candidate"
    source, portal = root / "source", root / "portal"
    source.mkdir(parents=True)
    portal.mkdir()
    files = {f"src/mod{i}.py": b"# module\n" for i in range(476)}
    files["README.md"] = b"archived release\n"
    tools = {f"scripts/tool{i}.py": b"raise RuntimeError('archived')\n" for i in range(18)}
    tools["scripts/trial.sh"] = b"exit 99\n"
    inputs = {group: {name: digest(raw) for name, raw in members.items()}
              for group, members in (("installation", files), ("build", tools))}
    actual = {**files, **tools}
    if issue == "extra":
        actual["src/extra.py"] = b"not reviewed"
    elif issue == "missing":
        del actual["scripts/trial.sh"]
    elif issue == "wrong_blob":
        actual["README.md"] = b"altered release\n"
    elif issue == "duplicate_input":
        inputs["build"]["README.md"] = inputs["build"].pop("scripts/trial.sh")
    elif issue == "wrong_group_size":
        inputs["build"]["README.md"] = inputs["installation"].pop("README.md")
    pin = digest(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode())
    bundle, revision = audit.source._write_bundle(home, actual, "0" * 64 if issue == "commit_message" else pin)
    body = bundle.read_bytes()
    record = dict(installation_files=477, build_files=19, inputs_sha256=pin)
    info = dict(record, source_commit=revision, synthetic_snapshot=True, production_approved=False,
                bundle_sha256=digest(body))
    if issue == "wrong_revision":
        info["source_commit"] = "0" * 40
    if issue == "count_type":
        info["build_files"] = 19.0
    (source / "server.bundle").write_bytes(body)
    (source / "inputs.json").write_bytes(builder._json(dict(record, inputs=inputs)))
    (source / "source.json").write_bytes(builder._json(info))
    for name in builder.MEDIA:
        (portal / name).write_bytes(b"inert")
    (portal / "release.json").write_bytes(builder._json(dict(source_commit=revision, trial=True,
                                                             modified=issue == "dirty", production_approved=False)))
    checks = {}
    for folder, names in ((source, builder.SOURCE), (portal, builder.MEDIA)):
        listing = builder._inventory(folder, names)
        (folder / "SHA256SUMS").write_bytes(listing)
        checks[folder.name] = digest(listing)
    approved = SimpleNamespace(revision=revision, candidate=digest(builder._json(checks)))

    def resolve(release):
        assert release == audit.FIRST_CLASS
        return approved

    monkeypatch.setattr(audit, "resolve", resolve)
    return root, dict(info, source_bytes=sum(map(len, actual.values())), passed=True)


def test_only_bare_git_reads_and_no_current_sources(home, monkeypatch):
    root, expected = fixture(home, monkeypatch)
    dirs = []
    git = audit.git

    def observe(repo, command, *args, **kwargs):
        assert not (repo / ".git").exists() and command in {
            "bundle", "update-ref", "rev-list", "rev-parse", "fsck", "cat-file", "ls-tree"}
        dirs.append(repo.parent)
        return git(repo, command, *args, **kwargs)

    monkeypatch.setattr(audit, "git", observe)
    monkeypatch.setattr(audit.source, "inspect", lambda *_: pytest.fail("must not inspect live sources"))
    monkeypatch.setenv("GIT_DIR", str(home / "bogus.git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(home))
    monkeypatch.setenv("GIT_INDEX_FILE", str(home / "index"))
    monkeypatch.chdir(home)
    (home / "README.md").write_bytes(b"post-release change")
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    assert audit.check(root) == expected
    assert dirs and not any(p.exists() for p in dirs)
    assert not (home / "index").exists()
    assert before == {p: p.stat().st_mtime_ns for p in root.rglob("*")}


@pytest.mark.parametrize("issue", ["extra", "missing", "wrong_blob", "duplicate_input", "wrong_group_size",
                                    "wrong_revision", "dirty", "count_type", "commit_message"])
def test_even_repinned_media_must_match_inventory_and_release(home, monkeypatch, issue):
    root, _ = fixture(home, monkeypatch, issue)
    with pytest.raises(ValueError):
        audit.check(root)


@pytest.mark.parametrize("late_change", [False, True])
def test_edited_bundle_is_rejected_before_git(home, monkeypatch, late_change):
    root, _ = fixture(home, monkeypatch)
    bundle = root / "source/server.bundle"
    original = builder.verify

    def first(*args):
        previous = original(*args)
        bundle.write_bytes(b"not the reviewed input")
        return previous

    if late_change:
        monkeypatch.setattr(builder, "verify", first)
    else:
        bundle.write_bytes(b"different")
    monkeypatch.setattr(audit.history, "_init", lambda *_a, **_k: pytest.fail("unverified bundle"))
    with pytest.raises(ValueError):
        audit.check(root)


@pytest.mark.parametrize("mode,name", [("100755", "setup.py"), ("100644", "setup.sh"), ("120000", "link")])
def test_modes_are_part_of_the_snapshot(home, mode, name):
    repo = audit.history._init(home, bare=True)
    raw = (f"commit refs/heads/main\ncommitter {audit.source._COMMITTER}\ndata 3\nqa\n"
           f"M {mode} inline {name}\ndata 1\na\n\ndone\n").encode()
    audit.git(repo, "fast-import", "--quiet", data=raw)
    with pytest.raises(ValueError, match="검토판"):
        audit._tree(repo, "HEAD", {name: digest(b"a")})
