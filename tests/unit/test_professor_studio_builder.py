"""The offline editor must never execute an unknown wheel or replace a file."""
from pathlib import Path
from runpy import run_path

import pytest


BUILDER = Path(__file__).resolve().parents[2] / "scripts/build_professor_studio.py"


def test_reject_unauthenticated_kit_before_parsing(tmp_path, monkeypatch):
    script = run_path(str(BUILDER))
    monkeypatch.setattr(script["tarfile"], "open", lambda *a, **kw: pytest.fail("parsed altered tar"))
    kit = tmp_path / "untrusted.tar.gz"
    with kit.open("xb") as stream:
        stream.truncate(9_597_805)
    output = tmp_path / script["NAME"]
    with pytest.raises(ValueError, match="검사값"):
        script["build"](kit, output)
    assert not output.exists()


def test_do_not_replace_instructor_files(tmp_path):
    script = run_path(str(BUILDER))
    kit = tmp_path / "not-opened.tar.gz"
    output = tmp_path / script["NAME"]
    output.write_bytes(b"previous")
    with pytest.raises(FileExistsError):
        script["build"](kit, output)
    assert output.read_bytes() == b"previous"
    with pytest.raises(ValueError, match="MAKE-LESSON"):
        script["build"](kit, tmp_path / "Autograde-Python-Lab.html")


def test_failed_render_is_not_published(tmp_path, monkeypatch):
    script = run_path(str(BUILDER))
    build = script["build"]
    monkeypatch.setitem(build.__globals__, "_inputs", lambda _: (b"wheel", b"lab", "module"))

    def invalid_output(command, *, cwd, **kwargs):
        assert "-ISB" in command
        (cwd / script["NAME"]).write_bytes(b"unexpected page")

    monkeypatch.setattr(script["subprocess"], "run", invalid_output)
    with pytest.raises(ValueError, match="편집기"):
        build(tmp_path / "unused", tmp_path / script["NAME"])
    assert not list(tmp_path.iterdir())
