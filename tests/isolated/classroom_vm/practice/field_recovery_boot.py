"""Start only the fixed non-root recovery session on the offline QA guest."""
from hashlib import file_digest
import os
from pathlib import Path
import sys
from zipfile import ZipFile


def main(edition):
    home, here = Path("/home/ubuntu"), Path("/opt")
    assert (sys.platform == "linux" and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and os.getuid() == os.geteuid() == 1000 and Path.cwd() == home and edition in ("standard", "google")
            and {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}
            and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
            and "engine-unit83.service" in Path("/proc/self/cgroup").read_text()
            and not os.path.lexists("/run/docker.sock") and Path("/dev/vdc").is_block_device())
    tool = home / "Autograde-Engine-d833beb51633.pyz"
    with tool.open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == "1b90a9d9e3974425215447f279a367a538dbe373aaad4ac531ea31c1afeec8c3"
    sys.path.insert(0, str(tool))
    from scripts.portal_installer import field_engine as app
    env = {k: os.environ[k] for k in ("DOCKER_HOST", "DOCKER_CONFIG", "LANG", "USER", "PATH")}
    assert env["DOCKER_HOST"] == app.engine.HOST and env["DOCKER_CONFIG"] == str(app.engine.CLIENT)
    work = home / "qa"
    work.mkdir(mode=0o700)
    (work / "home").mkdir()
    env.update(HOME=str(work / "home"), PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", NEXT_TELEMETRY_DISABLED="1",
               npm_config_offline="true")
    archive = home / f"Autograde-Portal-{edition}.zip"
    selected, source = app.check.operator(app._read(archive, 34 << 20))
    assert selected == edition
    cpu, cache, _, driver = app.checker(home / "Autograde-Check-ubuntu-arm64.pyz", "arm64")
    with ZipFile(tool) as package:
        driver[app.DRIVER] = package.read(app.DRIVER)
    session = "tests/isolated/field_recovery_session.py"
    driver[session] = app._read(here / Path(session).name, 48 << 10)
    app.check.field_cache.extract(cache, work / "cache", cpu)
    cmd = app.trial._driver(work, source, driver, env)
    cmd[-1] = work / "driver" / session
    cmd.extend(["--operator", edition, "--archive", archive, "--sha256", app.report.PINS[edition],
                "--image", app.report.image(cpu), "--offline", work / "cache"])
    os.chdir(work)
    os.execve(cmd[0], cmd, env)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit(2)
    os.umask(0o077)
    try:
        main(sys.argv[1])
    except Exception as exc:
        frame = exc.__traceback__
        print(f"failure {type(exc).__name__} {frame.tb_lineno}", flush=True)
        sys.exit(1)
