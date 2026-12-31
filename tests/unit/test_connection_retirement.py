"""Tiny stand-ins for the ARM64 host's final disk cleanup after a partial shutdown."""
from hashlib import sha256
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Uses POSIX disk identities", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_ubuntu_connection_update as host
finally:
    sys.path[:] = saved


@pytest.fixture
def plan(tmp_path, monkeypatch):
    out = tmp_path.resolve() / "pair"
    out.mkdir(mode=0o700)
    base = out / "prep/base"
    disk = base / "autograde-classroom.aB2dE3"
    disk.mkdir(parents=True)
    for item in host.vm.plan.BASE_FILES:
        p = base / item
        p.parent.mkdir(exist_ok=True)
        p.write_text(str(disk) if item == "path" else "builder")
    for name in host.vm.arm.run.ASSETS:
        (disk / name).write_bytes(b"tiny")
    raw = host.base_record(out / "prep", host.vm.plan.inventory(out / "prep"))
    (out / "blank.json").write_bytes(raw)
    for edition in host.EDITIONS:
        (out / edition).mkdir()
    media = tmp_path.resolve() / "media"
    media.mkdir()
    monkeypatch.setattr(host, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(host.os, "uname", lambda: SimpleNamespace(machine="arm64"))
    monkeypatch.setattr(host, "pair", lambda *args: {k: (k, k, (16 << 30) + 90) for k in host.EDITIONS})
    monkeypatch.setattr(host, "execute", lambda *args: pytest.fail("cannot relaunch guest"))
    summary = host.summary
    expected = summary(host.pair(media, out), (16 << 30) + 16)
    monkeypatch.setattr(host, "summary", lambda results, size: summary(results, size | (16 << 30)))
    (out / "finishing.json").write_bytes(host.vm.encode(expected))
    return out, disk, lambda: host.run(media, out, resume=sha256(raw).hexdigest())


@pytest.mark.parametrize("interruption", range(5))
def test_resume_retiring_remaining_inputs_only(plan, interruption):
    out, disk, finish = plan
    for name in host.vm.arm.run.ASSETS[:interruption]:
        (disk / name).unlink()
    original = (out / "finishing.json").read_bytes()
    result = finish()
    assert not result["reused"] and result["disks_removed"]
    assert not list(disk.iterdir()) and not (out / "finishing.json").exists()
    assert (out / "result.json").read_bytes() == original
    assert finish()["reused"]
    assert (out / "prep/base/classroom_vm/boot.swift").read_text() == "builder"


@pytest.mark.parametrize("bad", ["unexpected", "order", "replaced", "link", "marker", "base", "open"])
def test_foreign_or_busy_content_preserved(plan, bad, monkeypatch):
    out, disk, finish = plan
    root = disk / "root.img"
    if bad == "order":
        (disk / "initrd").unlink()
    elif bad == "replaced":
        root.rename(out.parent / "old")
        root.write_bytes(b"tiny")
    elif bad == "unexpected":
        (disk / "keep").touch()
    elif bad == "link":
        os.link(root, out.parent / "second")
    elif bad == "marker":
        (out / "finishing.json").write_bytes(b"{}")
    elif bad == "base":
        (out / "prep/base/classroom_vm/boot.swift").write_bytes(b"change")
    else:
        def idle(p):
            if p == root:
                raise host.stable_run.verified_builds.StillOpen("busy")
        monkeypatch.setattr(host.stable_run.verified_builds, "idle", idle)
    before = set(disk.iterdir())
    with pytest.raises((ValueError, host.stable_run.verified_builds.StillOpen)):
        finish()
    assert before == set(disk.iterdir()) and (out / "finishing.json").exists()
    assert not (out / "result.json").exists()
