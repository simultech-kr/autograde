"""Live, synthetic checks for interrupting the attached Docker CLI.

Use only the opt-in, preloaded local Python grading image. The tests create
private, uniquely named test containers and never operate on a class database.
"""
from pathlib import Path
import subprocess
import time
from uuid import uuid4

import pytest

from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_grader import InfrastructureGradingError, ProcessResult, SubprocessExecutor


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=15).strip()


@pytest.mark.parametrize("already_exists", [False, True], ids=["lost-client", "name-conflict"])
def test_live_interruption_owns_only_the_current_case(tmp_path, isolated_image, isolated_runtime, already_exists):
    if isolated_runtime != "docker":
        pytest.skip("The attached path is specific to Docker")
    assert "sha256:" in isolated_image
    assert docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").startswith("unix:///")
    instance = "lifecycle-" + uuid4().hex
    name = "autograde-" + uuid4().hex
    holder = None

    class InterruptClient(SubprocessExecutor):
        def __init__(self):
            self.calls = []
            self.running_id = None

        def run(self, argv, **limits):
            self.calls.append(argv[1])
            if already_exists or argv[1] != "run":
                return super().run(argv, **limits)
            assert "--rm" in argv and "--pull=never" in argv
            client = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                until = time.monotonic() + 10
                while client.poll() is None and time.monotonic() < until:
                    found = docker("ps", "--quiet", "--no-trunc", "--filter",
                                   f"label=io.autograde.instance={instance}", "--filter", "status=running")
                    if found:
                        assert len(found) == 64
                        self.running_id = found
                        break
                    time.sleep(.02)
            finally:
                if client.poll() is None:
                    client.kill()
                client.wait(timeout=5)
            return ProcessResult(client.returncode, timed_out=True)

    def inventory():
        return docker("ps", "--all", "--quiet", "--no-trunc", "--filter",
                      f"label=io.autograde.instance={instance}").splitlines()

    executor = InterruptClient()
    # Simulate a collision even with a prior container from the same instance.
    # The case-specific label is the only distinguishing property.
    if already_exists:
        holder = docker("create", "--name", name, "--pull=never", "--network=none",
                        "--label", "io.autograde.managed=true",
                        "--label", f"io.autograde.instance={instance}", isolated_image, "true")
    try:
        with FixedStdioContainerGrader(instance_label=instance, name_factory=lambda: name, executor=executor) as grader:
            with pytest.raises(InfrastructureGradingError) as failure:
                grader._run_case(isolated_image, "python", b"import time\ntime.sleep(1.8)\n",
                                 b"", "python_first", 2, work=Path(tmp_path))
            assert failure.value.code == "fixed_stdio_execution_failed"
            assert not grader.active_container_names
        if already_exists:
            assert inventory() == [holder] and executor.calls == ["run", "ps"]
        else:
            assert executor.running_id and executor.calls == ["run", "ps", "rm"]
            assert not inventory()
        assert not list(tmp_path.glob(".fixed-stdio-*"))
    finally:
        for identity in inventory():
            assert identity in (holder, executor.running_id)
            docker("rm", "--force", identity)
    assert not inventory()
