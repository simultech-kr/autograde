"""Runtime tests use only local, synthetic resources and fixed Python snippets."""
import base64
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2] / "examples/python-workshop/browser"


@pytest.fixture
def runtime(monkeypatch):
    module = runpy.run_path(str(ROOT / "runtime.py"))["runtime_payload"].__globals__
    monkeypatch.setitem(module, "urlopen", lambda *args, **kwargs: pytest.fail("unexpected network request"))
    return module


def test_explicit_download_required_and_bad_cache_never_replaced(runtime, tmp_path):
    payload = runtime["runtime_payload"]
    with pytest.raises(FileNotFoundError, match="오프라인"):
        payload(tmp_path)
    path = tmp_path / runtime["ARCHIVE"]
    path.write_bytes(b"not an archive")
    with pytest.raises(ValueError, match="해시"):
        payload(tmp_path, download=True)
    assert path.read_bytes() == b"not an archive"


def test_only_pinned_members_and_all_notices_are_included(runtime, tmp_path):
    info = {"version": "0.27.7", "platform": "emscripten_3_1_58", "python": "3.12.7"}
    files = {name: name.encode() for name in (*runtime["BOOT"], *runtime["ASSETS"])}
    files["pyodide-lock.json"] = json.dumps({"info": info}).encode()
    files["other.js"] = b"must not be included"
    archive = tmp_path / runtime["ARCHIVE"]
    with tarfile.open(archive, "w:gz") as handle:
        for name, content in files.items():
            member = tarfile.TarInfo("package/" + name)
            member.size = len(content)
            handle.addfile(member, io.BytesIO(content))
    runtime["SHA512"] = hashlib.sha512(archive.read_bytes()).hexdigest()
    notices = []
    for key, title, source, _ in runtime["NOTICES"]:
        content = f"notice {key}".encode()
        (tmp_path / f"{key}-LICENSE.txt").write_bytes(content)
        notices.append((key, title, source, hashlib.sha256(content).hexdigest()))
    runtime["NOTICES"] = notices
    payload = runtime["runtime_payload"](tmp_path)
    assert payload["scripts"] == "pyodide.asm.js\npyodide.js\n"
    assert set(payload["assets"]) == set(runtime["ASSETS"])
    for name, encoded in payload["assets"].items():
        assert base64.b64decode(encoded) == files[name]
    assert payload["version"] == "3.12.7"
    assert [n["text"] for n in payload["notices"]] == [f"notice {k}" for k, *_ in notices]
    (tmp_path / "pyodide-LICENSE.txt").write_bytes(b"truncated")
    with pytest.raises(ValueError, match="해시"):
        runtime["runtime_payload"](tmp_path)


def test_wrong_download_never_populates_cache(runtime, tmp_path):
    class Download(io.BytesIO):
        def geturl(self):
            return runtime["PACKAGE_URL"]

    runtime["urlopen"] = lambda url, **kw: Download(b"incomplete")
    with pytest.raises(ValueError, match="해시"):
        runtime["runtime_payload"](tmp_path, download=True)
    assert list(tmp_path.iterdir()) == []


def _run(code, *inputs, trace=False):
    # Exercise the exact batch wrapper in a fresh CPython interpreter, without
    # requiring browser or WASM dependencies in the server's unit test suite.
    js = (ROOT / "runtime.js").read_text(encoding="utf-8")
    wrapper = js.split("const PYTHON_EXERCISE = " + chr(96), 1)[1].split(chr(96), 1)[0]
    prefix = "import sys\n_batch = sys.stdin.buffer.read().decode('utf-8')\n"
    wrapper = wrapper.removesuffix("\n").replace("\njson.dumps({", "\nprint(json.dumps({") + ")\n"
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-X", "utf8", "-c", prefix + wrapper],
        input=json.dumps({"code": code, "inputs": inputs, "trace": trace}).encode(),
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(result.stdout)["results"]


