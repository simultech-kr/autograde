"""Exercise a real disposable Git history without a local release or working checkout."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The offline review targets macOS and Ubuntu.", allow_module_level=True)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/coaching_git_patch.py"
spec = importlib.util.spec_from_file_location("patch32", SCRIPT)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


@pytest.fixture
def example(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    repo, server = root / "dirty repo", root / "server"
    repo.mkdir()
    server.mkdir()
    env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(root),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Example", "-c",
                                        "user.email=test@example.test", *args], cwd=repo, env=env)

    git("init", "--quiet", "--object-format=sha1", "--template=")
    base = {"run.sh": b"old\n", "unchanged": b"same", "unrelated": b"private base"}
    for name, data in base.items():
        (repo / name).write_bytes(data)
    (repo / "run.sh").chmod(0o755)
    git("add", "--", *base)
    git("commit", "-qm", "example")
    (repo / "run.sh").write_bytes(b"private staged")
    git("add", "--", "run.sh")
    (repo / "run.sh").write_bytes(b"private unstaged")
    (repo / "untracked").write_bytes(b"private data")

    source = {"run.sh": b"new\n", "unchanged": b"same", "folder/new file": b"a\x00b"}
    receipt = app.receipt
    monkeypatch.setattr(receipt, "BASE", git("rev-parse", "HEAD").strip().decode())
    monkeypatch.setattr(receipt, "COACHING", receipt.COACHING._replace(
        counts=dict(missing=1, modified=1, matched=1)))

    def reviewed(folder, release):
        assert folder == server and release is receipt.COACHING
        return source, {}

    def baseline(files, release):
        assert files is source and release is receipt.COACHING
        return {name: receipt.git_blob(base[name]) if name in base else None for name in files}

    monkeypatch.setattr(receipt, "reviewed_sources", reviewed)
    monkeypatch.setattr(receipt, "baseline", baseline)
    return server, repo, root / "review.patch"


def snapshot(repo):
    return {p.relative_to(repo): (p.stat().st_mode, p.read_bytes()) for p in repo.rglob("*") if p.is_file()}


def test_repeatable_private_export_preserves_index_objects_and_dirty_worktree(example, monkeypatch):
    server, repo, output = example
    before = snapshot(repo)
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(repo / ".git/index"))
    monkeypatch.setenv("GIT_EXTERNAL_DIFF", "never-run-this")
    report = app.export(server, repo, output)
    second = output.with_name("again")
    assert app.export(server, repo, second) == report
    assert snapshot(repo) == before
    patch = output.read_bytes()
    assert output.stat().st_mode & 0o777 == 0o600 and second.read_bytes() == patch
    assert report["verified"] and report["patch_sha256"] == app.receipt.sha(patch)
    assert report["patch_files"] == 2 and report["source_files"] == 3
    assert b"new file mode 100644" in patch and b" 100755\n" in patch and b"GIT binary patch" in patch
    assert all(term not in patch for term in (b"private", b"unchanged", b"unrelated", b"untracked"))


def test_rejects_wrong_head_even_when_all_compared_inputs_are_identical(example, monkeypatch, capsys):
    server, repo, output = example
    monkeypatch.setattr(app.receipt, "BASE", "0" * 40)
    args = ["--server", str(server), "--repository", str(repo), "--output", str(output)]
    assert app.main(args) == 1 and not output.exists()
    error = capsys.readouterr().err
    assert "HEAD" in json.loads(error)["error"] and str(repo) not in error
    assert not list(output.parent.glob(".ag-patch-*"))


def test_replay_checks_unrelated_paths_and_content_before_publication(example, monkeypatch):
    server, repo, output = example
    run = subprocess.run

    def inject(args, **kwargs):
        result = run(args, **kwargs)
        if args[1] == "diff":
            result.stdout += (b"diff --git a/extra b/extra\nnew file mode 100644\n"
                              b"--- /dev/null\n+++ b/extra\n@@ -0,0 +1 @@\n+extra\n")
        return result

    monkeypatch.setattr(subprocess, "run", inject)
    with pytest.raises(app.receipt.Stop, match="재적용"):
        app.export(server, repo, output)
    assert not output.exists() and not list(output.parent.glob(".ag-patch-*"))


def test_no_overwrites_links_implicit_directories_or_repository_writes(example):
    server, repo, output = example
    output.write_bytes(b"keep")
    alias = output.with_name("alias")
    alias.symlink_to(server, target_is_directory=True)
    link = output.with_name("dangling")
    link.symlink_to(output.with_name("missing"))
    for dest in (output, alias / "out", link, Path("relative"), server / "out", repo / "out",
                 repo / ".git/out", output.parent / "missing/out"):
        with pytest.raises((app.receipt.Stop, FileNotFoundError)):
            app.export(server, repo, dest)
    assert output.read_bytes() == b"keep" and not (server / "out").exists()
    assert not link.exists() and not (repo / "out").exists()


def test_isolated_cli_loads_sibling_verifier_and_fails_closed_for_unreviewed_archives(tmp_path):
    root = tmp_path.resolve()
    (root / ".git/objects").mkdir(parents=True)
    server = root / "server"
    server.mkdir()
    (server / "standard.tar.gz").write_bytes(b"not a kit")
    output = root / "build/review.patch"
    output.parent.mkdir()
    proc = subprocess.run([sys.executable, "-ISB", SCRIPT, "--server", server, "--repository", root,
                           "--output", output], cwd=root, capture_output=True, text=True)
    assert proc.returncode == 1 and "R10.49.32" in json.loads(proc.stderr)["error"]
    assert not output.exists() and not proc.stdout
