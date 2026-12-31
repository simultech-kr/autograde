"""The portal publishes only an explicit, local daily UTC schedule."""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from autograde import maintenance
from autograde.platform_portal import CoursePortal


ENV = "AUTOGRADE_MAINTENANCE_UTC"
FILE = "maintenance-utc.txt"


@pytest.fixture(autouse=True)
def no_inherited_schedule(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)


@pytest.mark.parametrize("value", ["00:00", "04:30", "19:07", "23:59"])
def test_explicit_environment_takes_precedence(tmp_path, monkeypatch, value):
    (tmp_path / FILE).write_bytes(b"18:00\n")
    monkeypatch.setenv(ENV, value)
    assert maintenance.load_schedule(tmp_path / "pilot.csv") == value
    assert maintenance.daily_utc() == value


@pytest.mark.parametrize("value", [
    "", "7:00", "00:0", "24:00", "12:60", "17:00:00", " 12:34", "12:34 ", "12:34\n",
    "１２:３４", "12:3４", "12:34 UTC", "12:34\n17:10", "/home/operator/private",
])
def test_malformed_environment_hides_even_a_valid_file(tmp_path, monkeypatch, value):
    (tmp_path / FILE).write_bytes(b"18:00\n")
    monkeypatch.setenv(ENV, value)
    assert maintenance.load_schedule(tmp_path / "pilot.csv") is None


@pytest.mark.parametrize("ending", [b"", b"\n", b"\r\n"])
def test_settings_file_is_local_to_this_portal(tmp_path, ending):
    source = tmp_path / "pilot.csv"
    assert maintenance.load_schedule(source) is None
    (tmp_path / FILE).write_bytes(b"18:00" + ending)
    assert maintenance.load_schedule(source) == "18:00"
    assert maintenance.load_schedule(tmp_path / "other" / "pilot.csv") is None


@pytest.mark.parametrize("raw", [
    b"", b"1:00", b"24:00", b"12:60", b"12:00\r", b"00:00\n\n", b"12:00 ", b"\xff2:30",
    b"18:00\x00", b"18:00\n23:00", b"18:00" + b" " * 128,
])
def test_invalid_file_disables_notice(tmp_path, raw):
    (tmp_path / FILE).write_bytes(raw)
    assert maintenance.load_schedule(tmp_path / "pilot.csv") is None


def test_file_must_be_a_single_regular_file(tmp_path):
    source, path = tmp_path / "pilot.csv", tmp_path / FILE
    target = tmp_path / "private"
    target.write_bytes(b"12:34")
    path.symlink_to(target)
    assert maintenance.load_schedule(source) is None
    path.unlink()
    os.link(target, path)
    assert maintenance.load_schedule(source) is None
    path.unlink()
    path.mkdir()
    assert maintenance.load_schedule(source) is None


def test_file_unavailable_does_not_block_a_portal(tmp_path, monkeypatch):
    (tmp_path / FILE).write_bytes(b"19:55")

    def deny(*args):
        raise PermissionError("private installation")

    with monkeypatch.context() as patch:
        patch.setattr(maintenance.os, "open", deny)
        assert maintenance.load_schedule(tmp_path / "pilot.csv") is None


@pytest.mark.parametrize(("utc", "kst"), [("00:30", "09:30"), ("14:59", "23:59"), ("15:00", "00:00")])
def test_python_fallback_keeps_time_out_of_hash_authorized_script(utc, kst):
    from autograde.maintenance_view import planned_check
    from autograde.student_browser import SCRIPT_TAG

    with maintenance.for_request(None):
        assert not planned_check()
        assert '<script' not in CoursePortal._page("로그인", "").body
    with maintenance.for_request(utc):
        for instructor in (True, False):
            body = planned_check(instructor=instructor)
            assert f'매일 {kst} (한국 시간)' in body
            assert ('마감을 정할 때' in body) is instructor
            assert '<script' not in body
        page = CoursePortal._page("과제", "", navigation="<nav></nav>").body
        assert page.count(SCRIPT_TAG) == 1
        assert page.count('data-maintenance="student"') == 1
        assert 'data-maintenance="student"' not in CoursePortal._page("안내", "", audience="public").body


def test_renderer_and_endpoint_share_isolated_startup_snapshot(tmp_path, monkeypatch):
    def render(*args):
        return maintenance.daily_utc()

    def portal():
        return CoursePortal({}, b"", "https://course.example", "https://api.example",
                            instructor=SimpleNamespace(request=render), config_source=tmp_path / "pilot.csv")

    file = tmp_path / FILE
    file.write_bytes(b"02:00\n")
    first = portal()
    file.write_bytes(b"13:50\n")
    second = portal()
    file.unlink()
    disabled = portal()
    monkeypatch.setenv(ENV, "22:01")
    for site, expected in [(first, "02:00"), (second, "13:50"), (disabled, None), (first, "02:00")]:
        assert site.portal_request("GET", maintenance.PATH, {}, {}).body["daily_utc"] == expected
        assert maintenance.daily_utc() == "22:01"
    assert first.portal_request("GET", "/instructor", {}, {}) == "02:00"
    assert second.portal_request("GET", "/instructor", {}, {}) == "13:50"
    assert maintenance.daily_utc() == "22:01"
