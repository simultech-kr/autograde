"""A failed or partial launcher suite must keep the diagnostic scratch tree."""
import subprocess

import pytest

from scripts.maintenance import lab_node62 as lab


TAP = (b"# tests 15\n# suites 0\n# pass 15\n# fail 0\n# cancelled 0\n"
       b"# skipped 0\n# todo 0\n# duration_ms 1.2\n")


@pytest.mark.parametrize("old,new", [
    (b"15", b"14"), (b"pass 15", b"pass 14"), (b"fail 0", b"fail 1"), (b"todo 0", b"todo 1"),
    (b"cancelled 0", b"cancelled 1"), (b"skipped 0", b"skipped 1"), (b"# tests 15", b""),
    (b"# tests 15", b"# tests 15\n# tests 15"), (b"# duration_ms 1.2\n", b""),
])
def test_incomplete_tap_is_rejected(old, new):
    with pytest.raises(ValueError):
        lab._count(TAP.replace(old, new), 15)


@pytest.mark.parametrize("fault", ["missing", "version", "child", None])
def test_run_only_pinned_local_modules_in_private_scratch(tmp_path, monkeypatch, fault):
    project = tmp_path.resolve()
    work = project / "work"
    work.mkdir(mode=0o700)
    node = project / lab.NODE
    modules = list(lab.MODULES)
    for name in [lab.NODE, *modules]:
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if fault != "missing" or name != modules[-1]:
            path.touch()
    seen = []

    def execute(command, *, cwd, env, check, stdout, **options):
        assert command[0] == node and check and cwd == work
        assert env["HOME"] == env["TMPDIR"] == str(work)
        assert env["PATH"].startswith(str(node.parent) + ":") and "NODE_OPTIONS" not in env
        if command[1] == "-p":
            stdout.write(b"darwin-arm64 v26.13.1" if fault == "version" else b"darwin-arm64 v26.13.0")
            return
        assert command[1:3] == ["--test", "--test-reporter=tap"]
        name = command[-1].relative_to(project).as_posix()
        seen.append(name)
        stdout.write(TAP.replace(b"15", str(lab.MODULES[name]).encode()))
        if fault == "child":
            raise subprocess.CalledProcessError(1, command)

    monkeypatch.setenv("NODE_OPTIONS", "--test-only")
    monkeypatch.setattr(subprocess, "run", execute)
    if fault:
        with pytest.raises({"missing": FileNotFoundError, "version": ValueError,
                            "child": subprocess.CalledProcessError}[fault]):
            lab.run(project, work)
        assert seen == (modules[:1] if fault == "child" else [])
    else:
        assert lab.run(project, work) == dict(tests=114, node="v26.13.0", modules=modules)
        assert len(seen) == 5 and seen == modules
        assert len(list(work.glob("*.tap"))) == 5
