"""Build policy checks. No Apple tools, network access or shipped bundles required."""
import json
from pathlib import Path
import sys

import pytest

if sys.version_info < (3, 11):
    pytest.skip("The packaging scripts need hashlib.file_digest", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_compact_mac as c
finally:
    sys.path.pop(0)

BASE = 'next/dist/bin/next'
FIRST = '.next/next-server.js.nft.json'
SECOND = '.next/next-minimal-server.js.nft.json'


def record(*paths, version=1):
    return json.dumps(dict(files=paths, version=version))


def test_tracing_resolves_server_entries_and_preserves_source_boundaries():
    files = {"node_modules/app/a.js", "node_modules/b/index.js", ".next/server/file.js"}
    assert c.trace(files, {
        FIRST:record("../node_modules/app/a.js", "server/file.js"),
        SECOND:record("../node_modules/app/a.js"),
        ".next/server/app/page.js.nft.json":record("../../../node_modules/b/index.js"),
    }) == {"app/a.js", "b/index.js"}


@pytest.mark.parametrize('name', ['../../web/y', '/home/x', 'C:foo', 'a\\b', '..', '', 0, None, 'bad\nname',
                                  '../node_modules/missing.js'])
def test_bad_trace_never_silently_dropped(name):
    with pytest.raises(ValueError):
        c.trace({"node_modules/a"}, {FIRST:record('../node_modules/a'), SECOND:record(name)})


def test_missing_server_trace_or_unknown_trace_schema():
    for recordset in [{}, {FIRST:record()}, {FIRST:record('../node_modules/a'), SECOND:record(version=2)}]:
        with pytest.raises(ValueError):
            c.trace({"node_modules/a"}, recordset)


def test_selection_keeps_parent_licenses_exports_and_complete_webpack_aliases():
    keep = {BASE, 'client-only/index.js', 'client-only/error.js', 'client-only/package.json', 'next/package.json',
            'next/LICENSE', 'next/dist/compiled/webpack/BasicEvaluatedExpression.js', 'next/dist/COPYING',
            'other/lib/x.js', 'other/lib/NOTICE.md', 'other/package.json', 'sample/image.wasm'}
    modules = keep | {'next/dist/compiled/@next/font/package.json', 'next/dist/unused.js'}
    traced = {'other/lib/x.js'}
    cli = {BASE}
    assert c.select(modules, traced, cli) == keep
    assert traced == {'other/lib/x.js'} and cli == {BASE} and len(modules) == len(keep)+2


@pytest.mark.parametrize('folder', c.EXCLUDED)
def test_new_runtime_dependency_blocks_pruning(folder):
    new = folder + "needed.js"
    with pytest.raises(ValueError):
        c.select({BASE, new}, {new}, {BASE})
    with pytest.raises(ValueError):
        c.select({BASE, new}, {BASE}, {new})


def test_retain_cli_paths_and_detect_missing_dependency():
    assert BASE in c.start_files() and len(c.start_files()) == 114
    with pytest.raises(ValueError):
        c.select({BASE}, {'app/missing.js'}, {BASE})
    with pytest.raises(ValueError):
        c.select(set(), set(), set())


def test_cli_receipt_change_blocks_build(tmp_path, monkeypatch):
    path = tmp_path / "test.json"
    path.write_bytes(c.CLI.read_bytes()+b" ")
    monkeypatch.setattr(c, "CLI", path)
    with pytest.raises(ValueError, match="경로"):
        c.start_files()


def test_presenter_and_guide_only_target_the_compact_version():
    assert b"Mac 1.13" in c.presenter() and b"Mac 1.12" not in c.presenter()
    assert b"1.13.0" in c.guide() and b"1.12.0" not in c.guide()
    for page in [c.guide(), c.presenter()]:
        assert b"return best" in page
    assert c.mac.COMPACT == ("1.13.0", "14")


def test_invalid_original_never_creates_output(tmp_path):
    parent = tmp_path.resolve()
    app = parent / "New.app"
    with pytest.raises((OSError, ValueError)):
        c.stage(parent, parent, app)
    assert not app.exists()
    app.mkdir()
    (app/"keep").write_bytes(b"existing")
    with pytest.raises(ValueError):
        c.stage(parent, parent, app)
    assert (app/"keep").read_bytes() == b"existing"


def test_modified_modules_metadata_and_execute_permission_fail(monkeypatch):
    original = {"lib/app.js": ("a"*64, False)}
    monkeypatch.setattr(c, "MODULE_PIN", c._pin(original))
    c.verify_modules(original)
    for candidate in [{}, {"lib/app.js": ("b"*64, False)}, {"lib/app.js": ("a"*64, True)},
                      dict(original, extra=("a"*64, False))]:
        with pytest.raises(ValueError):
            c.verify_modules(candidate)


def test_route_probe_requires_unchanged_reference(tmp_path, monkeypatch):
    def probe(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"{}")
    monkeypatch.setattr(c.subprocess, "run", probe)
    with pytest.raises(ValueError, match="응답"):
        c.check_routes(tmp_path)
