"""Startup guidance for isolated grading, with no real container engine or network."""
import json
from unittest.mock import Mock

import pytest

from autograde import pilot_portal_cli as portal
from autograde.platform_grader import ProcessResult, SubprocessExecutor
from autograde.platform_runner_image import RunnerImageAvailabilityError


PIN = "private.example/classroom/grader@sha256:" + "a" * 64
SECRET = "/private/runner/secret-key\naccess_token=hidden"


def _config(tmp_path, image=PIN, runtime="docker"):
    path = tmp_path / "portal.csv"
    path.write_text(
        "key,value\ncourse_key,synthetic\ndata_root,local-state\nlisten,127.0.0.1\n"
        "port,18080\npublic_base_url,https://api.example.edu\n"
        "web_port,18081\nweb_public_base_url,https://web.example.edu\n"
        f"grading_runtime,{runtime}\ninstructor_assignment_web_enabled,true\ninstructor_runner_image,{image}\n",
        encoding="utf-8",
    )
    return path


def _failure(capsys, path, error="RunnerImageAvailabilityError"):
    assert portal.main(["--config", str(path), "--isolated"]) == 1
    captured = capsys.readouterr()
    assert not captured.err and len(captured.out.splitlines()) == 1
    result = json.loads(captured.out)
    assert result["ok"] is False and result["error"] == error
    for private in ("private.example", "a" * 64, "access_token", "secret-key", "hidden", str(path.parent)):
        assert private not in captured.out
    assert "채점" in captured.out and "하세요." in captured.out
    return result


@pytest.mark.parametrize("runtime", ["docker", "podman"])
def test_isolated_startup_reports_unavailable_local_image_before_binding(tmp_path, monkeypatch, capsys, runtime):
    inspect = Mock(return_value=ProcessResult(1, stderr=SECRET.encode()))
    monkeypatch.setattr(SubprocessExecutor, "run", inspect)
    monkeypatch.setattr(portal, "create_server", lambda *a, **kw: pytest.fail("unexpected listener"))
    monkeypatch.setattr(portal, "PilotLocalGrader", lambda: pytest.fail("host fallback"))
    result = _failure(capsys, _config(tmp_path, runtime=runtime))
    inspect.assert_called_once()
    argv = inspect.call_args.args[0]
    assert argv[:3] == (runtime, "image", "inspect") and argv[-1] == PIN
    assert result["code"] == "runner_image_missing"
    for hint in ("실행 계정", "권한", "승인된 채점기", "instructor_runner_image", "SHA-256"):
        assert hint in result["message"]


def test_invalid_csv_reference_keeps_config_error_and_reports_fix(tmp_path, capsys):
    report = _failure(capsys, _config(tmp_path, image="private.example/grader:latest"), error="PilotConfigError")
    assert report["code"] == "runner_image_invalid_reference"
    assert "@sha256:" in report["message"] and "64자리" in report["message"]
    assert not (tmp_path / "local-state").exists()


@pytest.mark.parametrize("code,hint", [
    ("runner_image_missing", "설치"),
    ("runner_image_invalid_reference", "@sha256:"),
    ("runner_image_digest_mismatch", "RepoDigests"),
    ("runner_image_platform_mismatch", "Linux"),
    ("runner_image_runtime_unavailable", "소켓"),
    ("runner_image_inspect_timeout", "부하"),
    ("runner_image_inspect_output_limit", "크기"),
    ("runner_image_inspect_malformed", "형식"),
    ("runner_image_inspect_failed", "조회"),
])
def test_only_known_failure_codes_reach_the_operator(tmp_path, monkeypatch, capsys, code, hint):
    def fail(*args, **kwargs):
        raise RunnerImageAvailabilityError(code, SECRET + PIN) from OSError(SECRET)

    monkeypatch.setattr(portal, "run", fail)
    report = _failure(capsys, _config(tmp_path))
    assert report["code"] == code
    assert hint in report["message"]


@pytest.mark.parametrize("code", ["runner_image_missing\n" + SECRET, "ok", "unknown", None, ["runner_image_missing"]])
def test_unknown_or_untrusted_codes_always_use_safe_fallback(tmp_path, monkeypatch, capsys, code):
    monkeypatch.setattr(portal, "run", Mock(side_effect=RunnerImageAvailabilityError(code, SECRET)))
    report = _failure(capsys, _config(tmp_path))
    assert report["code"] == "runner_image_inspect_failed"
    assert "조회" in report["message"]


def test_unrelated_runtime_failure_is_not_classified_by_its_message(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(portal, "run", Mock(side_effect=RuntimeError("runner_image_missing " + SECRET)))
    assert portal.main(["--config", str(_config(tmp_path)), "--isolated"]) == 1
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["error"] == "RuntimeError" and "code" not in result
    assert "runner_image" not in captured.out and "secret-key" not in captured.out and not captured.err
