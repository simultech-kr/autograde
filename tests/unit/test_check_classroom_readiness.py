"""Check the operator diagnostic against nominal and misleading installed CLI results."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_classroom_readiness as tool
finally:
    sys.path.pop(0)


PRIVATE = "https://private.invalid/private-student-ID"
LABELS = ("internal", "https", "public", "python")


def rows(report):
    assert report["schema"] == "autograde.classroom-readiness.v1"
    assert report["production_approved"] is False
    assert all(set(row) == {"area", "key", "state", "code", "label", "action"} for row in report["checks"])
    assert len(report["checks"]) == 22
    assert [(r["area"], r["key"]) for r in report["checks"]] == [
        (area, key) for area in LABELS for key in tool.LABELS[area]]
    assert PRIVATE not in json.dumps(report)
    return {(r["area"], r["key"]): r for r in report["checks"]}


@pytest.fixture
def replies(monkeypatch):
    probes = dict.fromkeys(tool.ROUTES, True)
    public = {k: dict(code="ok", state="ok", http_status=200, tls_not_after=int(time.time()) + 30 * 86400)
              for k in ("public_next", "public_web", "public_api", "ide_api")}
    data = {
        "status": dict(running=True, http_server="uvicorn-asgi", processes={"portal": 2311, "web": 2312}),
        "check": dict(internal=probes.copy(), https=probes.copy(), production_ready=False),
        "public-check": dict(schema="autograde-public-check-v1", state="ok", renewal_window_days=14, checks=public),
        "python-check": dict(code="ok", solution_score=100, negative_score=0, tests_per_answer=5),
    }
    calls = []
    failed = set()

    def invoke(root, command, timeout):
        calls.append(command)
        assert 1 <= timeout <= 180
        ok = command not in failed
        return (0 if ok else 2), json.dumps(dict(ok=ok, result=dict(data[command], summary=PRIVATE))).encode()

    monkeypatch.setattr(tool, "_invoke", invoke)
    monkeypatch.setattr(tool, "_installation", lambda root: None)
    return data, calls, failed


@pytest.mark.parametrize("python", [False, True])
def test_report_is_limited_to_requested_scope_and_never_approves_production(replies, tmp_path, capsys, python):
    _, calls, _ = replies
    report = tmp_path.resolve() / "교수 점검.json"
    flags = ["--root", str(tmp_path.resolve() / "trusted"), "--report", str(report)]
    assert tool.main(flags + (["--python-check"] if python else [])) == 0
    assert calls == ["status", "check", "public-check"] + (["python-check"] if python else []) + ["status"]
    payload = json.loads(report.read_bytes())
    assert payload["ok"] and payload["python_requested"] is python
    check = rows(payload)["python", "grading"]
    assert check["state"] == ("ok" if python else "skipped")
    assert "100점" in check["label"] if python else check["code"] == "not_requested"
    if os.name == "posix":
        assert not report.stat().st_mode & 0o077
    assert PRIVATE not in str(capsys.readouterr())


def test_https_only_css_loss_blocks_green_health_endpoints(replies):
    data, _, failed = replies
    failed.add("check")
    for role in ("student_portal", "instructor_portal"):
        data["check"]["https"][role] = False
    data["check"]["portal_asset_errors"] = {"https": {"student_portal": "css_http_404",
                                                     "instructor_portal": "js_content_type"}}
    data["check"]["api_route_guidance"] = PRIVATE
    report = tool.inspect(Path("/"))
    assert not report["ok"]
    result = rows(report)
    assert result["internal", "student_portal"]["state"] == "ok"
    assert result["public", "public_next"]["state"] == "ok"
    assert result["https", "student_portal"]["code"] == "proxy_asset"
    assert "CSS HTTP 404" in result["https", "student_portal"]["label"]
    assert "JS" in result["https", "instructor_portal"]["label"]


@pytest.mark.parametrize("internal,expected", [(True, "proxy_api_route"), (False, "internal_first")])
def test_misrouted_ide_explains_first_fault_despite_green_readyz(replies, internal, expected):
    data, _, failed = replies
    failed.add("check")
    data["check"]["https"]["api_route"] = False
    data["check"]["internal"]["api_route"] = internal
    result = rows(tool.inspect(Path("/")))
    assert result["https", "api"]["code"] == "ok"
    assert result["https", "api_route"]["code"] == expected


def test_expiring_tls_warns_across_successful_route_checks(replies, tmp_path, capsys):
    data, _, failed = replies
    failed.add("public-check")
    public = data["public-check"]
    public["state"] = "warning"
    public["checks"]["public_api"]["tls_not_after"] = int(time.time()) + 7200
    report = tmp_path.resolve() / "short.json"
    assert tool.main(["--root", "/server", "--report", str(report)]) == 2
    result = rows(json.loads(report.read_bytes()))
    assert result["public", "certificate"]["state"] == "warning"
    assert result["public", "public_web"]["state"] == "ok"
    assert "14일" in capsys.readouterr().out


@pytest.mark.parametrize("code", ["tls_expired", "connection_refused", "invalid_response", "timeout", "dns_error"])
def test_network_diagnosis_never_passes_on_unavailable_routes(replies, code):
    data, _, failed = replies
    failed.add("public-check")
    public = data["public-check"]
    public["state"] = "error"
    public["checks"]["public_web"] = dict(state="error", code=code, http_status=None)
    report = tool.inspect(Path("/"))
    assert not report["ok"]
    result = rows(report)
    assert result["public", "public_web"]["code"] == code
    assert result["public", "certificate"]["code"] == "certificate_unknown"


@pytest.mark.parametrize("stage,mutate", [
    ("check", lambda d: d["internal"].pop("student_bootstrap")),
    ("check", lambda d: d["https"].update(web=1)),
    ("check", lambda d: d.update(production_ready=True)),
    ("check", lambda d: d.update(portal_asset_errors={"internal": {"instructor_portal": PRIVATE}})),
    ("check", lambda d: d["internal"].update(next=False)),
    ("public-check", lambda d: d["checks"]["public_web"].update(code=PRIVATE)),
    ("public-check", lambda d: d["checks"]["public_api"].pop("tls_not_after")),
    ("public-check", lambda d: d["checks"]["ide_api"].update(http_status=302)),
    ("python-check", lambda d: d.update(tests_per_answer=4)),
    ("python-check", lambda d: d.update(negative_score=False)),
    ("python-check", lambda d: d.update(solution_score=0)),
])
def test_reject_incomplete_or_inconsistent_results(replies, stage, mutate):
    data, _, _ = replies
    mutate(data[stage])
    report = tool.inspect(Path("/"), python_check=True)
    assert not report["ok"]
    result = rows(report)
    assert any(r["code"] == "invalid_report" for r in result.values())


@pytest.mark.parametrize("code", ["runner_image_missing", "python_score_mismatch", "permission_denied"])
def test_python_failure_does_not_erase_network_results(replies, code):
    data, _, failed = replies
    failed.add("python-check")
    data["python-check"] = dict(code=code, action=PRIVATE)
    report = tool.inspect(Path("/"), python_check=True)
    result = rows(report)
    assert not report["ok"]
    assert result["python", "grading"]["code"] == code
    assert result["https", "web"]["code"] == "ok"


@pytest.mark.parametrize("error", [(0, b'{"ok":false,"ok":true}'), (0, b'[]'), (2, b'{"ok":true}'),
                                   (1, PRIVATE.encode()), (0, b'{"ok":NaN}'), TimeoutError(PRIVATE),
                                   subprocess.TimeoutExpired(PRIVATE, 1), OSError(PRIVATE)])
def test_inaccessible_commands_never_echo_private_text(replies, error, monkeypatch, capsys):
    original = tool._invoke

    def invoke(*args):
        if args[1] == "status":
            return original(*args)
        if isinstance(error, Exception):
            raise error
        return error

    monkeypatch.setattr(tool, "_invoke", invoke)
    assert tool.main(["--root", "/server"]) == 2
    captured = capsys.readouterr()
    assert "확인 필요" in captured.out and PRIVATE not in str(captured)


@pytest.mark.parametrize("bad,code", [
    ({"running": False}, "server_stopped"),
    ({"running": True, "control_unavailable": True}, "control_unavailable"),
    ({"running": True, "stopping": True}, "control_unavailable"),
    ({"running": True, "http_server": "uvicorn-asgi", "processes": {}}, "control_unavailable"),
    ({"running": True, "http_server": "uvicorn-asgi", "processes": {"portal": True, "web": 42}}, "control_unavailable"),
    ({"running": True, "http_server": "uvicorn-asgi", "processes": {"portal": 42, "web": 42}}, "control_unavailable"),
])
def test_stopped_or_unavailable_control_cannot_probe_a_different_installation(replies, bad, code):
    data, calls, _ = replies
    data["status"] = bad
    report = tool.inspect(Path("/"), python_check=True)
    assert not report["ok"] and calls == ["status"]
    assert all(row["code"] == code for row in rows(report).values())


def test_restarted_process_invalidates_green_report(replies, monkeypatch):
    data, calls, _ = replies
    original = tool._invoke

    def restart(*args):
        if args[1] == "public-check":
            data["status"]["processes"]["web"] = 2988
        return original(*args)

    monkeypatch.setattr(tool, "_invoke", restart)
    report = tool.inspect(Path("/"))
    assert not report["ok"] and calls[-1] == "status"
    assert rows(report)["public", "public_api"]["code"] == "server_changed"


def test_unknown_arguments_and_preexisting_reports_fail_without_execution(replies, tmp_path, capsys):
    root = tmp_path.resolve()
    _, calls, _ = replies
    file = root / "existing.json"
    file.write_text("prior")
    assert tool.main(["--root", "/server", "--private", PRIVATE]) == 1
    for target in [file, root / "wrong.md", Path("relative.json"), root / "server/new.json"]:
        assert tool.main(["--root", str(root / "server"), "--report", str(target)]) == 1
    assert file.read_text() == "prior" and not calls
    assert PRIVATE not in str(capsys.readouterr())


@pytest.fixture
def fake_install(tmp_path, monkeypatch):
    if sys.platform not in {"darwin", "linux"} or sys.version_info[:2] != (3, 12) or os.geteuid() == 0:
        pytest.skip("operator CLI requires a Python 3.12 non-root installation owner")
    root = tmp_path.resolve() / "수업 서버"
    root.mkdir(mode=0o700)
    (root / "run").mkdir(mode=0o700)
    source = root / "source/scripts/deploy"
    source.mkdir(parents=True)
    venv = root / ".venv/bin"
    venv.mkdir(parents=True)
    (venv / "python").symlink_to(sys.executable)
    profile = dict(schema="autograde.deployment.v1", deployment="institution", install_dir=str(root),
                   platform="macos" if sys.platform == "darwin" else "ubuntu")
    (root / "deployment.json").write_text(json.dumps(profile))
    (root / "pilot.csv").write_text("key,value\n")
    manifest = {}
    for name in ("deployment_config", "supervisor", "deploy"):
        entry = source / f"{name}.py"
        entry.write_text("# controlled test\n")
        manifest[str(entry.relative_to(root / "source"))] = sha256(entry.read_bytes()).hexdigest()
    (root / "installation.json").write_text(json.dumps(dict(source_manifest=manifest, status="installed")))
    pin = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    monkeypatch.setattr(tool, "MANIFESTS", {pin})
    return root


@pytest.mark.parametrize("case", ["unsafe_root", "changed", "link", "external", "alias", "prior", "pending"])
def test_refuse_unreviewed_installation_before_invoking_commands(fake_install, monkeypatch, case):
    root = fake_install
    tool._installation(root)
    script = root / "source/scripts/deploy/deploy.py"
    if case == "unsafe_root":
        root.chmod(0o755)
    elif case == "changed":
        script.write_text("raise RuntimeError()")
    elif case == "link":
        os.link(script, root / "duplicate")
    elif case == "external":
        cfg = root / "pilot.csv"
        cfg.rename(root.parent / "other")
        cfg.symlink_to(root.parent / "other")
    elif case == "alias":
        alias = root.parent / "alias"
        alias.symlink_to(root, target_is_directory=True)
        root = alias
    elif case == "prior":
        monkeypatch.setattr(tool, "MANIFESTS", set())
    else:
        (root / "run/upgrade.json").touch()
    monkeypatch.setattr(tool, "_invoke", lambda *args: pytest.fail("unsafe installation executed"))
    assert tool.main(["--root", str(root)]) == 1


def test_installed_command_is_bounded_and_does_not_inherit_python_environment(fake_install, monkeypatch, capsys):
    root = fake_install
    script = root / "source/scripts/deploy/deploy.py"
    monkeypatch.setenv("PYTHONPATH", PRIVATE)
    monkeypatch.setenv("AUTOGRADE_PRIVATE_VALUE", PRIVATE)
    script.write_text("import os,sys,supervisor,deployment_config\n"
                      "assert sys.flags.no_site and sys.flags.ignore_environment and sys.dont_write_bytecode\n"
                      "assert sys.argv[1:] == ['check', '--profile', os.path.abspath('deployment.json')]\n"
                      "assert not any(n in os.environ for n in ['PYTHONPATH', 'AUTOGRADE_PRIVATE_VALUE'])\n"
                      "print('private', file=sys.stderr)\nprint('done')\n")
    assert tool._invoke(root, "check", 3) == (0, b"done\n")
    assert not capsys.readouterr().err
    script.write_text("print('X'*65537)")
    with pytest.raises(ValueError):
        tool._invoke(root, "check", 3)
    script.write_text("import time\ntime.sleep(3)")
    with pytest.raises(TimeoutError):
        tool._invoke(root, "check", .1)
