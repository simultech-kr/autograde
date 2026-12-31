"""Rehearse the trusted local builds on a dedicated Mac with a local, preloaded Docker image.

The two editions run serially. Only the demo driver, pytest and tests come
from the checkout. Each server uses its own verified, offline-installed wheel.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_bicycle_institution as release
from faculty_live import IMAGE


REHEARSE = """
from pathlib import Path
import sys
site, root, image = sys.argv[1:]
sys.path.insert(0, site)
from autograde import assignment_transfer, fixed_stdio_grader, instructor_assignment_transfer
from autograde import platform_http, platform_state
import pytest
sys.path.append(root)
from tests.isolated import conftest
actual = []
class Observe:
    def pytest_runtest_logreport(self, report):
        if report.when == 'call':
            actual.append(report.outcome)
check = Path(root) / 'tests/integration/test_python_transferred_lesson.py'
status = pytest.main(['-p', 'no:cacheprovider', '-W', 'error', '-q', '--tb=short',
                      '--python-grading-image=' + image, str(check)], plugins=[conftest, Observe()])
assert status == 0 and actual == ['passed'], (status, actual)
for name, module in tuple(sys.modules.items()):
    if name == 'autograde' or name.startswith('autograde.'):
        assert Path(module.__file__).resolve().is_relative_to(site), name
"""


def rehearse(folder, wheelhouse):
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError('Run with Python 3.12 and assertions enabled')
    if os.environ.get('DOCKER_HOST') or not subprocess.check_output(
            ['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'],
            text=True, timeout=10).startswith('unix:///'):
        raise RuntimeError('A local Docker Desktop socket is required')
    subprocess.run(['docker', 'image', 'inspect', IMAGE], check=True, timeout=20, stdout=subprocess.DEVNULL)
    kit = release.builder()
    inputs, _, _ = kit.snapshot(ROOT, True)
    release.check_inventory(inputs)
    manifest = json.loads((folder / 'CHECK.json').read_text(encoding='utf-8'))
    assert manifest['candidate'] == release.VERSION and manifest['new_install_only'] is True
    results = {}
    for edition in ('standard', 'google'):
        archive = folder / 'server' / (edition + '.tar.gz')
        receipt = release.verify_archive(kit, archive, edition, inputs)
        assert receipt == manifest['editions'][edition]
        with release.installed_site(kit, archive, wheelhouse) as (site, _):
            # Docker Desktop requires this user's local context. Avoid inherited
            # pytest switches, dynamic plugins or checkout PYTHONPATH.
            env = {key: os.environ[key] for key in ('PATH', 'HOME', 'TMPDIR', 'DOCKER_CONTEXT', 'DOCKER_CONFIG')
                   if key in os.environ}
            env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
            subprocess.run([sys.executable, '-IB', '-c', REHEARSE, str(site), str(ROOT), IMAGE],
                           cwd=site.parent, check=True, timeout=300, env=env)
        results[edition] = dict(archive=receipt['sha256'], wheel=receipt['wheel_sha256'],
                                independent_submissions=[1, 2], scores=[60, 100], previous_best=60)
    return dict(candidate=release.VERSION, image=IMAGE, editions=results, production_approved=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--server', type=Path, required=True)
    parser.add_argument('--wheelhouse', type=Path, required=True)
    parser.add_argument('--result', type=Path, required=True)
    args = parser.parse_args()
    if os.path.lexists(args.result):
        parser.error('Select a new evidence file')
    result = rehearse(args.server.resolve(strict=True), args.wheelhouse.resolve(strict=True))
    with args.result.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
