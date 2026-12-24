"""In-memory child fixture for check_mac_instructor_sessions.py --seat-interruption.

Run only the authenticated Classroom.py and its unpacked teaching server. The
test hook changes just the demo subprocess command, never any installed file.
"""
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys


HERE = Path(__file__).resolve()


def run():
    if not __debug__ or not sys.flags.isolated or not sys.flags.no_site:
        return 2
    tests = runpy.run_path(str(HERE.with_name("check_mac_instructor_sessions.py")))
    require = tests["require"]
    resources, code = tests["verified_app"](Path.cwd().parents[1])
    require(code in tests["LOCAL_RELEASES"] and resources == Path.cwd())
    home = Path.home()
    require(home.resolve(strict=True) == home and re.fullmatch(r"/private/tmp/agi-[\w-]+", str(home)))
    require(home.stat().st_uid == os.getuid() and not home.stat().st_mode & 0o077)
    seat = home / "s"
    require(seat.resolve(strict=True) == seat and not any(seat.iterdir()))
    bridge = runpy.run_path(str(resources / "Classroom.py"))
    prepare = bridge["prepare"]

    def prepare_classroom(server):
        prepare(server)
        import python_demo_console as console
        require(Path(console.__file__) == server / "scripts/python_demo_console.py")
        script = server / "scripts/ide/demo-macos-seat.mjs"

        class SeatProcess:
            def __getattr__(self, key):
                return getattr(subprocess, key)

            def Popen(self, args, **kwargs):
                node, main, app, web, api = args
                require(main == script and node == app / "runtime/bin/node")
                require(app.resolve(strict=True) == app and app.is_relative_to(home / "Library/Caches"))
                require(kwargs["cwd"] == app and kwargs["start_new_session"] is True)
                return subprocess.Popen([node, HERE.with_suffix(".mjs"), main, app, web, api, seat], **kwargs)

        # Only DemoSeat in this disposable class uses this proxy. Do not modify
        # subprocess itself, the Python installation or any unrelated command.
        console.subprocess = SeatProcess()

    bridge["main"].__globals__["prepare"] = prepare_classroom
    sys.argv = [str(resources / "Classroom.py"), "signal"]
    return bridge["main"]()


if __name__ == "__main__":
    sys.exit(run())
