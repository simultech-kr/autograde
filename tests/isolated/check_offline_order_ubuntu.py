"""Run one synthetic signed offline intake at a time in disposable Ubuntu user space."""
from contextlib import contextmanager
from hashlib import file_digest
from io import BytesIO
import json
from pathlib import Path
import secrets
import sys
import tarfile
from tempfile import TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from prepare_installed_ubuntu50 import APT, BASE, Engine
from scripts.delivery_signature.verify import _regular, _require, _unique

SETUP = r"""
umask 077
test "$(id -u)" = 1000
test "$(wc -l < /proc/net/route)" = 1
test "ubuntu-$(dpkg --print-architecture)" = "$1"
grep -qx 'VERSION_ID="24.04"' /etc/os-release
tar --no-same-owner --no-same-permissions -xf -
sha256sum --quiet -c INPUTS
rm -- INPUTS
exec /usr/bin/python3.12 -ISB trial.py "$1" "$2"
"""


def _stream(folder, target, edition, stream):
    """Only fixed names enter the guest. Keep the 100+ MiB sidecar out of memory."""
    _require(edition in ("standard", "google") and target in ("ubuntu-arm64", "ubuntu-amd64"),
             "Unexpected offline profile.")
    limits = {
        "test.pin": 1024, "trial.py": 128 << 10, "tool/Offline-Intake.pyz": 16 << 20,
        "order/portal/publisher.pub": 4096, "order/portal/delivery.json.sig": 4096,
        f"order/portal/Autograde-Portal-{edition}.zip": 16 << 20,
        "order/portal/Autograde-Portal-Maintenance-3405e7cc80d5.zip": 16 << 20,
        "order/offline/offline.json.sig": 4096,
        f"order/offline/Portal-Offline-{edition}-{target}.pyz": 128 << 20,
        f"order/offline/Guide-{edition}-{target}.html": 1 << 20,
    }
    expected = set(limits) | {"tool", "order", "order/portal", "order/offline"}
    _require(folder.resolve(strict=True) == folder and
             {p.relative_to(folder).as_posix() for p in folder.rglob("*")} == expected,
             "Unexpected files in the disposable intake folder.")
    sums = []
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        def add(name, source, size):
            entry = tarfile.TarInfo(name)
            entry.mode, entry.size = 0o600, size
            archive.addfile(entry, source)

        for name, limit in limits.items():
            with _regular(folder / name) as (source, size):
                _require(0 < size <= limit, "Unexpected offline intake file size.")
                sums.append(f"{file_digest(source, 'sha256').hexdigest()}  {name}\n")
                source.seek(0)
                add(name, source, size)
        data = "".join(sums).encode("ascii")
        add("INPUTS", BytesIO(data), len(data))
    stream.seek(0)


@contextmanager
def prepared(arch):
    """Only the empty OS fixture sees the network. Never commit an intake container."""
    _require(arch in ("arm64", "amd64"), "Choose arm64 or amd64.")
    engine = Engine(secrets.token_hex(16), arch)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing pinned Ubuntu base.")
    packages = APT.replace("python3.12-venv git libatomic1", "python3.12 openssh-client").replace(
        "dpkg-query -W python3.12 python3.12-venv", "dpkg-query -W python3.12 openssh-client")
    if arch == "amd64":
        packages = packages.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images = []
    target = "ubuntu-" + arch

    def run(folder, edition):
        with TemporaryFile() as stream:
            _stream(Path(folder), target, edition, stream)
            with engine.container(images[0], "bash", "-ec", SETUP, "trial", target, edition) as guest:
                report = json.loads(engine.docker("start", "-ai", guest, stdin=stream), object_pairs_hook=_unique)
                _require(type(report) is dict, "Expected one intake report.")
                return report

    try:
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        yield run
    finally:
        engine.clean(images)
