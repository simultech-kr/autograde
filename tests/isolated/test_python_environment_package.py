"""Use the real approved learning image; leave course data and official grades untouched."""
import base64

import pytest

from autograde.learning_runtime_worker import LearningRuntimeWorker, RuntimeFault


def test_python312_package_prepares_runs_standard_library_and_removes_workspace(request, tmp_path):
    image = request.config.getoption("--learning-runtime-image")
    if not image:
        pytest.skip("Real package acceptance requires --learning-runtime-image")
    worker = LearningRuntimeWorker(tmp_path / "worker", image=image)
    owner = {"course_key": "qa", "student_identity": "a" * 64, "assignment_id": "python_lab"}
    scoped = {"operation": "package", "environment_package": "python-3.12", "owner": owner}
    checkpoint = "lcp_" + "a" * 32
    code = b"import sys, statistics\nprint(sys.version_info[:2], statistics.mean([20, 22]))\n"
    project = {"checkpoint_id": checkpoint, "files": [{"path": "main.py", "content": base64.b64encode(code).decode()}]}
    try:
        assert worker.dispatch({**scoped, "action": "status"})["session"] is None
        sid = worker.dispatch({**scoped, "action": "create", **project})["session"]["id"]
        other_owner = {**owner, "student_identity": "b" * 64}
        other = {**scoped, "owner": other_owner}
        assert worker.dispatch({**other, "action": "status"})["session"] is None
        other_sid = worker.dispatch({**other, "action": "create", **project})["session"]["id"]
        assert other_sid != sid
        execution = {**project, "session_id": sid, "language": "python", "sources":["main.py"]}
        with pytest.raises(RuntimeFault) as foreign:
            worker.dispatch({**other, "action": "run", **execution})
        assert foreign.value.status == 404
        result = worker.dispatch({**scoped, "action": "run", **execution})
        assert result["status"] == "completed" and result["run"]["stdout"] == "(3, 12) 21\n"
        assert result["checkpoint_id"] == checkpoint
        with pytest.raises(RuntimeFault, match="Python 3.12"):
            worker.dispatch({"operation": "run", "owner": owner, **execution})
        assert worker.dispatch({"operation": "close", "owner": owner, "session_id": sid,
                                "checkpoint_id": checkpoint})["cleanup_verified"]
        assert not (worker.root / sid).exists()
        assert worker.dispatch({**other, "action": "status"})["session"]["id"] == other_sid
        assert worker.dispatch({**other, "action": "run", **execution, "session_id": other_sid})["status"] == "completed"
        assert worker.dispatch({"operation":"close", "owner":other_owner, "session_id":other_sid,
                                "checkpoint_id":checkpoint})["cleanup_verified"]
        assert not (worker.root / other_sid).exists()
    finally:
        worker.close()
