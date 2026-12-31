"""One synthetic course, with the installation left in place during engine rotation."""
from hashlib import file_digest
import os
from pathlib import Path
import re
import shutil
import sys
from types import SimpleNamespace


def signal(line):
    os.write(3, (line + "\n").encode("ascii"))


def snapshot(data):
    """Do not expose the course, database, submission hashes or temporary credentials."""
    device = Path("/dev/vda").stat().st_rdev
    sqlite = data / "state.sqlite3"
    assert sqlite.resolve(strict=True) == sqlite and data.stat().st_dev == device
    result = {}
    for suffix in ("", "-wal"):
        path = data / ("state.sqlite3" + suffix)
        if suffix and not path.exists():
            continue
        meta = path.stat()
        assert path.is_file() and not path.is_symlink() and meta.st_dev == device
        with path.open("rb") as stream:
            if not suffix:
                assert stream.read(16) == b"SQLite format 3\0"
                stream.seek(0)
            result[suffix] = (meta.st_ino, meta.st_size, file_digest(stream, "sha256").digest())
    return result


def restart(root):
    before = snapshot(root / "data")
    signal("first-clean")
    assert sys.stdin.buffer.readline(16) == b"restart\n"
    assert before == snapshot(root / "data")
    signal("state-intact")


def main():
    assert __debug__ and sys.platform == "linux" and os.geteuid() == os.getuid() == 1000
    assert os.environ["DOCKER_HOST"] == "unix:///run/autograde-grader/docker.sock"
    assert os.environ["DOCKER_CONFIG"] == "/run/autograde-grader/client"
    assert not os.path.lexists("/run/docker.sock") and os.listdir("/sys/class/net") == ["lo"]
    assert shutil.which("node") == "/opt/node/bin/node" and shutil.which("docker") == "/usr/bin/docker"
    here = Path(__file__).resolve().parent
    root = here.parents[1]
    sys.path[:0] = [str(here), str(root), str(root / "src")]
    import engine_portal83_trial as portal
    from scripts.portal_update import receipt_install as current

    assert current.VERSION == "R10.49.62"
    portal.compact_release = {62: current}.__getitem__
    portal.restart_engine = restart
    kits = root / "standard/server"
    args = SimpleNamespace(kits=kits, release=62, edition="standard", page=None,
                           tool=kits / "Autograde-Setup.pyz", sha256=current.SETUP_PIN,
                           operations=kits / "Autograde-Operate.pyz", operations_sha256=current.OPERATIONS_PIN)
    stage = root / "stage"
    stage.mkdir(mode=0o700)
    with portal.exclusive_rehearsal():
        signal("setup")
        portal.run_trial(stage, args)
    signal("second-clean")


if __name__ == "__main__":
    os.set_inheritable(3, False)
    try:
        main()
    except Exception as exc:
        # Only static stage identifiers and line numbers reach the VM console.
        frames = []
        trace = exc.__traceback__
        sources = ["engine_portal83_session", "engine_portal83_trial", "test_python_institution_install",
                   "recovered_python_class", "check_fast_classroom_upgrade", "classroom_https",
                   "test_institution_outage", "demo_python_class", "institution_capacity"]
        while trace is not None:
            stem = Path(trace.tb_frame.f_code.co_filename).stem
            if stem in sources:
                frames.append(str(sources.index(stem)) + ":" + str(trace.tb_lineno))
            trace = trace.tb_next
        label = type(exc).__name__
        if not re.fullmatch(r"[a-zA-Z]{1,40}", label):
            label = "Exception"
        signal("failure " + label + " " + ",".join(frames[-6:]))
        sys.exit(1)
