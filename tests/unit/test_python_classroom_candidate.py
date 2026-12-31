"""Regression checks for the candidate-only browser rehearsal, without a network."""
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import shutil
import tarfile
import zipfile

import pytest

CHECK = Path(__file__).resolve().parents[1] / 'isolated/check_python_classroom_candidate.py'


@pytest.fixture
def tool():
    return runpy.run_path(str(CHECK))


def wheel_file(path):
    with zipfile.ZipFile(path, 'w') as wheel:
        wheel.writestr("autograde/__init__.py", b"")
        wheel.writestr("autograde/service.py", b"sample")
        wheel.writestr("autograde/workshops/python_bicycle/starter/README.md", b"sample exercise")


def test_requires_exact_installed_wheel_including_data(tool, tmp_path):
    wheel = tmp_path / "candidate.whl"
    wheel_file(wheel)
    site = tmp_path / 'site'
    with zipfile.ZipFile(wheel) as package:
        package.extractall(site)
    check = tool["verify_install"]
    assert check(site, wheel) == 3
    (site / "autograde/__pycache__").mkdir()
    (site / "autograde/__pycache__/service.cpython-312.pyc").write_bytes(b"cache")
    assert check(site, wheel) == 3
    unexpected = site / "autograde/new.py"
    unexpected.write_bytes(b"extra source")
    with pytest.raises(ValueError, match="Installed server"):
        check(site, wheel)
    unexpected.unlink()
    (site / "autograde/workshops/python_bicycle/starter/README.md").write_bytes(b"not reviewed")
    with pytest.raises(ValueError, match="Installed server"):
        check(site, wheel)


def test_editable_checkout_rejected(tool, tmp_path):
    wheel = tmp_path / "candidate.whl"
    wheel_file(wheel)
    repo, site = tmp_path / 'checkout', tmp_path / 'site'
    with zipfile.ZipFile(wheel) as package:
        package.extractall(repo)
    site.mkdir()
    (site / "autograde").symlink_to(repo / "autograde", target_is_directory=True)
    with pytest.raises(ValueError, match="isolated installation"):
        tool["verify_install"](site, wheel)


def setup_archive(tool, here, extra=""):
    archive = here / 'standard.tar.gz'
    inputs = {
        tool['LAB']: b"packaged-lab",
        tool['WHEEL']: b"packaged-wheel",
        'web/package-lock.json': b"lock",
        'web/src/fixture.tsx': b"from the candidate",
        'src/autograde/__init__.py': b"do not import",
        'src/autograde/pilot_portal_cli.py': b"do not import",
        'config/nginx-autograde-portal.conf.example': b"nginx-from-the-candidate",
        'scripts/deploy/deployment_config.py': b"deployment renderer",
    }
    if extra:
        inputs[extra] = b"unapproved"
    manifest = {name: sha256(data).hexdigest() for name, data in inputs.items()}
    inputs[".autograde-source-manifest.json"] = json.dumps(manifest).encode()
    with tarfile.open(archive, 'w:gz') as tar:
        for name, data in inputs.items():
            entry = tarfile.TarInfo(tool["PREFIX"] + name)
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    web = here / 'deps'
    (web / 'node_modules').mkdir(parents=True)
    (web / '.next').mkdir()
    (web / '.next/BUILD_ID').write_text('stale')
    (web / '.env').write_text('ignore')
    (web / 'package-lock.json').write_bytes(b"lock")
    return archive, tool["digest"](archive), web


def test_stages_candidate_frontend_without_old_build_or_checkout_application(tool, tmp_path):
    args = setup_archive(tool, tmp_path)
    staged = tmp_path / 'fresh'
    tool['stage'](staged, *args)
    assert not (staged / 'web/.next').exists()
    assert not (staged / 'web/.env').exists()
    assert (staged / 'web/src/fixture.tsx').read_bytes() == b"from the candidate"
    modules = staged / 'web/node_modules'
    assert modules.is_dir() and not modules.is_symlink()
    (modules / 'next-wrote-cache').touch()
    assert not (args[2] / 'node_modules/next-wrote-cache').exists()
    assert (staged / 'config/nginx-autograde-portal.conf.example').read_bytes() == b"nginx-from-the-candidate"
    assert (staged / tool['LAB']).read_bytes() == b"packaged-lab"
    assert not (staged / 'src/autograde/__init__.py').exists()
    assert not (staged / 'src/autograde/pilot_portal_cli.py').exists()
    assert (staged / "tests/isolated/check_first_course.py").is_file()
    assert (staged / "tests/isolated/test_python_practice_autosave.py").is_file()


