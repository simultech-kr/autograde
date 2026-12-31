import pytest

from autograde import grading_capacity as capacity


@pytest.fixture
def linux(tmp_path, monkeypatch):
    root = tmp_path / "cgroup"
    root.mkdir()
    monkeypatch.setattr(capacity.sys, "platform", "linux")
    monkeypatch.setattr(capacity, "_CGROUP", root)
    monkeypatch.setattr(capacity, "_MEMBERSHIP", tmp_path / "self-cgroup")
    monkeypatch.setattr(capacity.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(capacity.os, "sched_getaffinity", lambda pid: {1, 3, 5, 7}, raising=False)
    return root


def test_minimum_of_affinity_and_system_count(linux, monkeypatch):
    assert capacity.grading_cpu_limit() == 4
    monkeypatch.setattr(capacity.os, "cpu_count", lambda: 2)
    assert capacity.grading_cpu_limit() == 2


@pytest.mark.parametrize(("report", "expected"), [
    ("max 100000", 4), ("900000 100000", 4), ("270000 100000", 2), ("50000 100000", 1),
    ("0 100000", 4), ("123 0", 4), ("-10 100000", 4), ("123", 4), ("1 1 1", 4),
    ("1_0 5", 4), ("not a limit", 4), ("1 2" + " " * 200, 4),
])
def test_root_mount_with_or_without_membership(linux, report, expected):
    (linux / "cpu.max").write_text(report)
    assert capacity.grading_cpu_limit() == expected
    capacity._MEMBERSHIP.write_text("0::/\n")
    assert capacity.grading_cpu_limit() == expected


def test_nested_v2_limit_uses_ancestors_and_ignores_siblings(linux):
    group = linux / "service.slice" / "user:course"
    group.mkdir(parents=True)
    (linux / "other.slice").mkdir()
    (linux / "other.slice/cpu.max").write_text("1 2")
    capacity._MEMBERSHIP.write_text("0::/service.slice/user:course\n")
    (group.parent / "cpu.max").write_text("150000 50000\n")
    (group / "cpu.max").write_text("max 100000\n")
    assert capacity.grading_cpu_limit() == 3
    (group / "cpu.max").write_text("200000 100000")
    assert capacity.grading_cpu_limit() == 2
    (group / "cpu.max").write_bytes(b"\xff")
    assert capacity.grading_cpu_limit() == 3


@pytest.mark.parametrize("mount", ["cpu", "cpu,cpuacct", "cpuacct,cpu"])
def test_legacy_cpu_mount_respects_ancestor_quota_even_in_hybrid_mode(linux, mount):
    capacity._MEMBERSHIP.write_text("7:cpu,cpuacct:/jobs/class\n4:memory:/other\n0::/jobs/class")
    group = linux / mount / "jobs/class"
    group.mkdir(parents=True)
    (group / "cpu.cfs_quota_us").write_text("-1")
    (group / "cpu.cfs_period_us").write_text("100000")
    (group.parent / "cpu.cfs_quota_us").write_text("220000")
    (group.parent / "cpu.cfs_period_us").write_text("100000")
    assert capacity.grading_cpu_limit() == 2
    (group / "cpu.cfs_quota_us").write_text("80000")
    assert capacity.grading_cpu_limit() == 1


def test_report_cannot_select_a_path_outside_the_mount(linux):
    (linux.parent / "cpu.max").write_text("1 1")
    (linux / "cpu.max").write_text("300000 100000")
    capacity._MEMBERSHIP.write_text("0::/../\n0:://../\n0::relative\nnot a row")
    assert capacity.grading_cpu_limit() == 3


def test_no_usable_signal_preserves_caller_policy(linux, monkeypatch):
    def unavailable(*args):
        raise PermissionError()

    monkeypatch.setattr(capacity.os, "sched_getaffinity", unavailable)
    monkeypatch.setattr(capacity.os, "cpu_count", lambda: None)
    assert capacity.grading_cpu_limit() is None
    monkeypatch.delattr(capacity.os, "sched_getaffinity")
    monkeypatch.setattr(capacity.os, "cpu_count", unavailable)
    (linux / "cpu.max").write_text("320000 100000")
    assert capacity.grading_cpu_limit() == 3


@pytest.mark.parametrize("platform", ["darwin", "win32", "freebsd"])
def test_does_not_estimate_remote_vm_capacity_from_nonlinux_host(platform, monkeypatch):
    monkeypatch.setattr(capacity.sys, "platform", platform)
    monkeypatch.setattr(capacity.os, "cpu_count", lambda: pytest.fail("inspected other host"))
    monkeypatch.setattr(capacity, "_read", lambda *_: pytest.fail("read Linux controls"))
    assert capacity.grading_cpu_limit() is None
