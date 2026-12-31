"""Synthetic driver checks. No submissions or assessment data are read or run."""
import base64
import builtins
import io
import json
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

import pytest

from autograde import fixed_stdio_container_driver as driver


@pytest.mark.parametrize(("source", "diagnostic"), [
    ("합계 = 0\nraise AssertionError('compile only')\n", ""),
    ("합계 = 0\nif 합계 > 0\n    pass\n", "2:10: error: MissingColon"),
    ("합계 = (10 + 2\n", "1:6: error: UnclosedBracket"),
    ('답 = "비밀\n', "1:5: error: UnclosedString"),
    ("if True:\nprint(1)\n", "2:1: error: IndentationError"),
    ("if True:\n\tpass\n        pass\n", "3:1: error: TabError"),
    ("점수 = 1\n결과 =\n", "2:5: error: SyntaxError"),
])
def test_syntax_entry_point_skips_supervisor_imports_and_reports_position(source, diagnostic, monkeypatch, capsys):
    # Observe imports made directly by the driver even when pytest has already
    # loaded the same packages. Keep the mounted path virtual for this check.
    real_open, real_import = builtins.open, builtins.__import__
    imports = []

    def fixture_open(path, mode="r", *args, **kwargs):
        if path == "/workspace/submission/main.py":
            assert mode == "rb"
            return io.BytesIO(source.encode("utf-8"))
        return real_open(path, mode, *args, **kwargs)

    def record_import(name, globals=None, *args, **kwargs):
        if globals and globals.get("__file__") == driver.__file__:
            imports.append(name)
        return real_import(name, globals, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sys, "argv", [driver.__file__, "--check-python"])
        patch.setattr(builtins, "open", fixture_open)
        patch.setattr(builtins, "__import__", record_import)
        with pytest.raises(SystemExit) as stopped:
            runpy.run_path(driver.__file__, run_name="__main__")

    # CPython can import unicodedata while normalizing Korean identifiers.
    assert "sys" in imports and set(imports) <= {"sys", "unicodedata"}
    assert stopped.value.code == int(bool(diagnostic))
    assert capsys.readouterr() == ("", f"main.py:{diagnostic}\n" if diagnostic else "")


@pytest.mark.parametrize("stage", ["compile", "run"])
def test_python_check_and_later_cases_preserve_site_and_interpreter_flags(tmp_path, monkeypatch, stage):
    request = {"language": "python", "stage": stage, "seconds": 2}
    (tmp_path / "request.json").write_text(json.dumps(request), encoding="utf-8")
    monkeypatch.setattr(driver, "ROOT", str(tmp_path))
    monkeypatch.setattr(driver, "sys", SimpleNamespace(executable=sys.executable, version_info=(3, 12)))
    calls = []

    def observe(argv, seconds, stdin_path):
        calls.append((argv, seconds, Path(stdin_path)))
        return {"status": 0, "failure": None, "stdout": "", "stderr": ""}

    monkeypatch.setattr(driver, "execute", observe)
    result = driver.main()
    python = [sys.executable, "-I", "-B", "-X", "utf8"]
    if stage == "compile":
        assert calls == [([*python, driver.__file__, "--check-python"], 2, tmp_path / "empty.in")]
    else:
        assert calls == [([*python, f"{tmp_path}/main.py"], 2, tmp_path / "stdin.in")]
    assert (result["compile"] is None) == (stage == "run")
    assert (result["run"] is None) == (stage == "compile")


@pytest.mark.skipif(os.name != "posix", reason="OCI supervisor requires POSIX pipes and process groups")
@pytest.mark.parametrize(("size", "split"), [
    (0, 0), (257, 128), (65536, 65536), (65536, 0), (65536, 32767), (65537, 65537), (65537, 32768),
])
def test_base64_evidence_and_shared_output_limit(tmp_path, size, split):
    # A fixed byte copier exercises the bounded pipe reader without consuming
    # any code as input. Use the previous base64 API as the wire-format oracle.
    data = (bytes(range(256)) * 257)[:size]
    fixture = tmp_path / "bytes.in"
    fixture.write_bytes(data)
    copy = (
        "import sys; data=sys.stdin.buffer.read(); n=int(sys.argv[1]); "
        "sys.stdout.buffer.write(data[:n]); sys.stderr.buffer.write(data[n:])"
    )
    result = driver.execute([sys.executable, "-I", "-B", "-c", copy, str(split)], 5, fixture)
    if size > 65536:
        # Either stream may reach the shared limit first.
        assert result["failure"] == "output_limit"
        out = base64.b64decode(result["stdout"], validate=True)
        err = base64.b64decode(result["stderr"], validate=True)
        assert len(out) + len(err) == 65536
        assert data[:split].startswith(out) and data[split:].startswith(err)
    else:
        assert result["stdout"] == base64.b64encode(data[:split]).decode("ascii")
        assert result["stderr"] == base64.b64encode(data[split:]).decode("ascii")
        assert result["failure"] is None and result["status"] == 0
