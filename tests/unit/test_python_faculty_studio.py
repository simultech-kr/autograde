"""Exercise the installed studio independently of the large WebAssembly runtime."""
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde import python_faculty_studio as studio, python_lab_browser as lab, python_faculty


def _page():
    script = "\n".join(old for old, _ in studio._GUIDANCE)
    head = f'<meta content="{studio._hash(script)}">'.encode()
    payload = dict(lessons=[{"title": "DO_NOT_INHERIT"}], worker="test", bridge="<script>init()</script>",
                   assets={"python": "bytes"}, notices=[], version="3.12.7", pyodide="runtime")
    return (head + studio.SEPARATOR + studio._block(payload) + b"</script><script>" +
            script.encode() + b"</script>")


def _fixture(tmp_path, monkeypatch):
    page = _page()
    root = tmp_path / "python-lab"
    root.mkdir()
    source = root / lab.PAGE
    source.write_bytes(page)
    monkeypatch.setattr(lab, "PAGE_SHA256", sha256(page).hexdigest())
    monkeypatch.setattr(studio, "_ready", None)
    return SimpleNamespace(paths=SimpleNamespace(root=tmp_path)), source


def test_installed_renderer_matches_portable_studio_and_preserves_public_notices():
    output = studio._from_lab(_page())
    raw = output.split(b'id="runtime">', 1)[1].split(b'</script>', 1)[0]
    assert b"<" not in raw
    payload = json.loads(raw)
    assert "lessons" not in payload and "DO_NOT_INHERIT" not in output.decode()
    assert payload["bridge"] == "<script>init()</script>"
    assert len(payload["notices"]) == 5
    head, tail = (b64decode(x).decode() for x in payload["studentShell"])
    for old, new in studio._GUIDANCE:
        assert new in tail
    assert studio._hash(tail.removeprefix("<script>").removesuffix("</script>")) in head
    assert output == studio.compose(python_faculty.render(), payload)
    assert b'id="studio-check"' in output and b'id="student-export"' in output


def test_assembly_once_per_worker_but_never_accept_a_missing_or_replaced_runtime(tmp_path, monkeypatch):
    admin, source = _fixture(tmp_path, monkeypatch)
    expected = studio._from_lab(_page())
    build = Mock(wraps=studio._from_lab)
    monkeypatch.setattr(studio, "_from_lab", build)
    monkeypatch.setattr(studio, "STUDIO_SHA256", sha256(expected).hexdigest())
    assert studio.available(admin) and not build.called
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(workers.map(studio.render, [admin] * 12))
    assert results[0] == expected and all(item is results[0] for item in results)
    build.assert_called_once()
    source.unlink()
    assert not studio.available(admin)
    with pytest.raises(lab.LabUnavailable):
        studio.render(admin)
    source.write_bytes(_page().replace(b"test", b"fake"))
    assert not studio.available(admin)
    with pytest.raises(lab.LabUnavailable):
        studio.render(admin)


def test_different_final_digest_is_never_published_or_cached(tmp_path, monkeypatch):
    admin, _ = _fixture(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="편집기"):
        studio.render(admin)
    assert studio._ready is None


def test_runner_prefix_matches_lesson_authoring_source():
    root = Path(__file__).resolve().parents[2]
    reference = (root / "examples/python-workshop/semester/author_runner.js").read_text(encoding="utf-8")
    actual = (python_faculty._assets() / "studio_runner.js").read_text(encoding="utf-8")
    assert actual == reference.partition("async function run(){")[0]
