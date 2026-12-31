"""Only obsolete ignored CPython caches with their own source may be retired."""
import os
import struct
import subprocess
import time

import pytest

if os.name != "posix":
    pytest.skip("POSIX developer checkout", allow_module_level=True)

from scripts.maintenance import stale_bytecode as cleanup


def put(path, data, *, days=2):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    t = time.time() - days * 86400
    os.utime(path, (t, t))
    return path


def cache(root, py="312", suffix="", *, delta=100, flags=0, magic=None, days=2):
    source = root / "src/autograde/work.py"
    path = source.parent / "__pycache__" / f"work.cpython-{py}{suffix}.pyc"
    header = struct.pack("<4sIII", magic or cleanup.MAGIC[py], flags,
                         int(source.stat().st_mtime) - delta, 3)
    return put(path, header + b"x" * 20, days=days)


@pytest.fixture
def root(tmp_path, monkeypatch):
    path = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", path], check=True)
    put(path / ".gitignore", b"__pycache__/\n")
    put(path / "src/autograde/work.py", b"x=1", days=1)
    subprocess.run(["git", "-C", path, "add", "."], check=True)
    monkeypatch.setattr(cleanup.verified_builds, "_open_names", lambda _: set())
    monkeypatch.setattr(cleanup.sys, "platform", "darwin")
    return path


def test_dry_then_cleanup_and_repeat(root):
    files = [cache(root), cache(root, "311", "-pytest-8.2.1"), cache(root, suffix=".opt-2")]
    assert cleanup.sweep(root)["candidate_bytes"] == 3 * 36
    assert all(p.exists() for p in files)
    if os.getuid():
        report = cleanup.sweep(root, True)
        assert report["removed_bytes"] == 108 and report["remaining"] == 0
        assert not any(p.exists() for p in files)
        assert cleanup.sweep(root, True)["candidates"] == 0
    else:
        with pytest.raises(ValueError):
            cleanup.sweep(root, True)
    assert (root / "src/autograde/work.py").read_bytes() == b"x=1"


@pytest.mark.parametrize("settings", [dict(flags=1), dict(flags=3), dict(delta=0), dict(delta=-1),
                                      dict(magic=b"test"), dict(days=0), dict(suffix=".opt-3")])
def test_current_unrecognized_or_recent_file(root, settings):
    p = cache(root, **settings)
    assert cleanup.sweep(root)["candidates"] == 0 and p.exists()


@pytest.mark.parametrize("hold", [".keep", ".building", "tracked", "untracked-source", "hardlink", "linked-parent",
                                  "linked-cache", "linked-source", "missing", "cut"])
def test_preserves_other_files(root, hold):
    p = cache(root)
    source = root / "src/autograde/work.py"
    if hold.startswith("."):
        put(root / "src" / hold, b"")
    elif hold == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", p], check=True)
    elif hold == "untracked-source":
        subprocess.run(["git", "-C", root, "rm", "--cached", "-q", source], check=True)
    elif hold == "hardlink":
        os.link(p, root / "retained")
    elif hold.startswith("linked-"):
        name = {"linked-parent": p.parent, "linked-cache":p, "linked-source":source}[hold]
        name.rename(root / "retained")
        name.symlink_to(root / "retained")
    elif hold == "missing":
        source.unlink()
    else:
        put(p, b"short")
    assert cleanup.sweep(root, True)["candidates"] == 0
    assert p.exists()


@pytest.mark.parametrize("change", ["open", "rewrite", "stage", "marker", "source", "failed-check"])
def test_active_or_changed_while_waiting(root, monkeypatch, change):
    p = cache(root)

    def probe(path):
        if change == "open":
            return {os.fsencode("/" + p.relative_to(path).as_posix())}
        if change == "rewrite":
            put(p, p.read_bytes() + b"new")
        if change == "stage":
            subprocess.run(["git", "-C", path, "add", "-f", p], check=True)
        if change == "marker":
            put(path / ".keep", b"")
        if change == "source":
            put(path / "src/autograde/work.py", b"x=3", days=0)
        if change == "failed-check":
            raise RuntimeError("no result")
        return set()

    monkeypatch.setattr(cleanup.verified_builds, "_open_names", probe)
    if not os.getuid():
        with pytest.raises(ValueError):
            cleanup.sweep(root, True)
    elif change == "failed-check":
        with pytest.raises(RuntimeError):
            cleanup.sweep(root, True)
    else:
        assert cleanup.sweep(root, True)["removed"] == 0
    assert p.exists()
