"""Black-box tests of the actual handout. Only consume a private synthetic order."""
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory


def stamp(root):
    return {p.relative_to(root): (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            for p in root.rglob("*") if (s := p.lstat())}


def invoke(folder, argv, *, fail=False, env=None, timeout=120, json_flag=True):
    result = subprocess.run([sys.executable, "-ISB", *argv, *(["--json"] if json_flag else [])], cwd=folder, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    assert not result.stderr and 0 < len(result.stdout) < 16384 and os.fsencode(folder) not in result.stdout
    row = json.loads(result.stdout)
    assert result.returncode == int(fail) and row["ok"] is (not fail) and row["production_approved"] is False
    return row


@contextmanager
def change(path):
    """Alter and put back one byte of the disposable order or trial fixture only."""
    with path.open("r+b") as stream:
        byte = stream.read(1)
        assert byte
        try:
            stream.seek(0)
            stream.write(bytes([byte[0] ^ 1]))
            stream.flush()
            yield
        finally:
            stream.seek(0)
            stream.write(byte)
            stream.flush()


def exercise(desk, delivery, pin, edition, dest):
    assert __debug__ and edition in ("standard", "google") and not os.path.lexists(dest)
    mode = edition + "-amd64"
    names = {("Autograde-" + name + "-7b9bba1fb0d4-" + mode + ".zip"): stage
             for name, stage in (("Classroom", "server"), ("Web-Tools", "web"))}
    expected = {r["name"]: r["sha256"] for r in json.loads((desk / "delivery.json").read_bytes())["artifacts"]
                if r["name"] in names}
    assert len(expected) == 2 and {p.name for p in delivery.iterdir()} == {*names, "publisher.pub", "delivery.json.sig"}
    args = ["--delivery", delivery, "--fingerprint", pin, "--expect", mode]
    checker = "Web-Intake.pyz"
    before = stamp(desk), stamp(delivery)
    checked = invoke(desk, [checker, "check", *args])
    assert checked["artifacts"] == expected and checked["signature_verified"] and checked["prepared_files"] == 0
    assert checked["publisher_fingerprint"] == pin and checked["edition"] == edition and not checked["installed"]
    assert before == (stamp(desk), stamp(delivery))
    prepare = [checker, "prepare", *args, "--output", dest]
    for name, reason in {"delivery.json.sig": "publisher", **names}.items():
        with change(delivery / name):
            failure = invoke(desk, prepare, fail=True)
            assert failure["stage"] == reason and not os.path.lexists(dest)
    before = stamp(desk), stamp(delivery)
    result = invoke(desk, prepare)
    assert result == dict(checked, action="prepare", prepared_files=13)
    assert before == (stamp(desk), stamp(delivery))
    assert {p.name for p in dest.iterdir()} == {"kit", "web", "audit"}
    for name, count in (("kit", 6), ("web", 4), ("audit", 3)):
        folder = dest / name
        assert folder.stat().st_mode & 0o777 == 0o700 and len(list(folder.iterdir())) == count
        files = (folder / "SHA256SUMS").read_text().splitlines()
        assert len(files) == count - 1
        for line in files:
            digest, key = line.split("  ")
            assert key and Path(key).name == key
            with (folder / key).open("rb") as stream:
                assert file_digest(stream, "sha256").hexdigest() == digest
    state = stamp(dest)
    assert invoke(desk, prepare, fail=True)["stage"] == "location"
    assert state == stamp(dest) and before == (stamp(desk), stamp(delivery))
    return dict(check=True, prepare=True, rejected=["signature", "server", "web", "overwrite"],
                prepared_files=13, artifacts=expected)


def linux(edition):
    import prebuilt_trial as web
    assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    assert platform.freedesktop_os_release()["VERSION_ID"] == "24.04" and platform.machine() == "x86_64"
    assert os.getuid() == os.geteuid() == 1000 and not os.path.lexists("/var/run/docker.sock")
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert {p.name for p in Path("/sys/class/net").iterdir() if p.is_dir() and int((p / "flags").read_text(), 16) & 1} == {"lo"}
    home = Path.cwd()
    desk, delivery = home / "desk", home / "delivery"
    original = stamp(desk)
    with TemporaryDirectory(prefix="web-intake-", dir="/tmp") as t:
        dest = Path(t) / "준비 폴더"
        pin = (home / "test-fingerprint").read_text()
        result = exercise(desk, delivery, pin, edition, dest)
        snapshot = stamp(dest)
        archive, = delivery.glob("Autograde-Classroom-*.zip")
        probe = invoke(desk, ["ubuntu_course_preflight.py", "--archive", archive], fail=True)
        assert not probe["publisher_verified"] and probe["archive_matched"] and probe["edition"] == edition
        checks = {r["id"]: r["status"] for r in probe["checks"]}
        assert all(checks[key] == "pass" for key in ("os", "cpu", "archive", "account", "node", "npm", "node_cpu"))
        assert checks["docker"] == "blocked" and checks["system_bus"] == "blocked"
        # A host without Docker/systemd must never pass installation. Only run
        # the supported standalone temporary HTTP check, never an installation.
        env = dict(os.environ)
        calls = web.guard_npm(Path(t), env)
        answer = invoke(dest / "web", ["Autograde-Web.pyz", "check", "--kit", dest / "kit"], env=env, timeout=1200, json_flag=False)
        assert calls.read_text().splitlines() == ["ci"] and answer["temporary_removed"] and not answer["compiled_here"]
        assert not answer["service_started"] and not answer["grading_verified"]
        assert answer["status"] == "verified" and answer["edition"] == edition
        assert answer["http"] == dict(health=True, instructor=True, student=True, classroom=True, headers=True, assets=True)
        fixture = home / "fixture"
        before = stamp(fixture)
        args = ["Autograde-Check-Web.pyz", "--edition", edition, "--root", fixture]
        audit = invoke(dest / "audit", args)
        assert stamp(fixture) == before and audit["web_payload_sha256"] == answer["payload_sha256"]
        assert audit["status"] == "files-match" and not audit["runtime_verified"]
        assert [audit[k] for k in ("source_files", "python_files", "web_files")] == [480, 308, 103]
        with change(fixture / "source/web/.next/server/app/student/page.js"):
            assert invoke(dest / "audit", args, fail=True)["stage"] == "web"
        assert invoke(dest / "audit", args) == audit and stamp(desk) == original and stamp(dest) == snapshot
        result.update(web=answer["payload_sha256"], http=answer["http"], npm_ci=1, compiled_here=False,
                      preflight_blocked=["docker", "system_bus"], separate_fixture=True, audit_match=True,
                      changed_asset_refused=True)
    assert not os.path.lexists(t)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    linux(sys.argv[1])
