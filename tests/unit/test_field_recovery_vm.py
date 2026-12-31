"""Small disk fixtures only. No service, hypervisor, or production directory is opened."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest

if os.name != "posix":
    pytest.skip("The Apple VZ runner requires POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import field_recovery as host
finally:
    sys.path[:] = original

system = host.system
build = host.build


def test_only_observer_modules_and_no_server_or_engine_binaries():
    body = build.program()
    assert sha256(body).hexdigest() == host.PAYLOAD[build.TOOL]
    assert body == build.program() and len(body) < 65536
    with ZipFile(BytesIO(body)) as archive:
        assert set(n for n in archive.namelist() if not n.endswith("__init__.py")) == {
            "__main__.py", *("scripts/" + n + ".py" for n in build.MODULES)}
        page = archive.read("scripts/portal_setup/queue_page.py")
        assert build.VERSION.encode() in page and b"R10.49.62" not in page
    sources = host.sources()
    assert sources[build.TOOL] == body
    assert b"/opt/field_recovery_guest.py" in sources["engine-unit83.service"]
    assert b"PAYLOAD = None" not in sources["field_recovery_guest.py"]


def test_release_checked_exclusively(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    guide = tmp_path / "guide"
    guide.write_text("ok")
    monkeypatch.setattr(build, "GUIDE", guide)
    result = build.publish(tmp_path, check=False)
    assert not result["production_approved"] and result == build.publish(tmp_path, check=True)
    with pytest.raises(FileExistsError):
        build.publish(tmp_path, check=False)
    tool = tmp_path / build.NAME / build.TOOL
    tool.write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        build.publish(tmp_path, check=True)
    assert tool.read_bytes() == b"unreviewed"


def recording(home, work, change=""):
    payload = host.expected()
    if change == "result":
        payload["systemd"] += 1
    if change == "extra":
        payload["student"] = "placeholder"
    if change == "signals":
        payload["signals"].remove("killed")
    data = system.compact(payload)
    disk = (system.HEADER.ljust(512, b"\0") + data).ljust(system.SIZE, b"\0")
    (work / "report.raw").write_bytes(disk if change != "pad" else disk[:-1] + b"1")
    labels = list(payload["signals"]) + ["receipt " + sha256(data).hexdigest()]
    if change == "skipped":
        labels.pop(3)
    if change == "replay":
        labels.insert(1, labels[0])
    if change == "receipt":
        labels[-1] += "0"
    with (home / "guest.log").open("w") as log:
        print("private message", file=log)
        for label in labels:
            print("[FIELD]", label, file=log)
        print("VZ OK\nSTOP" if change != "shutdown" else "HALT", file=log)


@pytest.mark.parametrize("change", ("result", "extra", "signals", "pad", "skipped", "replay", "receipt", "shutdown"))
def test_evidence_requires_both_complete_channels(tmp_path, change):
    recording(tmp_path, tmp_path, change)
    with pytest.raises(ValueError):
        host.collect(tmp_path / "report.raw", tmp_path / "guest.log", tmp_path / "reports")
    assert not (tmp_path / "reports").exists() and (tmp_path / "report.raw").exists()


@pytest.mark.parametrize("change", ("", "busy", "replaced", "new-report", "identity", "result", "input", "verified"))
def test_only_verified_idle_files_from_this_run_are_retired(tmp_path, monkeypatch, change):
    home = tmp_path.resolve()
    work = home / "bootset/autograde-classroom.Abc9D0"
    work.mkdir(parents=True, mode=0o700)
    recording(home, work)
    names = [*system.arm.run.ASSETS, "input.tar"]
    for name in names + ["keep"]:
        (work / name).write_bytes(b"fixture")
    fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        state = dict(folder=work.name, ino=work.stat().st_ino, sources=system.digests(host.sources()),
                     transport=system.arm._image_identity(fd, "report.raw")[:3],
                     staged={n: system.arm._image_identity(fd, n) for n in names})
    finally:
        os.close(fd)
    (home / "identity.json").write_text(json.dumps(state) if change != "identity" else "{}")
    monkeypatch.setattr(system.time, "sleep", lambda _: None)
    monkeypatch.setattr(system.verified_builds, "_open_names",
                        lambda path: {b"/root.img"} if change == "busy" else set())

    def review(*args):
        if change == "input":
            raise ValueError
        if change == "verified":
            (home / "reports/host.json").write_text("{}")
        if change == "result":
            (work / "report.raw").write_bytes(b"changed")

    monkeypatch.setattr(system, "stage", review)
    if change in ("replaced", "new-report"):
        name = "root.img" if change == "replaced" else "report.raw"
        (work / name).rename(work / "original")
        (work / name).write_bytes((work / "original").read_bytes())

    def finish():
        system.finish(home, home, home, state, scenario=host)

    files = [work / n for n in names + ["report.raw"]]
    if change:
        with pytest.raises((ValueError, system.verified_builds.StillOpen)):
            finish()
        assert all(f.exists() for f in files)
        assert not (home / "cleanup.json").exists()
    else:
        finish()
        assert not any(f.exists() for f in files)
        assert json.loads((home / "cleanup.json").read_text())["temporary_file_bytes"] == (
            len(names) * len(b"fixture") + system.SIZE)
        assert host.verify(home / "reports")["passed"]
        assert b"private message" not in (home / "reports/host.json").read_bytes()
    assert (work / "keep").read_bytes() == b"fixture"
