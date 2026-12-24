"""Local dependency preparation must never reuse unrelated directories or trust cache metadata alone."""
from contextlib import nullcontext
from pathlib import Path
import runpy
from types import SimpleNamespace
import sys

import pytest


if sys.platform not in ("linux", "darwin"):
    pytest.skip("Operator tool requires macOS or Linux", allow_module_level=True)
SCRIPT = Path(__file__).resolve().parents[2] / "scripts/prepare_python_install_cache.py"
tool = runpy.run_path(str(SCRIPT))
lock = tool["lock_cache"]
Stop = tool["Stop"]


def test_only_own_version_and_single_writer(tmp_path):
    cache = tmp_path.resolve() / "내 캐시"
    with pytest.raises(Stop):
        lock(cache, "arm64", False)
    assert not cache.exists()
    with lock(cache, "arm64", True):
        assert cache.stat().st_mode & 0o077 == 0
        with pytest.raises(Stop, match="다른 준비"):
            lock(cache, "arm64", True)
    with lock(cache, "arm64", False):
        pass
    with pytest.raises(Stop):
        lock(cache, "amd64", True)
    (cache / tool["MARKER"]).write_text("{}")
    with pytest.raises(Stop):
        lock(cache, "arm64", True)


@pytest.mark.parametrize("problem", ("unmarked", "directory", "symlink", "file", "extra", "mode"))
def test_never_changes_foreign_files(tmp_path, problem):
    folder = tmp_path.resolve()
    cache = folder / "cache"
    data = folder / "keep"
    data.write_bytes(b"never move")
    if problem == "unmarked":
        cache.mkdir()
    elif problem == "directory":
        cache.symlink_to(folder)
    else:
        with lock(cache, "arm64", True):
            if problem == "symlink":
                (cache / "wheels/extra.whl").symlink_to(data)
            elif problem == "file":
                (cache / "npm/foreign").hardlink_to(data)
            elif problem == "extra":
                (cache / "unrelated").touch()
            elif problem == "mode":
                cache.chmod(0o755)
    with pytest.raises(Stop):
        lock(cache, "arm64", True)
    assert data.read_bytes() == b"never move"


def test_untrusted_archive_refused_before_using_contents(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / tool["KIT"]).write_bytes(b"unexpected")
    with pytest.raises(Stop, match="검증본"):
        tool["stage_files"](source, tmp_path, "arm64", False)
    assert not (tmp_path / "qa.txt").exists()


@pytest.mark.parametrize("prepare", (False, True))
def test_verification_always_uses_locked_local_dependencies(tmp_path, monkeypatch, prepare):
    root = tmp_path.resolve()
    cache = root / "과목 캐시"
    calls = []

    def fake(args, env, work, step, online=False):
        calls.append((args, env, online))
        if args[0] == "npm":
            (work / "node_modules").mkdir()

    monkeypatch.setitem(tool["packages"].__globals__, "command", fake)
    monkeypatch.setenv("NPM_CONFIG_CACHE", "/other")
    monkeypatch.setenv("PIP_FIND_LINKS", "https://mirror.invalid/")
    tool["packages"](root, cache, prepare)
    assert len(calls) == (5 if prepare else 3)
    assert [network for _, _, network in calls[1:]] == ([True, True] if prepare else []) + [False, False]
    for argv, env, online in calls[1:]:
        assert "NPM_CONFIG_CACHE" not in env and env["npm_config_cache"] == str(cache / "npm")
        if not online:
            assert env["PIP_NO_INDEX"] == "1" and env["PIP_FIND_LINKS"] == (cache / "wheels").as_uri()
            assert env["npm_config_offline"] == "true"
        if argv[0] == "npm":
            assert argv[1] == "ci" and "--ignore-scripts" in argv
        else:
            assert "--require-hashes" in argv and "--only-binary=:all:" in argv and "qa.txt" in argv
    assert not (root / "node_modules").exists()


@pytest.mark.parametrize("code", ("ECONNRESET", "ENOSPC", "ENOTCACHED"))
def test_failed_download_explains_next_step_without_log_or_tokens(monkeypatch, code, tmp_path):
    payload = f"npm error code {code}\nhttps://private.invalid/secret\n/private/debug.log".encode()
    monkeypatch.setattr(tool["subprocess"], "run", lambda *a, **kw: SimpleNamespace(
        returncode=1, stdout=b"", stderr=payload))
    with pytest.raises(Stop, match=code) as exc:
        tool["command"](["npm", "ci"], {}, tmp_path, "npm", code != "ENOTCACHED")
    assert not any(value in str(exc.value) for value in ("secret", "private", "debug.log"))


def test_classroom_stops_before_grader_if_cache_broken(tmp_path, monkeypatch):
    work = tmp_path.resolve()
    entry = tool["main"]
    launch = entry.__globals__
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "classroom", "--cache", str(work / "cache"),
                                      "--output", str(work / "result"), "--install-grader"])
    monkeypatch.setattr(sys, "version_info", (3, 12))
    monkeypatch.setattr(tool["os"], "geteuid", lambda: 1000)
    monkeypatch.setattr(tool["os"], "umask", lambda *_: None)
    monkeypatch.setattr(tool["platform"], "machine", lambda: "arm64")
    monkeypatch.setitem(launch, "stage_files", lambda *_: None)
    monkeypatch.setitem(launch, "lock_cache", lambda *_: nullcontext())
    rejected = []

    def broken(*args):
        rejected.append(True)
        raise Stop("missing cached tarball")

    monkeypatch.setitem(launch, "packages", broken)
    monkeypatch.setattr(tool["subprocess"], "run", lambda *a, **kw: pytest.fail("unexpected launch"))
    assert entry() == 1 and rejected and not (work / "result").exists()