def test_fresh_globals_stdin_stdout_and_main_module_per_input():
    code = """\
import sys
import __main__
assert __main__.__dict__ is globals() and __file__ == "main.py"
assert "seen" not in globals()
seen = input()
print(seen)
sys.stdout.buffer.write(sys.stdin.buffer.read())
sys.exit(0)
"""
    assert _run(code, "가\n", "나\n") == [
        {"stdout": word + "\n", "error": "", "line": None} for word in ("가", "나")
    ]


@pytest.mark.parametrize(("code", "kind", "line"), [
    ("print(1)\nif True\n pass", "SyntaxError", 2),
    ("def f():\n return 2/0\nf()", "ZeroDivisionError", 2),
    ("import sys\nsys.exit(2)", "SystemExit", 2),
    ("print(input())", "EOFError", 1),
    ("print('가'*3000)", "8,192", 1),
    ("import sys\nsys.stdout.buffer.writelines([b'x'*4096]*3)", "8,192", 2),
    ("import sys\nprint('x'*9999, file=sys.stderr)", "8,192", 2),
])
def test_error_location_and_bounds(code, kind, line):
    result, = _run(code, "")
    assert kind in result["error"]
    assert result["line"] == line
    assert len(result["error"]) <= 512
    assert len(result["stdout"].encode()) <= 8192


def test_error_does_not_hide_next_case():
    first, second = _run("print(10 // int(input()))", "0", "2")
    assert "ZeroDivisionError" in first["error"]
    assert second == {"stdout": "5\n", "error": "", "line": None}


def _signal():
    return runpy.run_path(str(ROOT / "exercises.py"))["exercises"]()[0]["example"]


def test_optional_trace_reflects_actual_values_before_and_after_repair():
    example = _signal()
    text = "4\n75 80 20 99\n"
    before, again = _run(example, text, "1\n70\n", trace=True)
    after, = _run(example.replace("current += 1", "current += 1\n        else:\n            current = 0"),
                  text, trace=True)
    assert [row["signal"] for row in before["trace"]] == [75, 80, 20, 99]
    assert [row["current"] for row in before["trace"]] == [1, 2, 2, 3]
    assert [row["best"] for row in before["trace"]] == [1, 2, 2, 3]
    assert [row["current"] for row in after["trace"]] == [1, 2, 0, 1]
    assert [row["best"] for row in after["trace"]] == [1, 2, 2, 2]
    assert again["trace"] == [{"signal": 70, "current": 1, "best": 1}]
    assert before["stdout"] == "3\n" and after["stdout"] == "2\n"
    assert "trace" not in _run(example, text)[0]


def test_unsupported_trace_is_omitted_without_changing_program_results():
    example = _signal()
    for program, text in [
        (example.replace("longest_run", "other"), "1\n80\n"),
        (example.replace("return best", "return -1"), "1\n80\n"),
        (example.replace("print(longest_run(readings))", "print(longest_run(readings) + 1)"), "1\n80\n"),
        (example.replace("current += 1", "current = True"), "1\n80\n"),
        (example.replace("current += 1", "current = 1000"), "1\n80\n"),
        (example.replace("current += 1", "current = 1 / 0"), "1\n80\n"),
        (example.replace("best = max(best, current)", "best = 'abc'"), "1\n80\n"),
        (example, "11\n" + "80 " * 11),
        (example, "1\n80 72\n"),
    ]:
        assert _run(program, text, trace=True) == _run(program, text)


def test_trace_supports_ten_samples_and_skips_longer_inputs():
    ten, eleven = _run(_signal(), "10\n" + "75 " * 10, "11\n" + "70 " * 11, trace=True)
    assert len(ten["trace"]) == 10
    assert ten["trace"][-1] == {"signal": 75, "current": 10, "best": 10}
    assert eleven == {"stdout": "11\n", "error": "", "line": None}
