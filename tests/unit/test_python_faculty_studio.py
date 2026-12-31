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
    head = (f'<meta content="{studio._hash(script)}"><textarea id="source" rows="3"></textarea>'
            '<button class="solid" id="run">실행</button>').encode()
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
    monkeypatch.setattr(studio, "_bulk_ready", None)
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
    assert 'id="source" disabled' in head and 'id="run" disabled' in head
    assert 'source.disabled = false' in tail and '$("run").disabled = false' in tail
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


def test_bulk_studio_keeps_student_shell_identical_and_rehashes_the_teacher_page():
    ordinary = studio._from_lab(_page())
    expanded = studio._from_lab(_page(), bulk=True)
    marker = b'<script type="application/json" id="runtime">'
    raw = expanded.split(marker, 1)[1].split(b"</script>", 1)[0]
    assert ordinary.split(marker, 1)[1].split(b"</script>", 1)[0] == raw
    assert b'id="bulk-open"' not in ordinary and b'bulk-open' not in raw
    assert expanded.count(b'id="bulk-open"') == expanded.count(b'id="bulk-note"') == 1
    assert b"bulkCases.invalidate();" not in ordinary
    assert b"  version++;\n  bulkCases.invalidate();\n  resetPractice();" in expanded
    assert expanded.index(b'id="bulk-note"') < expanded.index(b'id="cases"')
    page = expanded.decode()
    assert "unsafe-inline" not in page
    for tag in ("script", "style"):
        block = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        assert studio._hash(block) in page.partition("</head>")[0]
    assert expanded == studio.compose(python_faculty.render(), json.loads(raw), bulk=True)
    with pytest.raises(ValueError, match="여러 테스트 추가"):
        studio.compose(python_faculty.render(), json.loads(raw), bulk=True, legacy=True)


def test_bulk_cache_is_distinct_and_requires_an_intact_lab(tmp_path, monkeypatch):
    admin, source = _fixture(tmp_path, monkeypatch)
    normal = studio._from_lab(_page())
    bulk = studio._from_lab(_page(), bulk=True)
    monkeypatch.setattr(studio, "STUDIO_SHA256", sha256(normal).hexdigest())
    monkeypatch.setattr(studio, "BULK_STUDIO_SHA256", sha256(normal).hexdigest())
    assert studio.render(admin) == normal
    with pytest.raises(ValueError, match="편집기"):
        studio.render(admin, bulk=True)
    assert studio._bulk_ready is None and studio._ready == normal
    monkeypatch.setattr(studio, "BULK_STUDIO_SHA256", sha256(bulk).hexdigest())
    with ThreadPoolExecutor(max_workers=3) as workers:
        pages = list(workers.map(lambda _: studio.render(admin, bulk=True), range(6)))
    assert pages[0] == bulk and all(page is pages[0] for page in pages)
    assert studio.render(admin) == normal
    source.unlink()
    with pytest.raises(lab.LabUnavailable):
        studio.render(admin, bulk=True)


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


def test_isolated_scheduler_keeps_input_order_cancels_peers_and_stops_queueing():
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required for the studio scheduler")
    base = (python_faculty._assets() / "studio_runner.js").read_text(encoding="utf-8")
    program = studio.independent_runner(base) + r"""
const assert = require('node:assert/strict');
let jobs = [], running = 0, peak = 0, stopped = 0;
const tick = () => new Promise(resolve => setImmediate(resolve));
runOneInput = (source, inputs, signal) => new Promise((resolve, reject) => {
  assert.equal(inputs.length, 1);
  peak = Math.max(peak, ++running);
  const abort = () => { stopped++; reject(new Error('stopped')); };
  signal.addEventListener('abort',abort,{once:true});
  jobs.push({input:inputs[0], complete:() => {
    signal.removeEventListener('abort',abort);
    running--;
    resolve([inputs[0]]);
  }, fail:() => {
    signal.removeEventListener('abort',abort);
    running--;
    reject(new Error('failed'));
  }});
});
process.exitCode = 1; // A pending Promise alone does not keep Node alive.
(async()=>{
  const controller = new AbortController(), progress = [];
  const tests = Array.from({length:50},(_,i)=>({input:String(i)}));
  const pending = simulate('pass',tests,controller.signal,(n,total)=>progress.push([n,total]));
  assert.equal(jobs.length,2);
  for(let i=1;i<50;i++){
    jobs[i].complete();
    await tick();
  }
  jobs[0].complete();
  assert.deepEqual(await pending, tests.map(t=>t.input));
  assert.equal(peak,2);
  assert.equal(stopped,0);
  assert.deepEqual(progress,tests.map((_,i)=>[i+1,50]));
  const failed = simulate('pass',tests,controller.signal);
  jobs[50].fail();
  await assert.rejects(failed,/failed/);
  assert.equal(stopped,1);
  assert.equal(jobs.length,52);
  const halted = simulate('pass',tests,controller.signal);
  controller.abort();
  await assert.rejects(halted,/stopped/);
  assert.equal(stopped,3);
  await assert.rejects(simulate('pass',tests,controller.signal),{name:'AbortError'});
  assert.equal(jobs.length,54);
  process.exitCode = 0;
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    subprocess.run([node, "-e", program], check=True, timeout=10)
