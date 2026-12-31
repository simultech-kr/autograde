"""Offline checks of the supplier/target boundary without a server or grading engine."""
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_prebuilt_portal as build
from scripts.portal_installer import prebuilt_runtime as runtime
from test_prebuilt_files import web


def test_runtime_method_is_exactly_bound_to_the_reviewed_deployment():
    source = (build.ROOT / 'scripts/deploy/deploy.py').read_bytes()
    assert build.digest(source) == build.DEPLOY
    script = build.runtime_method(source)
    compile(script, 'web_install', 'exec')
    sequence = [b"'-m', 'venv'", b"'--require-hashes'", b"'--no-index'", b"    check_python_runtime(root",
                b'_check_retry_paths(root)', b"'ci', '--include=dev'", b'_web_component(source, verify=False)',
                b'    place(web)', b'_web_component(source, verify=True)', b'    check_http(deploy, root)']
    loc = [script.index(key) for key in sequence]
    assert sorted(loc) == loc and b"'run', 'build'" not in script
    with pytest.raises(ValueError):
        build.runtime_method(source + b' ')


@pytest.mark.parametrize("count", (0, 2))
def test_missing_or_duplicate_embedded_import_never_generates_a_tool(count):
    with pytest.raises(ValueError):
        build.target_hook(b'    import deploy\n' * count)


@pytest.fixture
def trial(tmp_path, monkeypatch, web):
    edition = 'standard'
    meta = dict(edition=edition, deploy=build.DEPLOY, arch='amd64', node=build.NODE, npm=build.NPM,
                release=build.FIRST_CLASS, runtime=build.installer.PINS['amd64'],
                archive=build.resolve(build.FIRST_CLASS).archives[edition])
    deploy = (build.ROOT / 'scripts/deploy/deploy.py').read_bytes()
    monkeypatch.setattr(build, 'inputs', lambda *_: (meta.copy(), deploy))
    program = tmp_path.resolve() / 'program.pyz'
    payload = build.prebuilt_files.pack(web, meta)
    kw = dict(payload=payload, approved=build.digest(payload))
    return program, meta, kw


def test_supplier_and_recipient_do_not_offer_each_others_actions(trial):
    program, meta, options = trial
    first = build.assemble(None, 'standard')
    packaged = build.assemble(None, 'standard', **options)
    assert packaged != first and packaged == build.assemble(None, 'standard', **options)
    for tool, actions in ((first, ['check', 'install', 'restore-setup']), (packaged, ['compile'])):
        program.write_bytes(tool)
        with ZipFile(BytesIO(tool)) as z:
            assert ('portal.bin' in z.namelist()) is (tool == packaged)
            if tool == packaged:
                for name in ('offline_install', 'restore_setup'):
                    assert z.read(build.BASE + name + '.py').count(b'bind(deploy, inputs, src)') == 1
            else:
                assert b'bind(deploy' not in z.read(build.BASE + 'offline_install.py')
        for action in actions:
            proc = subprocess.run([sys.executable, '-ISB', program, action, '--kit', program.parent],
                                  capture_output=True, timeout=15)
            assert proc.returncode == 2 and b'invalid choice' in proc.stderr


@pytest.mark.parametrize('failure', ['missing', 'empty', 'wrong', 'mutated', 'edition', 'node', 'archive'])
def test_external_approval_does_not_override_structure_or_scope(failure, trial):
    program, meta, options = trial
    if failure in ('missing', 'wrong'):
        options['approved'] = None if failure == 'missing' else 'a' * 64
    elif failure == 'empty':
        options['payload'] = None
    elif failure == 'mutated':
        options['payload'] += b'X'
        options['approved'] = build.digest(options['payload'])
    else:
        meta[failure] += '-different'
    with pytest.raises(ValueError):
        build.assemble(None, 'standard', **options)


def test_embedded_payload_change_is_rejected_before_the_host_is_touched(trial):
    program, meta, options = trial
    tool = build.assemble(None, 'standard', **options)
    with ZipFile(BytesIO(tool)) as z:
        members = {n: z.read(n) for n in z.namelist()}
    members['portal.bin'] += b'!'
    program.write_bytes(build.installer._bundle(members))
    env = dict(os.environ, PRIVATE_NAME='secret-example')
    proc = subprocess.run([sys.executable, '-ISB', program, 'check', '--kit', program.parent / 'secret-example'],
                          env=env, capture_output=True, timeout=10)
    assert proc.returncode == 1 and json.loads(proc.stdout)['stage'] == 'package'
    assert b'secret-example' not in proc.stdout and not proc.stderr


def test_original_source_and_the_running_service_are_not_replaced(monkeypatch, trial, tmp_path):
    _, meta, opts = trial
    isolated = tmp_path.resolve() / 'new'
    isolated.mkdir()
    monkeypatch.setattr(runtime, 'BUNDLE', (meta, opts['payload']))
    monkeypatch.setattr(runtime, 'PHASE', 'target')
    runtime.place(isolated)
    original = (isolated / '.next/BUILD_ID').read_bytes()
    with pytest.raises(FileExistsError):
        runtime.place(isolated)
    assert (isolated / '.next/BUILD_ID').read_bytes() == original


@pytest.mark.parametrize('change', ['node', 'npm'])
def test_exact_tools_in_private_temp_or_stop(monkeypatch, tmp_path, change):
    called = []
    def invoke(command, **kw):
        called.append(kw['cwd'])
        assert kw['cwd'] == kw['env']['HOME'] == kw['env']['TMPDIR']
        assert 'NODE_OPTIONS' not in kw['env']
        return b'other' if Path(command[0]).name == change else build.NODE.encode()
    monkeypatch.setattr(runtime.subprocess, 'check_output', invoke)
    for name in ('node', 'npm'):
        exe = tmp_path / name
        exe.touch(mode=0o700)
    monkeypatch.setenv('PATH', str(tmp_path.resolve()))
    with pytest.raises(ValueError):
        runtime.versions({'node': build.NODE, 'npm': build.NPM}, tmp_path / 'kit')
    assert called and not Path(called[0]).exists()
