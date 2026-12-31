"""Real local portal for the clock comparison; synthetic systemd responses only."""
from types import SimpleNamespace

import pytest

from autograde.platform_portal import CoursePortal
from scripts import check_maintenance_clock as clock
from scripts.check_nextjs_pilot import serving


def test_announcement_agrees_with_live_portal_file_and_detects_drift(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("AUTOGRADE_MAINTENANCE_UTC", raising=False)
    (tmp_path / "maintenance-utc.txt").write_text("18:00\n")
    site = CoursePortal({}, b"", "https://class.example", "https://api.example", config_source=tmp_path/"pilot.csv")
    with serving(site, "https://class.example") as server:
        port = str(server.server_port)
        assert clock.main(["--at", "18:00", "--port", port]) == 0
        assert "한국 시간 03:00" in capsys.readouterr().out
        assert clock.main(["--at", "03:00", "--port", port]) == 1
        assert "공지 시각" in capsys.readouterr().err


@pytest.mark.parametrize("args", [["--at","24:30"],["--at","10:30","--port","65536"],["--at","3:00"]])
def test_refuse_invalid_input(args):
    with pytest.raises(SystemExit) as exc:
        clock.main(args)
    assert exc.value.code == 2


@pytest.mark.parametrize("change", [
    None, ("18:00", "09:00"), ("*-*-*", "Mon"), ("enabled", "disabled"),
    ("active", "inactive"), ("Reload=no", "Reload=yes"), ("Paths=", "Paths=/tmp/override.conf"),
    (" UTC", ""), ("_elapse=Mon", "_elapse=Mon ; OnCalendar=10:00"),
])
def test_only_matched_single_daily_active_timer(monkeypatch, change):
    pwd = pytest.importorskip("pwd")
    monkeypatch.setattr(clock.sys, "platform", "linux")
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="teacher"))
    text = """Id=autograde-vault@teacher.timer
UnitFileState=enabled
ActiveState=active
NeedDaemonReload=no
DropInPaths=
TimersCalendar={ OnCalendar=*-*-* 18:00:00 UTC ; next_elapse=Mon 2027-01-04 18:00:00 UTC }
"""

    def fake(command, **options):
        assert command[:2] == ["/usr/bin/systemctl", "show"]
        assert "autograde-vault@teacher.timer" in command
        assert not options.get("shell")
        return SimpleNamespace(stdout=text if not change else text.replace(*change))

    monkeypatch.setattr(clock.subprocess, "run", fake)
    if change:
        with pytest.raises(clock.Mismatch):
            clock.check_timer("18:00")
    else:
        clock.check_timer("18:00")
