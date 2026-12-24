"""Only the fixed, bundled example may run in the optional OCI exercise."""
import json
from types import SimpleNamespace

import pytest

from autograde import operations_python as probe
from autograde import operations_cli

PIN = 'private.example/fixed@sha256:' + 'a' * 64
CONFIG = dict(grading_runtime='docker', instructor_assignment_web_enabled=True, instructor_runner_image=PIN)


def result(score=0):
    return SimpleNamespace(score=score, max_score=100,
        rubric={'compile': dict(status='passed'), **{f'case_{i}': dict(status='passed' if score else 'failed')
                                                   for i in range(1, 6)}})


def test_zero_alone_is_not_evidence():
    assert probe._compare(result(), {}, 0)
    assert probe._compare(result(100), {}, 100)
    for issue in ('python_syntax_check', 'python_time_limit', 'python_runtime_error'):
        assert not probe._compare(result(), dict(reason=issue), 0)
    for key in ('compile', 'case_3'):
        incomplete = result()
        del incomplete.rubric[key]
        assert not probe._compare(incomplete, {}, 0)
    assert not probe._compare(result(100), {}, 0)


@pytest.mark.parametrize('change', [dict(grading_runtime='pilot-local'), dict(instructor_assignment_web_enabled=False),
                                    dict(instructor_assignment_languages=['c', 'cpp'])])
def test_disabled_profiles_never_touch_engine(change, monkeypatch):
    monkeypatch.setattr(probe, "check_grading_engine", lambda *_: pytest.fail("disabled runtime"))
    assert probe.check_configured_python({**CONFIG, **change})['code'] == 'python_check_disabled'


@pytest.mark.parametrize('success', [True, False])
def test_installed_worksheet_isolated_and_always_cleaned_up(monkeypatch, success):
    seen = []

    def grade(self, *, workspace, runner_image, max_score):
        assert self.runtime == 'docker' and runner_image == PIN and max_score == 100
        assert {p.name for p in workspace.submission_path.iterdir()} == {'main.py', 'AUTOGRADE-BUNDLE.json'}
        assert len(json.loads((workspace.data_path / 'tests.json').read_text())['tests']) == 5
        seen.append(workspace.path)
        if len(seen) == 2 and not success:
            raise probe.InfrastructureGradingError('private', PIN)
        return result(100 if len(seen) == 1 else 0), {}

    monkeypatch.setattr(probe.FixedStdioContainerGrader, 'check_python_example', grade)
    out = probe.exercise_python('docker', PIN)
    assert len(seen) == 2 and not any(p.parent.parent.exists() for p in seen)
    assert (out['code'] == 'ok') == success and PIN not in str(out)


@pytest.mark.parametrize('failure', ['engine', 'image', 'grade', None])
def test_cli_short_circuits_and_returns_actionable_exit_code(monkeypatch, capsys, failure):
    events = []
    def invoke(stage):
        events.append(stage)
        return dict(code='failed' if failure == stage else 'ok', summary='checked', action='')
    monkeypatch.setattr(operations_cli, 'load_pilot_config', lambda _: SimpleNamespace(values={**CONFIG, 'data_root': '/unused'}))
    monkeypatch.setattr(probe, 'check_grading_engine', lambda _: invoke('engine'))
    monkeypatch.setattr(probe, 'check_instructor_image', lambda *_: invoke('image'))
    monkeypatch.setattr(probe, 'exercise_python', lambda *_: invoke('grade'))
    assert operations_cli.main(['python-check', '--config', 'synthetic']) == (2 if failure else 0)
    msg = capsys.readouterr().out
    assert json.loads(msg)['ok'] is (failure is None) and PIN not in msg
    assert events == ['engine', 'image', 'grade'][:{'engine': 1, 'image': 2}.get(failure, 3)]
