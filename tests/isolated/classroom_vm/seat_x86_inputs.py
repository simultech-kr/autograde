"""Build a bounded Ubuntu x86-64 trial input using the reviewed ARM64 classroom exercises."""
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
import tarfile

from scripts import build_retry_field
from scripts.delivery_signature.verify import _regular
from scripts.portal_installer.field_report import image
from scripts.portal_update.seat_release import COMMITS, INSTALLERS
from scripts.qa_files import _read, _require
import check_ubuntu_seat_update as seat

HERE = Path(__file__).resolve().parent
CHECKER = build_retry_field.PINS["amd64"]
IMAGE = image("amd64")
NODE = "v24.18.0"
BASE = "0b66b8694585eda0f4e33b7dde887f6ba18f6661c682291a1fa094cdc96c673f"
TRIAL = b"""#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
trap 'printf "AG-FAIL line=%d rc=%d\\n" "$LINENO" "$?"' ERR
[[ "$(id -u)" == 1000 && -b /dev/vdb && -b /dev/vdc && "$(uname -m)" == x86_64 ]]
[[ "$(ls /sys/class/net)" == lo && "$(dpkg --print-architecture)" == amd64 ]]
grep -qx 'VERSION_ID="24.04"' /etc/os-release
grep -qx 0-1 /sys/devices/system/cpu/online
test "$(node -p 'process.arch')" = x64
images=$(docker image ls -aq)
containers=$(docker ps -aq)
[[ -z "$images" && -z "$containers" ]]
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
node --version
tar -xf /dev/vdc --no-same-owner
sha256sum --strict -c SHA256SUMS
echo 'AG-START @EDITION@'
python3.12 -ISB seat_update_guest.py @EDITION@
containers=$(docker ps -aq)
[[ -z "$containers" ]]
sync
echo FINISHED
"""

# Adapt only the client-side wait budgets and lifetimes of synthetic fixtures.
# No edits to application code, grading or submission limits.
CLIENT = '''
    for key, edits in {
        "tests/isolated/check_rubric_installation.py": (("timeout=950", "timeout=3600"),
            ("timeout=40", "timeout=120"), ("timeout=30", "timeout=120")),
        "tests/isolated/test_python_institution_install.py": (("monotonic() + 15\\n", "monotonic() + 90\\n"),
            ("proc.wait(timeout=15)", "proc.wait(timeout=90)")),
        "tests/isolated/check_progress_upgrade.py": (("timeout=1200", "timeout=3600"),),
        "tests/isolated/classroom_https.py": (("timedelta(hours=2)", "timedelta(hours=4)"),),
        "tests/isolated/seat_publications.py": (("timedelta(hours=2)", "timedelta(hours=4)"),),
        "scripts/demo_python_class.py": (("monotonic() + 270", "monotonic() + 900"),
            ("monotonic() + 150", "monotonic() + 900"), ("timeout=20", "timeout=90")),
    }.items():
        for old, new in edits:
            assert old.encode() in driver[key], key
            driver[key] = driver[key].replace(old.encode(), new.encode())
'''


def guest():
    """Adapt the pinned test harness, preserving all class and recovery assertions."""
    raw = _read(HERE / "seat_update_guest.py", 32768)
    _require(sha256(raw).hexdigest() == BASE, "Review the common classroom checks before porting changes.")
    program = raw.decode()
    for old, new in (
        ("disposable VZ guest", "disposable x86-64 TCG guest"),
        (seat.CHECKER, CHECKER), ("aarch64", "x86_64"), ("v26.15.1", NODE),
        ('cache, grader, driver = tools["payload"](checker.read_bytes())',
         'arch, cache, grader, driver = tools["payload"](checker.read_bytes())\n    assert arch == "amd64"'),
        ('tools["arm_cache"].extract(cache, WORK / "cache")',
         'tools["field_cache"].extract(cache, WORK / "cache", arch)'),
        ('env = tools["environment"]()', 'env = tools["environment"](arch)'),
        ('python, *_ = tools["_driver"]', CLIENT.strip("\n").lstrip() + '\n    python, *_ = tools["trial"]._driver'),
        ('tools["prepare"](WORK, "arm64", True, env)', 'tools["prepare"](WORK, arch, True, env)'),
        ('tools["IMAGE"]', 'tools["report"].image(arch)'),
        ('timeout=900,', 'timeout=3600,'),
        ('stream.read(10).isdigit() and not any(stream.read())',
         'stream.read(10).isdigit() and stream.read(1) == b"\\n" and not any(stream.read())'),
    ):
        _require(program.count(old) == 1, "Unexpected x86-64 test template")
        program = program.replace(old, new)
    compile(program, "seat_update_guest.py", "exec")
    return program.encode()


def inputs(media, edition, tar=None):
    _require(edition in seat.EDITIONS, "Select an installation edition.")
    name = f"Autograde-Portal-{edition}.zip"
    files = {
        key: (media / ("Autograde-Portal-Review-" + COMMITS[i][:12]) / "candidate/portal" / name,
              INSTALLERS[edition, i], 34 << 20)
        for i, key in enumerate(("old.zip", "new.zip"), 1)
    }
    files["update.pyz"] = (media / ("Autograde-Portal-Update-" + COMMITS[2][:12]) / seat.kit.NAME,
                           seat.kit.PIN, 1 << 20)
    files["checker.pyz"] = (media / ("Autograde-Ubuntu-Check-" + build_retry_field.RELEASE)
                            / "Autograde-Check-ubuntu-amd64.pyz", CHECKER, 160 << 20)
    pins = {}

    def add(key, source, length):
        if tar is not None:
            row = tarfile.TarInfo(key)
            row.size, row.mode = length, 0o600
            tar.addfile(row, source)

    for key, (path, pin, limit) in files.items():
        with _regular(path) as (source, size):
            _require(0 < size <= limit and file_digest(source, "sha256").hexdigest() == pin,
                     f"Check original {edition} {key}")
            pins[key] = pin
            source.seek(0)
            add(key, source, size)
    scripts = [HERE.parent / (n + ".py") for n in ("check_progress_upgrade", "seat_publications",
                                                  "seat_transfer_records")]
    scripts += [seat.ROOT / "scripts/portal_update" / (n + ".py") for n in ("progress_release", "seat_release")]
    payload = {p.name: _read(p, 128 << 10) for p in scripts}
    payload["seat_update_guest.py"] = guest()
    common = seat.lesson()
    _require(common.count(seat.IMAGE.encode()) == 1, "Check the CPU of the grading image")
    payload["seat_lesson.py"] = common.replace(seat.IMAGE.encode(), IMAGE.encode())
    for key, blob in payload.items():
        pins[key] = sha256(blob).hexdigest()
        add(key, BytesIO(blob), len(blob))
    listing = seat.vm.arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins
