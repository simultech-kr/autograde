"""Exercise the operator labels through the real worker with synthetic engine replies."""

import re
from types import SimpleNamespace

import pytest

from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_bundle_worker import _infrastructure_phase
from autograde.platform_grader import InfrastructureGradingError, ProcessResult
from scripts.operations_check.guidance import PHASES


IMAGE = "example.invalid/course@sha256:" + "a" * 64
CASES = {
    "fixed_stdio_execution_timeout": ProcessResult(-9, timed_out=True),
    "fixed_stdio_execution_nonzero": ProcessResult(125, stderr=b"private detail"),
    "fixed_stdio_execution_output_limit": ProcessResult(0, stderr_truncated=True),
    "container_runtime_unavailable": OSError("private detail"),
    "container_runtime_protocol_error": ProcessResult(True),
    "runner_image_runtime_unavailable": OSError("private detail"),
    "runner_image_inspect_timeout": ProcessResult(-9, timed_out=True),
    "runner_image_inspect_failed": ProcessResult(True),
    "runner_image_inspect_malformed": ProcessResult(0, stdout=b"private detail"),
    "runner_image_inspect_output_limit": ProcessResult(0, stdout_truncated=True),
    "runner_image_missing": ProcessResult(1),
    "runner_image_platform_mismatch": ProcessResult(0, stdout=b'{"Os":"windows","RepoDigests":[]}'),
    "runner_image_digest_mismatch": ProcessResult(0, stdout=b'{"Os":"linux","RepoDigests":[]}'),
    "runner_image_invalid_reference": None,
}


def test_guidance_has_one_korean_action_for_each_detailed_phase():
    assert PHASES.keys() == CASES.keys()
    assert len({title for title, _ in PHASES.values()}) == len(CASES)
    for title, action in PHASES.values():
        assert re.search("[가-힣]", title) and action.endswith("하세요.")
        assert not any(text in title + action for text in ("private detail", IMAGE, "재제출", "일괄 삭제"))
    assert "Linux" in PHASES["runner_image_platform_mismatch"][1]
    assert "SHA-256" in PHASES["runner_image_digest_mismatch"][1]
    assert "64자리" in PHASES["runner_image_invalid_reference"][1]


@pytest.mark.parametrize("expected", CASES)
def test_guidance_matches_observed_worker_phase(expected):
    reply = CASES[expected]

    def run(argv, **limits):
        assert reply is not None, "Invalid image names must fail before invoking the engine"
        if isinstance(reply, Exception):
            raise reply
        return reply

    grader = FixedStdioContainerGrader(executor=SimpleNamespace(run=run))
    with pytest.raises(InfrastructureGradingError) as failure:
        if expected.startswith("runner_image_"):
            grader._check_image(IMAGE if reply is not None else "unpinned")
        else:
            command = ("docker", "run", "--rm", "--label", "io.autograde.case=" + "b" * 32)
            grader._execute(command, timeout_seconds=20)
    phase = _infrastructure_phase(failure.value)
    assert phase == expected and phase in PHASES
    if phase.startswith("fixed_stdio_execution_"):
        assert failure.value.code == "fixed_stdio_execution_failed"
        assert "Docker" in PHASES[phase][0]


def test_legacy_and_unknown_events_cannot_claim_a_specific_diagnosis():
    for code in ("fixed_stdio_execution_failed", "runner_image_inspect_unknown", "private detail"):
        error = InfrastructureGradingError(code, "private detail")
        assert _infrastructure_phase(error) not in PHASES
