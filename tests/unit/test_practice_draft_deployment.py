"""Keep partial server-draft rollouts out of both new and installed portals."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
MODULE = "src/autograde/python_practice_draft.py"


@pytest.fixture
def deploy(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return runpy.run_path(str(ROOT / "scripts/build_python_institution.py"))["deploy"]


def _put(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _export(root, deploy, *, drafts):
    names = (deploy.REQUIRED_RELEASE_FILES | deploy.TERM_FILES | deploy.WEB_SUBMISSION_FILES
             | deploy.BROWSER_PRACTICE_FILES | deploy.PRACTICE_DRAFT_FILES
             | {"src/autograde/instructor_web.py", "web/src/proxy.ts"})
    if not drafts:
        names -= deploy.PRACTICE_DRAFT_ASSETS
    manifest = {}
    for name in names:
        tokens = deploy._PRACTICE_DRAFT_MARKERS.get(name, ()) if drafts else ()
        manifest[name] = _put(root / name, b"\n".join([name.encode(), *tokens]))
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    return manifest


def test_older_portal_is_supported_until_any_private_draft_entry_point_appears(tmp_path, deploy):
    root = tmp_path.resolve()
    manifest = _export(root, deploy, drafts=False)
    assert deploy.source_files(root, installed_snapshot=True) == manifest
    for name, tokens in deploy._PRACTICE_DRAFT_MARKERS.items():
        if name in deploy.PRACTICE_DRAFT_ASSETS:
            # An unlisted asset on disk must not turn this into an older installation.
            _put(root / name, b"unlisted")
        else:
            manifest[name] = _put(root / name, tokens[0])
        deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=True)
        assert all(asset in str(caught.value) for asset in deploy.PRACTICE_DRAFT_ASSETS)
        if name in deploy.PRACTICE_DRAFT_ASSETS:
            (root / name).unlink()
        else:
            manifest[name] = _put(root / name, name.encode())


def test_stale_draft_wiring_fails_even_if_checksum_was_recalculated(tmp_path, deploy):
    root = tmp_path.resolve()
    manifest = _export(root, deploy, drafts=True)
    assert deploy.source_files(root) == manifest
    for name, tokens in deploy._PRACTICE_DRAFT_MARKERS.items():
        actual = (ROOT / name).read_bytes()
        assert all(token in actual for token in tokens), name
        original = (root / name).read_bytes()
        for token in tokens:
            manifest[name] = _put(root / name, original.replace(token, b""))
            deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
            with pytest.raises(ValueError, match="release source is incomplete") as caught:
                deploy.source_files(root)
            assert name in str(caught.value)
        manifest[name] = _put(root / name, original)


def test_built_student_javascript_must_include_each_draft_action_and_endpoint(tmp_path, deploy):
    root = tmp_path.resolve()
    web = root / "source/web"
    for name in ("node_modules/next/dist/bin/next", ".next/BUILD_ID", ".next/server/app/page.js",
                 ".next/server/app/student/page.js", ".next/server/app/healthz/route.js"):
        _put(web / name, b"fixture")
    bundle = b"\n".join(sorted(deploy._PRACTICE_DRAFT_CLIENT))
    _put(web / ".next/static/css/main.css", bundle)
    chunk = web / ".next/static/chunks/student.js"
    _put(chunk, b"previous version")
    assert deploy.web_runtime_digest(root)
    _put(root / "source" / MODULE, b"drafts")
    for token in deploy._PRACTICE_DRAFT_CLIENT:
        _put(chunk, bundle.replace(token, b""))
        with pytest.raises(ValueError, match="임시본"):
            deploy.web_runtime_digest(root)
    _put(chunk, bundle)
    assert deploy.web_runtime_digest(root)


def test_installed_python_imports_are_checked_only_for_draft_capable_builds(tmp_path, deploy, monkeypatch):
    calls = []
    monkeypatch.setattr(deploy, "execute", calls.append)
    deploy.check_python_runtime(tmp_path, {})
    assert all(deploy.PRACTICE_DRAFT_CHECK not in call for call in calls)
    _put(tmp_path / "source" / MODULE, b"drafts")
    deploy.check_python_runtime(tmp_path, {})
    assert [tmp_path / ".venv/bin/python", "-IB", "-c", deploy.PRACTICE_DRAFT_CHECK] in calls
    subprocess.run([sys.executable, "-IB", "-c",
                    "import sys; sys.path.insert(0, sys.argv[1])\n" + deploy.PRACTICE_DRAFT_CHECK,
                    str(ROOT / "src")], check=True)
