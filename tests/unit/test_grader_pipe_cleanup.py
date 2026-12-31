"""Reader threads release both streams before callers release Popen references."""
import subprocess
import sys

import pytest

from autograde.platform_grader import (
    AssessmentGradingError, PILOT_LOCAL_RUNNER, PilotLocalGrader, SubprocessExecutor,
)
from test_platform_pilot_grader import _limits, _workspace


@pytest.mark.parametrize("engine", ["container_cli", "pilot"])
@pytest.mark.parametrize("timeout", [False, True])
def test_reader_owns_pipe_for_success_and_timeout(monkeypatch, tmp_path, engine, timeout):
    opened = []
    start = subprocess.Popen

    def remember(*args, **kwargs):
        child = start(*args, **kwargs)
        opened.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", remember)
    program = "import time\ntime.sleep(10)" if timeout else 'print(\'{"score":1,"max_score":1}\')'
    budget = 0.15 if timeout else 5
    if engine == "container_cli":
        result = SubprocessExecutor().run(
            [sys.executable, "-I", "-c", program], timeout_seconds=budget,
            max_stdout_bytes=1024, max_stderr_bytes=1024,
        )
        assert result.timed_out == timeout
    else:
        with PilotLocalGrader(limits=_limits(timeout_seconds=budget)) as grader:
            args = dict(workspace=_workspace(tmp_path, program), runner_image=PILOT_LOCAL_RUNNER, max_score=1)
            if timeout:
                with pytest.raises(AssessmentGradingError) as caught:
                    grader.grade(**args)
                assert caught.value.code == "assessment_timeout"
            else:
                assert grader.grade(**args).score == 1
    assert len(opened) == 1
    child = opened[0]
    assert child.poll() is not None and child.stdout.closed and child.stderr.closed
