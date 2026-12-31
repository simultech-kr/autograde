"""No real system manager is touched. The Linux guest repeats the happy path."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("pwd", reason="Ubuntu vault system service")
from scripts.portal_installer import vault_units as u


ACCOUNT = "ubuntu"
UNIT = "autograde-portal@ubuntu.service"
JOB = "autograde-vault@ubuntu.service"
ID = "f111" * 8


def test_timer_daily_utc_never_persistent_or_privileged():
    for at in ("00:00", "23:59", "17:23"):
        body = u.render("timer", at)
        assert body.endswith("\n") and body.count("OnCalendar=") == 1
        assert f"OnCalendar=*-*-* {at}:00 UTC\n" in body and "Persistent=false\n" in body
        assert "Unit=autograde-vault@%i.service\n" in body
        assert "Exec" not in body and "OnBoot" not in body


@pytest.mark.parametrize("at", [None, "25:00", "12:60", "", "09:30:00", "9:00", "12:3", "０１:０２",
                                "08:00\n", "09:59; reboot", "12:00\n[Service]\nExecStart=/sbin/poweroff"])
def test_only_closed_calendar_inputs(at):
    with pytest.raises(ValueError):
        u.render("timer", at)
    for name in ("suspend", "service", "timer@"):
        with pytest.raises(ValueError):
            u.render(name, "12:00")


def test_only_lifecycle_helpers_get_privilege_without_portal_job_dependency():
    body = u.render("service")
    runner = f"{u.PYTHON} -ISB {u.TOOL} "
    assert body.endswith("\n") and "autograde-portal" not in body
    assert "User=%i\n" in body and "UMask=0077\n" in body and "Restart=" not in body
    assert [line for line in body.splitlines() if line.startswith("Exec")] == [
        "ExecStartPre=" + runner + "preflight",
        "ExecStartPre=+" + runner + "suspend %i",
        "ExecStart=" + runner + "save",
        "ExecStopPost=+" + runner + "resume %i",
        "ExecStopPost=" + runner + "health",
    ]


def test_exact_portal_and_boot_pins():
    from scripts.build_publication_operations import tools
    files = tools(release="f199b2ad85c3")
    assert sha256(files["portal_boot.py"]).hexdigest() == u.BOOT_PIN
    assert sha256(files["autograde-portal@.service"]).hexdigest() == u.PORTAL_PIN


@pytest.mark.parametrize("change", ["none", "id", "owner", "fragment", "dropin", "reload", "duplicate", "template"])
def test_manager_validates_selected_fragment_and_expanded_account(tmp_path, monkeypatch, change):
    monkeypatch.setattr(u, "UNITS", tmp_path)
    monkeypatch.setattr(u, "_trusted", lambda path: path.lstat())
    fragment = tmp_path / "autograde-vault@.service"
    fragment.write_bytes(u.render("service").encode() + (b"\n" if change == "template" else b""))
    values = dict(Id=UNIT if change == "id" else JOB, FragmentPath="other" if change == "fragment" else str(fragment),
                  User="root" if change == "owner" else ACCOUNT, NeedDaemonReload="yes" if change == "reload" else "no",
                  DropInPaths="injection.conf" if change == "dropin" else "", ControlPID="321", InvocationID=ID)

    def show(command, target, property_names):
        assert command == "show" and target == JOB
        assert property_names == "--property=" + ",".join(values)
        return "\n".join(f"{k}={v}" for k, v in values.items()) + ("\nUser=ubuntu" if change == "duplicate" else "")

    monkeypatch.setattr(u, "_system", show)
    if change == "none":
        assert u._check_unit("vault", ACCOUNT, "ControlPID,InvocationID") == values
    else:
        with pytest.raises(RuntimeError):
            u._check_unit("vault", ACCOUNT, "ControlPID,InvocationID")


@pytest.fixture
def manager(tmp_path, monkeypatch):
    marker = tmp_path / "autograde-vault-ubuntu.resume"
    state = SimpleNamespace(marker=marker, running=True, id=ID, calls=[], system="degraded",
                            enabled=True, ignore=False, status=0)
    monkeypatch.setattr(u, "RUN", tmp_path)
    monkeypatch.setattr(u, "_context", lambda *args: (state.id + "\n").encode())
    monkeypatch.setattr(u, "_trusted", lambda path: path.lstat())
    monkeypatch.setattr(u, "_check_unit", lambda *args: dict(
        UnitFileState="enabled" if state.enabled else "disabled",
        ActiveState="active" if state.running else "inactive",
        SubState="running" if state.running else "dead", MainPID="444" if state.running else "0"))

    def run(command, **kwargs):
        assert command[:4] == ["/usr/bin/systemctl", "--system", "--no-ask-password", "--no-pager"]
        assert kwargs["cwd"] == "/" and "HOME" not in kwargs["env"] and not kwargs.get("shell")
        if command[4:] == ["is-system-running"]:
            return SimpleNamespace(stdout=state.system, returncode=int(state.system != "running"))
        assert command[4:] in (["--job-mode=fail", "stop", UNIT], ["--job-mode=fail", "start", UNIT])
        assert marker.read_text() == state.id + "\n" and marker.stat().st_mode & 0o777 == 0o600
        state.calls.append(command[5])
        if not state.ignore:
            state.running = command[5] == "start"
        return SimpleNamespace(returncode=state.status, stdout="")
    monkeypatch.setattr(u.subprocess, "run", run)
    return state


def test_suspended_only_for_this_invocation_then_idempotent_resume(manager):
    u.control("suspend", ACCOUNT)
    assert manager.calls == ["stop"] and not manager.running and manager.marker.exists()
    u.control("resume", ACCOUNT)
    u.control("resume", ACCOUNT)
    assert manager.calls == ["stop", "start"] and manager.running and not manager.marker.exists()


def test_preflight_failure_and_initially_stopped_portal_cannot_start_it(manager):
    manager.running = False
    u.control("resume", ACCOUNT)
    with pytest.raises(RuntimeError):
        u.control("suspend", ACCOUNT)
    u.control("resume", ACCOUNT)
    assert not manager.running and not manager.calls and not manager.marker.exists()


def test_manual_start_after_suspension_never_restarts_active_service(manager):
    u.control("suspend", ACCOUNT)
    manager.running = True
    u.control("resume", ACCOUNT)
    assert manager.calls == ["stop"] and not manager.marker.exists()


@pytest.mark.parametrize("issue", ["stale", "public", "disabled", "shutdown", "not-ready", "failed-job"])
def test_denied_or_incomplete_resume_keeps_receipt(manager, issue):
    u.control("suspend", ACCOUNT)
    if issue == "stale":
        manager.id = "e" * 32
    elif issue == "public":
        manager.marker.chmod(0o644)
    elif issue == "disabled":
        manager.enabled = False
    elif issue == "shutdown":
        manager.system = "stopping"
    elif issue == "not-ready":
        manager.ignore = True
    else:
        manager.status = 1
    with pytest.raises(RuntimeError):
        u.control("resume", ACCOUNT)
    assert manager.marker.exists()
    assert manager.calls == (["stop", "start"] if issue in ("not-ready", "failed-job") else ["stop"])


def test_incomplete_stop_blocks_save_and_preserves_restart_right(manager):
    manager.ignore = True
    with pytest.raises(RuntimeError):
        u.control("suspend", ACCOUNT)
    assert manager.marker.exists()
    u.control("resume", ACCOUNT)
    assert not manager.marker.exists() and manager.calls == ["stop"]


def test_stale_receipt_never_overwritten(manager):
    manager.marker.write_text("earlier")
    with pytest.raises(RuntimeError):
        u.control("suspend", ACCOUNT)
    assert manager.marker.read_text() == "earlier" and not manager.calls


@pytest.mark.parametrize("invalid", ["uid", "parent", "argv", "pid", "invocation", "group", "name", "root",
                                     "wrong-action", "any-service", "no-invocation", "missing-file"])
def test_control_denies_untrusted_context(monkeypatch, invalid):
    account = {"name": "ubuntu@a", "root": "root", "any-service": "../"}.get(invalid, ACCOUNT)
    monkeypatch.setattr(u, "sys", SimpleNamespace(
        platform="linux", flags=SimpleNamespace(isolated=1, no_site=1), dont_write_bytecode=True,
        orig_argv=[u.PYTHON, "-ISB", "/home/ubuntu/" if invalid == "argv" else str(u.TOOL), "suspend", account]))
    monkeypatch.setattr(u, "os", SimpleNamespace(
        getuid=lambda: 1000 if invalid == "uid" else 0, geteuid=lambda: 0,
        getppid=lambda: 1 if invalid != "parent" else 123, getpid=lambda: 321,
        environ={} if invalid == "no-invocation" else {"INVOCATION_ID": ID}))
    monkeypatch.setattr(u.pwd, "getpwnam", lambda name: SimpleNamespace(pw_name=name, pw_uid=0 if name == "root" else 1000))
    monkeypatch.setattr(Path, "read_text", lambda self: "0::/system.slice/" + (UNIT if invalid == "group" else JOB))
    monkeypatch.setattr(u, "_check_unit", lambda *args: {
        "InvocationID": "a"*32 if invalid == "invocation" else ID, "ControlPID": "1" if invalid == "pid" else "321"})

    def trusted(*args, **kwargs):
        if invalid == "missing-file":
            raise FileNotFoundError
    monkeypatch.setattr(u, "_trusted", trusted)
    monkeypatch.setattr(u, "_portal", lambda *args: pytest.fail("Do not act on a rejected caller"))
    with pytest.raises(RuntimeError):
        u.control("restart" if invalid == "wrong-action" else "suspend", account)


def test_real_mode_refuses_direct_shell_and_untrusted_file(tmp_path):
    with pytest.raises(RuntimeError):
        u.control("suspend", ACCOUNT)
    path = tmp_path / "private"
    path.write_text("")
    path.chmod(0o666)
    with pytest.raises(RuntimeError):
        u._trusted(path)
