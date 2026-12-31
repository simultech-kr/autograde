"""A complete repeat of the same portal checks may retire earlier diagnostics."""
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest


@pytest.fixture
def trial(tmp_path, monkeypatch):
    if os.name != 'posix':
        pytest.skip('POSIX local portal checks')
    script = Path(__file__).resolve().parents[1] / 'isolated/check_portal_layout.py'
    spec = importlib.util.spec_from_file_location('check_portal_layout', script)
    layout = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, 'path', sys.path[:])
    spec.loader.exec_module(layout)
    root = tmp_path.resolve() / 'project'
    (root / 'build').mkdir(parents=True)
    (root / 'web/node_modules').mkdir(parents=True)
    original = root / 'web/node_modules/retain'
    original.write_bytes(b'dependency')
    live = root / 'web/.next/BUILD_ID'
    live.parent.mkdir()
    live.write_bytes(b'running portal')
    tools = {Path('tests/isolated/check.py'): b'original checks'}
    app = {'web/page.ts': b'initial page', 'src/autograde/app.py': b'backend'}
    monkeypatch.setattr(layout, 'ROOT', root)
    monkeypatch.setattr(layout, 'checks', lambda: tools.copy())
    monkeypatch.setattr(layout.portal_source_bundle, 'inspect',
                        lambda _: ({'inputs_sha256': layout.sha256(app['web/page.ts']).hexdigest()}, app.copy()))
    monkeypatch.setattr(layout.stable_run.verified_builds, 'idle', lambda _: None)
    monkeypatch.setattr(layout.stable_run.verified_builds, 'wait_idle', lambda _: None)
    yield layout, root / 'build/trial', tools, app
    assert original.read_bytes() == b'dependency'
    assert live.read_bytes() == b'running portal'


def test_fixed_page_retires_only_matching_failure_after_every_screen_passes(trial, monkeypatch):
    layout, dest, _, app = trial

    def exercise(stage):
        assert (stage / 'web/node_modules/retain').read_bytes() == b'dependency'
        assert not (stage / 'web/.next').exists()
        (stage / 'screens').mkdir()
        (stage / 'screens/assignment.png').write_bytes(b'synthetic')
        groups = sorted(layout.checkout.SCREENS)
        return groups if (stage / 'web/page.ts').read_bytes() == b'fixed' else groups[:-1]

    monkeypatch.setattr(layout, 'exercise', exercise)
    with pytest.raises(ValueError):
        layout.run(dest)
    before, = dest.glob('work-*')
    assert (before / 'screens/assignment.png').is_file()
    assert not (dest / 'verified.json').exists()
    app['web/page.ts'] = b'fixed'
    layout.run(dest)
    assert set(os.listdir(dest)) == {'summary.json', 'verified.json'}
    summary = json.loads((dest / 'summary.json').read_bytes())
    assert summary['scratch_removed'] and summary['screenshots'] == 1
    assert summary['production_approved'] is False
    assert summary['screen_groups'] == sorted(layout.checkout.SCREENS)


@pytest.mark.parametrize('change', ['inputs', 'tests'])
def test_input_changes_during_inspection_preserve_evidence(trial, monkeypatch, change):
    layout, dest, tools, app = trial

    def exercise(stage):
        if change == 'inputs':
            app['web/page.ts'] = b'changed'
        else:
            tools[Path('checks.py')] = b'new test'
        return sorted(layout.checkout.SCREENS)

    monkeypatch.setattr(layout, 'exercise', exercise)
    with pytest.raises(ValueError):
        layout.run(dest)
    assert not (dest / 'summary.json').exists()
    assert len(list(dest.glob('work-*'))) == 1


def test_unrelated_directory_and_alias_cannot_start_a_test(trial, monkeypatch):
    layout, dest, _, _ = trial
    monkeypatch.setattr(layout, 'exercise', lambda _: pytest.fail('unsafe destination'))
    outside = layout.ROOT / 'web/.next'
    dest.symlink_to(outside, target_is_directory=True)
    for path in (dest, dest / 'sub', dest.parent, outside, outside / 'sub'):
        with pytest.raises(ValueError):
            layout.run(path)
    assert not (outside / 'sub').exists()


@pytest.mark.parametrize('earlier', [False, True])
def test_clean_checkout_resumes_busy_copies_without_rebuilding(trial, monkeypatch, earlier):
    layout, dest, _, _ = trial
    delivery = layout.ROOT.parent / 'output'
    assert not delivery.exists()
    if earlier:
        monkeypatch.setattr(layout, 'exercise', lambda _: [])
        with pytest.raises(ValueError):
            layout.run(dest)
        previous, = dest.glob('work-*')

    def busy(path):
        if not earlier or path == previous:
            raise layout.stable_run.verified_builds.StillOpen()

    monkeypatch.setattr(layout, 'exercise', lambda _: sorted(layout.checkout.SCREENS))
    monkeypatch.setattr(layout.stable_run.verified_builds, 'wait_idle', busy)
    with pytest.raises(ValueError if earlier else layout.stable_run.verified_builds.StillOpen):
        layout.run(dest)
    marker, = dest.glob('pending-*.json' if earlier else 'waiting.json')
    assert marker.is_file() and not delivery.exists()
    proof = (dest / 'verified.json').read_bytes()
    monkeypatch.setattr(layout.stable_run.verified_builds, 'wait_idle', lambda _: None)
    monkeypatch.setattr(layout, 'exercise', lambda _: pytest.fail('must resume cleanup only'))
    layout.run(dest)
    assert set(os.listdir(dest)) == {'summary.json', 'verified.json'}
    assert (dest / 'verified.json').read_bytes() == proof
    assert json.loads((dest / 'summary.json').read_bytes())['scratch_removed'] is True
    assert not delivery.exists()


def test_aliased_delivery_directory_is_still_excluded(trial, monkeypatch):
    layout, dest, _, _ = trial
    (layout.ROOT.parent / 'output').symlink_to(dest.parent, target_is_directory=True)
    monkeypatch.setattr(layout, 'exercise', lambda _: pytest.fail('inside delivery folder'))
    with pytest.raises(ValueError):
        layout.run(dest)
    assert not dest.exists()
