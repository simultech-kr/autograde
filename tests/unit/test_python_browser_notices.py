"""Offline verification for the faculty and student Python runtime notices."""
from base64 import b64encode
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import runpy
import shutil

import pytest


WORKSHOP = Path(__file__).resolve().parents[2] / "examples/python-workshop"


@pytest.fixture
def notices():
    spec = spec_from_file_location("browser_notices", WORKSHOP / "semester/browser_notices.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_notices_are_distinct_offline_and_include_the_original_text(notices, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("unexpected network request"))
    originals = runpy.run_path(str(WORKSHOP / "browser/runtime.py"))["NOTICES"]
    rows = notices.extra_notices()
    assert len(rows) == 5
    assert all(set(n) == {"title", "url", "text"} and n["url"].startswith("https://") for n in rows)
    assert len({n["title"] for n in rows} | {original[1] for original in originals}) == 14
    assert len({n["url"] for n in rows}) == 5
    assert sha256(rows[0]["text"].encode()).hexdigest() == (
        "4919cfb14a73cd64fcef67b107613970cf1659a09aa675dba31314f373bc7204")
    assert "Julian Seward" in rows[0]["text"] and "1.0.6" in rows[0]["url"]
    assert "HACL* Contributors" in rows[1]["text"] and "MIT License" in rows[1]["text"]
    assert "INRIA and Microsoft Corporation" in rows[2]["text"] and "Apache License" in rows[2]["text"]
    assert "Dmitry Chestnykh" in rows[3]["text"]
    assert "Samuel Neves" in rows[4]["text"] and "CC0 1.0 Universal" in rows[4]["text"]
    rows[0]["text"] = "overwrite"
    assert notices.extra_notices()[0]["text"] != "overwrite"


@pytest.mark.parametrize("name", ["HACL.txt", "bzip2-1.0.6.txt.b64", "Apache-2.0.txt", "CC0-1.0.txt"])
@pytest.mark.parametrize("action", ["changed", "missing", "nonfile"])
def test_unreviewed_license_material_cannot_enter_distribution(notices, tmp_path, name, action):
    notices.DIRECTORY = shutil.copytree(notices.DIRECTORY, tmp_path / "isolated")
    target = notices.DIRECTORY / name
    if action == "changed":
        raw = target.read_bytes()
        target.write_bytes(raw[:7] + b"x" + raw[8:])
    else:
        target.unlink()
        if action == "nonfile":
            target.mkdir()
    with pytest.raises(ValueError):
        notices.extra_notices()


@pytest.fixture
def runtime(notices):
    # Small synthetic data permits a clean offline checkout without a Pyodide cache.
    original = [{"title": str(i), "url": "https://example.org", "text": "sample"} for i in range(9)]
    notices._ORIGINAL = sha256(json.dumps(original, separators=(",", ":"), sort_keys=True).encode()).hexdigest()
    notices._SCRIPTS = {key: sha256(key.encode()).hexdigest() for key in notices._SCRIPTS}
    notices._ASSETS = {key: sha256(key.encode()).hexdigest() for key in notices._ASSETS}
    return {"version": "3.12.7", "pyodide": "0.27.7", "notices": original, "worker": "worker",
            "bridge": "bridge", "assets": {k: b64encode(k.encode()).decode() for k in notices._ASSETS}}


def test_accepts_both_original_and_supplemented_payload_once(notices, runtime):
    notices.verify_runtime(runtime)
    runtime["notices"].extend(notices.extra_notices())
    notices.verify_runtime(runtime)
    runtime["notices"].extend(notices.extra_notices())
    with pytest.raises(ValueError):
        notices.verify_runtime(runtime)


@pytest.mark.parametrize("key", ["worker", "bridge", "version", "pyodide", "assets", "notices"])
def test_requires_reviewed_fields(notices, runtime, key):
    runtime[key] = "unreviewed"
    with pytest.raises(ValueError):
        notices.verify_runtime(runtime)


@pytest.mark.parametrize("key", ["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "other"])
def test_checks_every_runtime_asset(notices, runtime, key):
    runtime["assets"][key] = b64encode(b"changed").decode()
    with pytest.raises(ValueError):
        notices.verify_runtime(runtime)


@pytest.mark.parametrize("action", ["reorder", "truncate", "replace", "link"])
def test_refuses_partial_or_modified_notices(notices, runtime, action):
    rows = runtime["notices"]
    rows.extend(notices.extra_notices())
    if action == "reorder":
        rows[0], rows[1] = rows[1], rows[0]
    elif action == "truncate":
        rows.pop()
    elif action == "replace":
        rows[0]["text"] = "replaced"
    else:
        rows[-1]["url"] = "https://example.org"
    with pytest.raises(ValueError):
        notices.verify_runtime(runtime)