@pytest.mark.parametrize("unexpected", ['web/../../escape', 'web/.env.local', 'web/.next/build', 'web/node_modules/some.js'])
def test_refuses_traversal_environment_and_prebuilt_frontend(tool, tmp_path, unexpected):
    args = setup_archive(tool, tmp_path, unexpected)
    with pytest.raises(ValueError, match="Unexpected candidate"):
        tool["stage"](tmp_path / 'fresh', *args)
    assert not (tmp_path / 'escape').exists()


def test_bad_digest_and_npm_lock_rejected(tool, tmp_path):
    archive, expected, web = setup_archive(tool, tmp_path)
    staged = tmp_path / 'fresh'
    with pytest.raises(ValueError, match="archive digest"):
        tool["stage"](staged, archive, "0" * 64, web)
    assert not staged.exists()
    (web / 'package-lock.json').write_bytes(b"wrong lock")
    with pytest.raises(ValueError, match="npm dependency lock"):
        tool["stage"](staged, archive, expected, web)


def test_pytest_discovers_classroom_options_before_other_paths(tool, tmp_path):
    import os
    import subprocess
    import sys

    root = tmp_path / 'fresh'
    tool['stage'](root, *setup_archive(tool, tmp_path))
    # Collection needs the real nested conftest, not Chrome or Docker.
    (root / "tests/isolated/test_python_practice_autosave.py").write_text(
        "def test_selection(request): pass\n")
    args = tool['autosave_args'](root, 'local-test')
    result = subprocess.run(
        [sys.executable, '-IB', '-m', 'pytest', *args, '--collect-only'], cwd=root, text=True, capture_output=True,
        env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTEST_ADDOPTS=''), timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "test_selection" in result.stdout


def test_rejects_unreviewed_verifier_without_executing_it(tool, tmp_path):
    verifier = tmp_path / tool["SEMVER_TOOL"]
    verifier.parent.mkdir()
    verifier.write_text("raise AssertionError('must not run')")
    with pytest.raises(ValueError, match="Unreviewed"):
        tool["verify_semver"](tmp_path)


@pytest.mark.parametrize('failure', ['before', 'after', None])
def test_verifies_pinned_replacement_before_and_after_build(tool, tmp_path, monkeypatch, failure):
    verifier = tmp_path / tool["SEMVER_TOOL"]
    verifier.parent.mkdir()
    shutil.copyfile(tool["ROOT"] / tool["SEMVER_TOOL"], verifier)
    vendor = tmp_path / "scripts/deploy/web_vendor"
    shutil.copytree(tool["ROOT"] / "scripts/deploy/web_vendor", vendor)
    calls = []
    api = runpy.run_path(str(verifier))

    def check(web, bundle, *, verify):
        assert verify is True and web == tmp_path / "web" and bundle == vendor
        stage = 'after' if 'build' in calls else 'before'
        calls.append(stage)
        if failure == stage:
            raise ValueError("unverified component")
        return 'verified'

    def build(command, *, cwd, **kwargs):
        assert command[-2:] == ['build', '--webpack'] and cwd == tmp_path / 'web'
        calls.append('build')

    monkeypatch.setattr(runpy, 'run_path', lambda path: dict(api, apply=check))
    monkeypatch.setattr(tool["subprocess"], 'run', build)
    if failure:
        with pytest.raises(ValueError, match='unverified component'):
            tool["build_web"](tmp_path, {})
    else:
        result = tool["build_web"](tmp_path, {})
        assert result == dict(semver_verified=True, semver_component='semver@7.8.6',
                              semver_provenance_sha256=tool['digest'](vendor / 'provenance.json'))
    assert calls == (['before'] if failure == 'before' else ['before', 'build', 'after'])
