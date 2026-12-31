"""Read-only comparisons, including concurrent changes and non-regular files."""
import json
import os
from pathlib import Path
import sys

import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu file descriptors")
from scripts.portal_installer import prebuilt_audit as audit
from test_prebuilt_files import web, META, kit


@pytest.fixture
def sample(tmp_path, monkeypatch, web):
    root = tmp_path.resolve() / "test-class"
    source = root / "source/web"
    source.mkdir(parents=True)
    (root / "run").mkdir()
    (root / "installation.json").write_text('{"status":"installed"}')
    raw = kit.pack(web, META)
    kit.unpack(raw, META, source)
    profiles = {"standard": dict(release="test", manifest_sha256="a"*64,
                                 payload_sha256="b"*64, files=kit.inspect(raw, META))}

    def check(path, *, arch, manifest_digest):
        assert path == root and arch == "amd64" and manifest_digest == "a"*64
        return dict(source_files=480, python_files=308)
    monkeypatch.setattr(audit.installed, "check", check)
    return root, source / ".next", profiles


def test_audit_status_excludes_runtime_and_private_values(sample):
    root, tree, profiles = sample
    command = root / "avoid.py"
    command.write_text("raise RuntimeError")
    (tree / "cache").mkdir()
    (tree / "cache/tmp").write_text("sensitive")
    (root / "data").symlink_to(root)
    result = audit.verify(root, "standard", profiles)
    assert result == dict(ok=True, status="files-match", release="test", edition="standard",
                          source_files=480, python_files=308, web_files=len(profiles["standard"]["files"]),
                          web_payload_sha256="b"*64, runtime_verified=False, production_approved=False)
    assert command.read_text() == "raise RuntimeError"


@pytest.mark.parametrize("case", ["symlink", "alias", "directory", "cache", "hardlink", "fifo", "extra",
                                  "trace", "perms", "empty", "missing", "key", "changed", "missing-parent"])
def test_refuse_bad_web_and_preserve_unchanged_external_files(sample, case):
    root, tree, profiles = sample
    file = tree / "static/z.js"
    other = root / "external"
    other.write_bytes(file.read_bytes())
    if case == "symlink":
        file.unlink()
        file.symlink_to(other)
    elif case == "alias":
        tree.rename(tree.with_name("actual"))
        tree.symlink_to(tree.with_name("actual"), target_is_directory=True)
    elif case == "directory":
        (tree / "unused").mkdir()
    elif case == "cache":
        (tree / "cache").symlink_to(root, target_is_directory=True)
    elif case == "hardlink":
        file.unlink()
        os.link(other, file)
    elif case == "fifo":
        file.unlink()
        os.mkfifo(file)
    elif case == "extra":
        (tree / "static/file.js").write_bytes(b"extra")
    elif case == "trace":
        (tree / "trace-data.js").write_bytes(b"extra")
    elif case == "perms":
        file.chmod(0o666)
    elif case == "empty":
        file.write_bytes(b"")
    elif case == "missing":
        file.unlink()
    elif case == "key":
        (tree / kit._PREVIEW).write_bytes(b"{}")
    elif case == "changed":
        file.write_bytes(b"other")
    else:
        (tree / "static").rename(tree.parent / "moved")
    with pytest.raises(audit.Issue) as problem:
        audit.verify(root, "standard", profiles)
    assert problem.value.stage == "web"
    assert other.read_bytes() == b"browser"


@pytest.mark.parametrize("case", ["upgrade", "restore", "partial", "exclusive", "bad-record", "bad-state",
                                  "preparing", "pending", "missing-run", "wrong-root"])
def test_incomplete_installation_is_not_a_match(sample, monkeypatch, case):
    import fcntl
    root, _, profiles = sample
    monkeypatch.setattr(audit.installed, "check", lambda *a, **kw: pytest.fail("source check while busy"))
    with (root / "installation.json").open("r+") as handle:
        if case == "upgrade":
            (root / "run/upgrade.json").touch()
        elif case == "missing-run":
            (root / "run").rmdir()
        elif case == "wrong-root":
            root = root / "source"
        elif case == "exclusive":
            fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            handle.truncate(0)
            handle.write({"partial": '{"status":"failed"}', "restore": '{"status":"installed","for_restore":true}',
                          "bad-state": '{"status":"corrupt"}', "preparing": '{"status":"preparing"}',
                          "pending": '{"status":"restore-pending"}', "bad-record": "{"}[case])
            handle.flush()
        try:
            with pytest.raises(audit.Issue) as caught:
                audit.verify(root, "standard", profiles)
            expected = {"partial": "incomplete", "bad-record": "location", "bad-state": "location",
                        "missing-run": "location", "wrong-root": "location"}
            assert caught.value.stage == expected.get(case, "busy")
        finally:
            if case == "exclusive":
                os.close(fd)


@pytest.mark.parametrize("change", ["record", "swap", "upgrade", "manifest", "bytes"])
def test_refuse_changed_snapshot(sample, monkeypatch, change):
    root, tree, profiles = sample
    check = audit._inspect_web
    def wrap(*args):
        n = check(*args)
        if change == "record":
            (root / "installation.json").write_text('{"status":"preparing"}')
        elif change == "swap":
            tree.rename(tree.parent / "different")
            tree.mkdir()
        elif change == "upgrade":
            (root / "run/upgrade.json").touch()
        return n

    if change == "manifest":
        def reject(*_, **kw):
            raise ValueError("private")
        monkeypatch.setattr(audit.installed, "check", reject)
    elif change == "bytes":
        original = kit._replace_keys
        def modify(files, normalized):
            original(files, normalized)
            (tree / "static/z.js").write_bytes(b"replaced")
        monkeypatch.setattr(kit, "_replace_keys", modify)
    else:
        monkeypatch.setattr(audit, "_inspect_web", wrap)
    with pytest.raises(audit.Issue) as caught:
        audit.verify(root, "standard", profiles)
    assert caught.value.stage == {"manifest": "source", "bytes": "web"}.get(change, "changed")
    assert "private" not in str(caught.value)


@pytest.mark.parametrize("args", (["--unexpected", "private"], ["--edition", "private"],
                                  ["--root", "private"], ["--edition", "google"]))
def test_argument_errors_do_not_echo_input(monkeypatch, capsys, args):
    monkeypatch.setattr(sys, "argv", ["private", "--root", "/private", "--edition", "standard", *args])
    with pytest.raises(SystemExit) as exit_code:
        audit.main({"google": {}, "standard": {}})
    output = capsys.readouterr()
    assert exit_code.value.code == 2 and "private" not in output.err and not output.out
    assert "--help" in output.err
