"""Exercise cancellation in the Swift host with an empty home and a verified teaching kit."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def check(app, workspace):
    if not __debug__ or sys.platform != "darwin" or workspace.resolve(strict=True) != workspace:
        raise ValueError("Use a local Mac test folder with no symlinks")
    from check_mac_instructor_sessions import LOCAL_CODE, verified_app
    resources, identity = verified_app(app)
    assert identity == LOCAL_CODE
    build = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))
    src = build["SOURCE"]
    # The production builder hashes teaching resources before adding these
    # three files. Classroom.py verifies the two archives when unpacking.
    hashes = {p.relative_to(resources).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in resources.rglob("*") if p.is_file() and p.name not in ("Class.icns", "IDE.zip", "Teacher.zip")}
    with TemporaryDirectory(dir=workspace, prefix="ag-check-") as work, \
            TemporaryDirectory(dir=workspace, prefix="ag-stub-") as home:
        swift, executable = Path(work) / "Reviewed.swift", Path(work) / "check"
        build["generate_swift"](hashes, swift, release="R10.20")
        subprocess.run(["swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx13.0",
                        "-warnings-as-errors", src / "Session.swift", src / "Preflight.swift", swift,
                        Path(__file__).with_name("mac_instructor_cancel.swift"), "-o", executable], check=True)
        subprocess.run([executable, resources], timeout=40, check=True,
                       env=dict(HOME=home, CFFIXED_USER_HOME=home, PATH=os.environ["PATH"]))
        cache = Path(home) / "Library/Caches/info.cbchoi.autograde.class"
        for path in (cache, cache.parent, cache.parent.parent):
            assert path.is_dir() and not path.is_symlink() and path.stat().st_mode & 0o777 == 0o700
        assert not (cache / build["RELEASES"]["R10.20"]["CDHASH"]).exists()
    assert not Path(home).exists()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("app", type=Path)
    cli.add_argument("workspace", type=Path)
    args = cli.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    check(args.app, args.workspace.absolute())
