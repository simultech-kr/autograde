"""Offline checks on browser-lab evidence, using only tiny synthetic packages."""
from hashlib import sha256, sha512
import io
import json
from pathlib import Path
import runpy
import tarfile
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
REVIEW = runpy.run_path(str(ROOT / "scripts/python_class_browser_review.py"))["inspect_browser"].__globals__


def _server(file, page):
    file.write_text(f"PAGE_SHA256 = '{sha256(page).hexdigest()}'\nraise Exception('not imported')\n")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    runtime = REVIEW["RUNTIME"]
    monkeypatch.setitem(runtime, "urlopen", lambda *_a, **_kw: pytest.fail("unexpected network request"))
    stdlib = io.BytesIO()
    with ZipFile(stdlib, "w") as archive:
        archive.writestr("folder/", b"")
        archive.writestr("folder/one.py", "raise Exception('not imported')")
        archive.writestr("other.py", "pass")
    info = dict(version=runtime["VERSION"], python=runtime["PYTHON"], platform="emscripten_3_1_58", arch="wasm32")
    files = {
        "pyodide.asm.js": b"file one\n",
        "pyodide.js": b"file two\n\n",
        "pyodide.asm.wasm": b"wasm",
        "python_stdlib.zip": stdlib.getvalue(),
        "pyodide-lock.json": json.dumps(dict(info=info, packages={"NOT_SHIPPED": {}})).encode(),
    }
    package = tmp_path / runtime["ARCHIVE"]
    metadata = dict(name="pyodide", version=runtime["VERSION"], license="MPL-2.0")
    with tarfile.open(package, "w:gz") as tar:
        items = dict(files, **{"package.json": json.dumps(metadata).encode(), "unrelated.js": b"do not copy"})
        for name, data in items.items():
            entry = tarfile.TarInfo("package/" + name)
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    monkeypatch.setitem(runtime, "SHA512", sha512(package.read_bytes()).hexdigest())
    notices, original = [], {}
    for key, label, source, _ in runtime["NOTICES"]:
        data = f"{key} 고지\r\n</script>\n".encode()
        (tmp_path / f"{key}-LICENSE.txt").write_bytes(data)
        original[f"notices/browser/{key}.txt"] = data
        notices.append((key, label, source, sha256(data).hexdigest()))
    monkeypatch.setitem(runtime, "NOTICES", notices)
    payload = runtime["runtime_payload"](tmp_path)
    stock = REVIEW["render"](payload, REVIEW["exercises"]())
    server = tmp_path / "server.py"
    monkeypatch.setitem(REVIEW, "SERVER", server)
    _server(server, stock)
    return stock, payload, files, original


def test_byte_exact_evidence_and_no_lock_index_expansion(lab, tmp_path):
    stock, _, files, expected = lab
    report, evidence = REVIEW["inspect_browser"](stock, tmp_path)
    assert report["page_sha256"] == sha256(stock).hexdigest()
    assert report["pyodide"] == "0.27.7" and report["python"] == "3.12.7"
    assert report["arch"] == "wasm32" and report["platform"] == "emscripten_3_1_58"
    assert report["lock_records"] == 1 and report["stdlib_files"] == 2
    assert {row["name"]: row["sha256"] for row in report["assets"]} == {
        name: sha256(data).hexdigest() for name, data in files.items()}
    assert report["archive"]["sha256"] == sha256((tmp_path / report["archive"]["name"]).read_bytes()).hexdigest()
    assert report["archive"]["declared"] == "MPL-2.0"
    assert len(report["notices"]) == len(expected) == 9
    assert evidence == expected
    for item in report["notices"]:
        assert item["source_url"].startswith("https://raw.githubusercontent.com/")
        assert item["url"].startswith("https://github.com/")
        assert item["sha256"] == sha256(evidence[item["path"]]).hexdigest()
    text = json.dumps(report)
    assert not any(excluded in text for excluded in ("NOT_SHIPPED", "unrelated.js", "file one", str(tmp_path)))


def test_pin_and_independent_rebuild_must_both_pass(lab, tmp_path):
    stock = lab[0]
    altered = stock.replace(b"file one", b"new file", 1)
    assert altered != stock
    with pytest.raises(ValueError, match="원본"):
        REVIEW["inspect_browser"](altered, tmp_path)
    _server(REVIEW["SERVER"], altered)
    with pytest.raises(ValueError, match="일치"):
        REVIEW["inspect_browser"](altered, tmp_path)


@pytest.mark.parametrize("name", ["pyodide-0.27.7.tgz", "pyodide-LICENSE.txt", "cpython-notices-LICENSE.txt"])
def test_missing_and_corrupt_sources_fail_without_download(lab, tmp_path, name):
    path = tmp_path / name
    path.unlink()
    with pytest.raises(FileNotFoundError):
        REVIEW["inspect_browser"](lab[0], tmp_path)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="해시"):
        REVIEW["inspect_browser"](lab[0], tmp_path)


@pytest.mark.parametrize("topic", ["01-studio", "02-signal", "03-route", "04-votes"])
def test_single_lesson_gate_covers_data_scripts_and_shell(lab, topic):
    stock, payload, *_ = lab
    lesson = next(item for item in REVIEW["exercises"]() if item["id"] == topic)
    task = (REVIEW["BROWSER"].parent / "lessons" / topic / "README.md").read_text(encoding="utf-8").strip()
    cases = [dict(name=c["name"], input=c["input"], output=c["output"]) for c in lesson["cases"][1:]]
    released = dict(id="assigned", topic="수업 과제", title=lesson["title"], task=task, starter=lesson["starter"],
                    cases=cases)
    page = REVIEW["render"](payload, [released])
    verify = REVIEW["verify_lesson"]
    verify(page, stock, topic)
    for altered in [stock, page + b" ", page.replace(b"file one", b"new file", 1),
                    REVIEW["render"](payload, [dict(released, solution="never export")]),
                    REVIEW["render"](payload, [dict(released, cases=cases[:-1])])]:
        with pytest.raises(ValueError):
            verify(altered, stock, topic)
    with pytest.raises(ValueError):
        verify(page, stock, "../instructor")
    with pytest.raises(ValueError):
        verify(page, stock + b"!", topic)
