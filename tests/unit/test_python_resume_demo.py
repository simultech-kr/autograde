"""The offline tour is limited to the reviewed instructional code and mock screens."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import runpy

import pytest


@pytest.fixture()
def demo(monkeypatch, tmp_path):
    build = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_python_resume_demo.py"))["build"]
    namespace = build.__globals__
    pins = namespace["CAPTURES"]
    assert len(pins) == 6
    assert sha256(namespace["SOURCE"].read_bytes()).hexdigest() == namespace["SOURCE_PIN"]
    for name in pins:
        data = b"mock image " + name.encode()
        (tmp_path / f"{name}.png").write_bytes(data)
        monkeypatch.setitem(pins, name, sha256(data).hexdigest())
    monkeypatch.setitem(namespace, "runtime", lambda _: {"bridge": "<script>void 0</script>"})
    return lambda name: build(None, tmp_path, tmp_path / name)


def test_demo_excludes_unreviewed_files_and_refuses_overwrite(tmp_path, demo):
    (tmp_path / "instructor-only.png").write_bytes(b"do not include")
    pin = demo("demo.html")
    raw = (tmp_path / "demo.html").read_bytes()
    assert pin == sha256(raw).hexdigest() == demo("again.html")
    page = raw.decode()
    assert "default-src 'none'" in page and "connect-src 'none'" in page
    assert page.count("data:image/png;base64,") == 6
    assert b64encode(b"do not include").decode() not in page
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert "script-src 'sha256-" + b64encode(sha256(script.encode()).digest()).decode() + "'" in page
    with pytest.raises(ValueError):
        demo("demo.html")
    assert (tmp_path / "demo.html").read_bytes() == raw


@pytest.mark.parametrize("missing", [False, True])
def test_demo_rejects_changed_or_missing_captures(tmp_path, demo, missing):
    image = tmp_path / "latest-editor.png"
    if missing:
        image.unlink()
    else:
        image.write_bytes(b"different student")
    with pytest.raises(ValueError, match="latest-editor.png"):
        demo("demo.html")
    assert not (tmp_path / "demo.html").exists()
