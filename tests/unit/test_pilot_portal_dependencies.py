"""Instructor preflight runs on the same path as the CLI and checkout launcher."""
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde import instructor_upload, pilot_portal_cli as portal


PILOT = {"grading_runtime": "pilot-local", "external_access_mode": "disabled",
         "instructor_assignment_web_enabled": True}


@pytest.fixture
def good_dependencies(monkeypatch):
    module = Mock()
    loader = Mock(return_value=module)
    upload = Mock(return_value={"file": b"x"})
    monkeypatch.setattr(portal, "import_module", loader)
    monkeypatch.setattr(instructor_upload, "parse_instructor_upload", upload)
    return loader, upload


@pytest.mark.parametrize("runtime", ["pilot-local", "docker", "podman"])
def test_enabled_authoring_checks_lazy_dependencies_in_each_mode(good_dependencies, runtime):
    loader, upload = good_dependencies
    values = dict(PILOT, grading_runtime=runtime, instructor_runner_image="pinned",
                  web_public_base_url="https://web.example.edu", public_base_url="https://api.example.edu")
    portal._validate_mode(values, isolated=runtime != "pilot-local")
    assert {call.args[0].split(".")[0] for call in loader.call_args_list} == {
        "cryptography", "defusedxml", "openpyxl"
    }
    upload.assert_called_once()
    assert upload.call_args.kwargs["file_limit"] == 1


def test_web_disabled_and_invalid_runtime_do_not_probe_dependencies(good_dependencies):
    loader, upload = good_dependencies
    portal._validate_mode(dict(PILOT, instructor_assignment_web_enabled=False), isolated=False)
    with pytest.raises(ValueError, match="forbids pilot-local"):
        portal._validate_mode(PILOT, isolated=True)
    loader.assert_not_called()
    upload.assert_not_called()


@pytest.mark.parametrize("module,package", [
    ("cryptography.fernet", "cryptography"),
    ("defusedxml.ElementTree", "defusedxml"),
    ("openpyxl.styles", "openpyxl"),
    ("openpyxl.utils.cell", "openpyxl"),
])
def test_incomplete_modules_cannot_pass_import_only_checks(good_dependencies, module, package):
    loader, _ = good_dependencies
    loader.side_effect = lambda name: SimpleNamespace() if name == module else Mock()
    with pytest.raises(portal.InstructorDependenciesUnavailable) as failure:
        portal._validate_mode(PILOT, isolated=False)
    assert failure.value.packages == (package,)


@pytest.mark.parametrize("missing", [True, False])
def test_preflight_uses_real_upload_adapter_and_rejects_unbounded_parser(monkeypatch, missing):
    monkeypatch.setattr(portal, "import_module", Mock(return_value=Mock()))
    # Simulate python-multipart with no support for max_header_count/max_header_size.
    legacy = SimpleNamespace(MultipartParser=lambda boundary, callbacks, max_size: None)
    parser_module = SimpleNamespace(parse_options_header=lambda _: (b"multipart/form-data", {b"boundary": b"probe"}))
    monkeypatch.setitem(sys.modules, "python_multipart", None if missing else legacy)
    monkeypatch.setitem(sys.modules, "python_multipart.multipart", parser_module)
    with pytest.raises(portal.InstructorDependenciesUnavailable) as failure:
        portal._validate_mode(PILOT, isolated=False)
    assert failure.value.packages == ("python-multipart",)


@pytest.mark.parametrize("auth", ["shared", "personal"])
def test_cli_reports_all_missing_packages_before_state_or_listeners(tmp_path, monkeypatch, capsys,
                                                                    good_dependencies, auth):
    loader, upload = good_dependencies
    loader.side_effect = ModuleNotFoundError("private-path secret api_token")
    upload.side_effect = instructor_upload.InstructorUploadUnavailable("sensitive-header")
    config = tmp_path / "portal.csv"
    config.write_text(
        "key,value\ncourse_key,synthetic\ndata_root,private-state\nlisten,127.0.0.1\n"
        "port,18080\npublic_base_url,http://127.0.0.1:18080\n"
        "web_port,18081\nweb_public_base_url,http://127.0.0.1:18081\n"
        f"instructor_assignment_web_enabled,true\ninstructor_auth_mode,{auth}\n", encoding="utf-8")
    monkeypatch.setattr(portal, "create_server", lambda *a, **kw: pytest.fail("unexpected listener"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("unexpected external command"))
    assert portal.main(["--config", str(config)]) == 1
    captured = capsys.readouterr()
    assert not captured.err
    result = json.loads(captured.out)
    assert result["ok"] is False and result["error"] == "instructor_dependencies_unavailable"
    assert result["packages"] == ["cryptography", "defusedxml", "openpyxl", "python-multipart"]
    assert "python -m pip install -e ." in result["message"]
    assert "python -m pip check" in result["message"]
    assert "가상환경" in result["message"]
    for value in ("private-path", "secret", "api_token", "sensitive-header", str(tmp_path)):
        assert value not in captured.out
    assert not (tmp_path / "private-state").exists()


@pytest.mark.parametrize("failure", ["missing", "h11", "uvicorn", "protocol"])
def test_selected_asgi_verifies_runtime_before_touching_storage(failure, tmp_path, monkeypatch, capsys):
    from importlib.metadata import PackageNotFoundError
    def chosen_version(package):
        if failure == "missing":
            raise PackageNotFoundError("private-machine-path")
        if failure == package:
            return "0.0.0"
        return {"uvicorn": "0.54.0", "h11": "0.16.0"}[package]
    monkeypatch.setattr(portal, "version", chosen_version)
    monkeypatch.setattr(portal, "import_module", Mock(side_effect=ImportError("private-module-path")))
    config = tmp_path / "portal.csv"
    config.write_text(
        "key,value\ncourse_key,class01\ndata_root,state\nlisten,127.0.0.1\n"
        "port,18080\npublic_base_url,https://api.example.edu\nweb_port,18081\n"
        "web_public_base_url,https://web.example.edu\nhttp_server,uvicorn-asgi\ngrading_runtime,docker\n")
    assert portal.main(["--config", str(config), "--isolated"]) == 1
    out = capsys.readouterr()
    report = json.loads(out.out)
    assert report["error"] == "http_dependencies_unavailable" and ".[server]" in report["message"]
    assert "private-" not in out.out and not out.err and not (tmp_path / "state").exists()


def test_shutdown_budget_is_shared_between_worker_pools(monkeypatch):
    clock = [0]
    monkeypatch.setattr(portal, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    events = []
    def work(name):
        def stop(timeout):
            events.append((name, timeout))
            clock[0] += timeout
            return timeout > 0 and clock[0] >= 30
        return SimpleNamespace(stop=stop)
    portal._drain_workers([work("submissions"), work("validation")], [SimpleNamespace(close=lambda: events.append("closed"))])
    assert events == [("submissions", 0), ("validation", 0), ("submissions", 30), ("validation", 0), "closed", ("validation", 5)]
