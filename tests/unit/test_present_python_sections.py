"""The local presentation should expire even when its tab stays open."""
from pathlib import Path
from types import SimpleNamespace
import importlib.util
import sys

import pytest


@pytest.fixture
def presenter(monkeypatch):
    file = Path(__file__).resolve().parents[2] / "scripts/present_python_sections.py"
    monkeypatch.setattr(sys, 'path', sys.path.copy())
    spec = importlib.util.spec_from_file_location("sections_display", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("reason", ["timeout", "tab", "browser"])
def test_display_stops_and_does_not_wait_past_30_minutes(presenter, monkeypatch, reason):
    class Clock:
        seconds = 0

        def wait(self, millis):
            assert 0 < millis <= 1000 and self.seconds < 1800
            self.seconds += 60

    clock = Clock()
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', SimpleNamespace(Error=RuntimeError))
    monkeypatch.setattr(presenter, 'time', SimpleNamespace(monotonic=lambda: clock.seconds))
    browser = SimpleNamespace(is_connected=lambda: reason != "browser" or clock.seconds < 60)
    page = SimpleNamespace(is_closed=lambda: reason == "tab" and clock.seconds >= 60,
                           wait_for_timeout=clock.wait)
    presenter.display(page, browser)
    assert clock.seconds == (1800 if reason == 'timeout' else 60)


@pytest.fixture
def project(presenter, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(presenter, 'ROOT', root)
    for name in ('node', 'web/package.json', 'web/package-lock.json', 'web/tsconfig.json',
                 'web/next.config.ts', 'web/tests/fixtures.ts', 'src/autograde/web_tokens.css',
                 'web/src/editor.tsx', 'web/.env.production', 'web/src/.env.local',
                 'web/node_modules/next/dist/bin/next', 'web/node_modules/next/package.json',
                 'web/node_modules/.package-lock.json'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    monkeypatch.setenv('NODE_OPTIONS', '--reject-inherited-options')
    monkeypatch.setenv('NEXT_PUBLIC_PRIVATE', 'never-copy')
    monkeypatch.setattr(presenter.shutil, 'which', lambda _: str(root / 'node'))
    builds = []

    def build(command, *, cwd, env, timeout, check):
        assert command == [str(root / 'node'), 'node_modules/next/dist/bin/next', 'build', '--webpack']
        assert not list(cwd.rglob('.env*'))
        assert set(env) == {'NODE_ENV', 'NEXT_TELEMETRY_DISABLED', 'PATH', 'HOME'}
        assert env['NODE_ENV'] == 'production' and timeout == 240 and check
        builds.append(cwd)
        (cwd / '.next/cache').mkdir(parents=True)
        (cwd / '.next/BUILD_ID').write_text(str(len(builds)))
        (cwd / '.next/page.js').write_text('compiled')

    monkeypatch.setattr(presenter.subprocess, 'run', build)
    return SimpleNamespace(root=root, builds=builds, build=build)


@pytest.mark.parametrize('input_name', [
    'node', 'web/package.json', 'web/package-lock.json', 'web/tsconfig.json', 'web/next.config.ts',
    'web/tests/fixtures.ts', 'src/autograde/web_tokens.css', 'web/src/editor.tsx',
    'web/node_modules/next/package.json', 'web/node_modules/next/dist/bin/next', 'web/node_modules/.package-lock.json',
])
def test_only_exact_input_reuses_a_complete_web_build(presenter, project, input_name):
    old = project.root / 'build/python-sections-demo/web/.next/BUILD_ID'
    old.parent.mkdir(parents=True)
    old.write_text('old')
    initial = presenter.prepare_web()
    assert initial.parent.parent == project.root / 'build/python-sections-cache'
    assert not (initial / '.next/cache').exists()
    (project.root / 'web/.env.production').write_text('never-copy')
    (project.root / 'web/tests/unrelated.test.ts').touch()
    assert presenter.prepare_web() == initial
    assert len(project.builds) == 1
    source = project.root / input_name
    original = source.read_bytes()
    source.write_bytes(original + b'changed')
    changed = presenter.prepare_web()
    assert changed != initial and (changed / '.next/BUILD_ID').read_text() == '2'
    source.write_bytes(original)
    assert presenter.prepare_web() == initial
    assert len(project.builds) == 2 and (initial / '.next/BUILD_ID').read_text() == '1'
    assert old.read_text() == 'old'


@pytest.mark.parametrize('problem', ['partial', 'modified', 'aliased', 'env', 'wrong-modules', 'extra-config'])
def test_never_replaces_partial_web_directory_or_existing_build(presenter, project, problem):
    web = presenter.prepare_web()
    if problem == 'partial':
        (web.parent / 'build.sha256').unlink()
    elif problem == 'modified':
        (web / '.next/page.js').write_text('unexpected')
    elif problem == 'aliased':
        replacement = web.rename(web.parent / 'kept')
        web.symlink_to(replacement, target_is_directory=True)
    elif problem == 'env':
        (web / '.env.local').touch()
    elif problem == 'extra-config':
        (web / 'next.config.js').touch()
    else:
        (web / 'node_modules').unlink()
        (web / 'node_modules').symlink_to(project.root, target_is_directory=True)
    (web / 'keep').write_text('owned')
    with pytest.raises(presenter.TrialError):
        presenter.prepare_web()
    assert (web / 'keep').read_text() == 'owned'
    assert len(project.builds) == 1


def test_cache_is_not_published_when_build_inputs_change(presenter, project, monkeypatch):
    def change_during_build(*args, **kwargs):
        project.build(*args, **kwargs)
        (project.root / 'web/src/new.ts').touch()

    monkeypatch.setattr(presenter.subprocess, 'run', change_during_build)
    with pytest.raises(presenter.TrialError, match='입력 파일이 변경'):
        presenter.prepare_web()
    assert not list((project.root / 'build/python-sections-cache').iterdir())


def test_no_writes_through_external_source_or_build_links(presenter, project):
    outside = project.root / 'other'
    outside.mkdir()
    linked = project.root / 'web/src/extra'
    linked.symlink_to(outside, target_is_directory=True)
    with pytest.raises(presenter.TrialError, match='심볼릭 링크'):
        presenter.prepare_web()
    linked.unlink()
    (project.root / 'build').symlink_to(outside, target_is_directory=True)
    with pytest.raises(presenter.TrialError, match='심볼릭 링크'):
        presenter.prepare_web()
    assert not list(outside.iterdir()) and not project.builds


def test_explicit_web_skips_cache_and_disallows_runtime_overrides(presenter, project, monkeypatch):
    web = project.root / 'web'
    (web / '.next').mkdir()
    (web / '.next/BUILD_ID').write_text('manual')
    monkeypatch.setattr(presenter, 'sys', SimpleNamespace(platform='darwin', version_info=(3, 12)))
    monkeypatch.setattr(presenter.os, 'geteuid', lambda: 501, raising=False)
    monkeypatch.setattr(presenter.os, 'environ', {'NODE_OPTIONS': 'ignore', 'NEXT_PUBLIC_PRIVATE': 'ignore'})

    def docker(command, **kwargs):
        return 'unix:///socket' if 'inspect' in command else 'local'

    monkeypatch.setattr(presenter.subprocess, 'check_output', docker)
    with pytest.raises(presenter.TrialError, match='운영 설정'):
        presenter.preflight(web)
    (web / '.env.production').unlink()
    assert presenter.preflight(web) == web
    assert presenter.os.environ == {'DOCKER_CONTEXT': 'local'}
    assert not project.builds
