"""Check the packaged classroom's own two Python answers, never student data."""
import os
from pathlib import Path
import tempfile

_DIGEST = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
_IMAGE = f"docker.io/library/autograde-kit-python-312-{_DIGEST[:16]}@sha256:{_DIGEST}"


def _diagnostic(result):
    """Reduce bounded, private Docker output to a launcher's fixed error code."""
    if not result.returncode or result.timed_out or result.stderr_truncated:
        return None
    error = result.stderr.lower()
    if b"no space left on device" in error or b"disk quota exceeded" in error:
        return "SPACE"
    if b"cannot connect to the docker daemon" in error or b"docker daemon socket" in error:
        return "DOCKER"
    if any(marker in error for marker in (
        b"mounts denied", b"not shared from the host", b"bind source path does not exist",
        b"error while creating mount source path",
    )):
        return "WORKSPACE"
    if b"/workspace/submission/" in error and any(marker in error for marker in (
        b"permission denied", b"operation not permitted", b"no such file or directory",
    )):
        return "WORKSPACE"
    return None


def _diagnose(image):
    # The server intentionally does not return CLI output from grading. On
    # infrastructure failure only, exercise one additional fixed literal with
    # the identical bounded supervisor, readonly input mount and cleanup.
    from autograde.fixed_stdio_grader import FixedStdioContainerGrader
    from autograde.operations_grading_engine import check_grading_engine
    from autograde.platform_grader import InfrastructureGradingError, SubprocessExecutor

    if check_grading_engine("docker")["code"] != "ok":
        return "DOCKER"

    class DiagnosticExecutor(SubprocessExecutor):
        issue = None

        def run(self, argv, **limits):
            result = super().run(argv, **limits)
            # Attached Docker runs can fail during creation or execution.
            # Follow-up ps/rm calls must not overwrite the original cause.
            if argv[1] in {"create", "start", "run"}:
                self.issue = _diagnostic(result)
            return result

    executor = DiagnosticExecutor()
    with tempfile.TemporaryDirectory(prefix="ag-input-probe-") as folder:
        try:
            with FixedStdioContainerGrader(runtime="docker", executor=executor) as grader:
                grader._run_case(image, "python", b"pass\n", b"", "compile", 2,
                                 work=Path(folder).resolve(strict=True))
        except InfrastructureGradingError:
            return executor.issue or "GRADER"
    # A later successful bind is not proof the failed assessment succeeded.
    return "GRADER"


def check(live):
    """After the verified grader image probe, require real fixed-stdio grading."""
    if live.IMAGE != _IMAGE:
        return "GRADER"
    endpoint = os.environ.get("DOCKER_HOST", "")
    if (os.environ.get("DOCKER_CONTEXT") or not endpoint.startswith("unix:///")
            or not endpoint[8:].strip("/") or not endpoint.isprintable()
            or any(c in endpoint for c in "?#")):
        return "REMOTE"
    try:
        tmp = os.environ.get("TMPDIR")
        if not tmp or not Path(tmp).is_absolute():
            return "SPACE"
        root = Path(tmp).resolve(strict=True)
        if (root != Path(tempfile.gettempdir()).resolve(strict=True) or not root.is_dir()
                or "," in str(root) or not str(root).isprintable()):
            return "SPACE"
        live.dependencies(live.ROOT)
        from autograde.operations_python import exercise_python

        result = exercise_python("docker", _IMAGE)
        if not isinstance(result, dict):
            return "GRADER"
        if result.get("code") == "python_runtime_unavailable":
            return _diagnose(_IMAGE)
        expected = {"solution_score": 100, "negative_score": 0, "tests_per_answer": 5}
        if (result.get("code") != "ok"
                or any(type(result.get(k)) is not int or result[k] != v for k, v in expected.items())):
            return "GRADER"
    except OSError:
        return "SPACE"
    except Exception:
        return "GRADER"
    return None
