"""Pinned Ubuntu 24.04 ARM64 offline inputs for the 58b007f9d7f6 classroom drill.

Both editions use the same requirements and web lock files as their .61
counterparts. The Google package set includes the entire standard set. Only
the test interpreter installs all wheels. The installer selects its own
hash-locked requirements and installs the school wheel from its operator ZIP.
"""
from contextlib import ExitStack
from hashlib import file_digest, sha256, sha512
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile


PINS = {
    "packages.zip": "7596995b673f609ef28bbc9bed68006823086dbf6be8c881b23813edacdb6b41",
    "qa/iniconfig-2.3.0-py3-none-any.whl": "f631c04d2c48c52b84d0d0549c99ff3859c98df65b3101406327ecc7d53fbf12",
    "qa/packaging-26.3-py3-none-any.whl": "d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c",
    "qa/pluggy-1.6.0-py3-none-any.whl": "e920276dd6813095e9377c0bc5566d94c932c33b27a3e3945d8389c374dd4746",
    "qa/pygments-2.21.0-py3-none-any.whl": "2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9",
    "qa/pytest-8.4.2-py3-none-any.whl": "872f880de3fc3a5bdc88a11b39c9710c3497a547cfa9320bc3c5e62fbf272e79",
}
_SERVER = "9a20e6139d45f1b7701adaf37e859e4d67075266cff4dbd94a0d51316e34c778"
_FIELD = "63de301b78e5e848bcb7f7572302a3e9486339fed56b929073eba26cb1c2ceb4"


def _check(files):
    if files.keys() != PINS.keys() or any(
            type(files[k]) is not bytes or sha256(files[k]).hexdigest() != pin for k, pin in PINS.items()):
        raise ValueError("Ubuntu ARM64 cache inventory or package digest differs")


def payload(media: Path) -> dict[str, bytes]:
    """Read only dependencies from the two previously verified deliveries."""
    from scripts.delivery_signature.verify import _regular

    def archive_entry(path, pin, member):
        with _regular(path) as (stream, size):
            if not 0 < size < 700 << 20 or file_digest(stream, "sha256").hexdigest() != pin:
                raise ValueError("Unexpected offline delivery")
            with ZipFile(stream) as outer:
                return outer.read(member)

    release = "Autograde-Server-R10.49.61"
    kit = archive_entry(media / release / f"{release}-google-ubuntu-arm64.zip", _SERVER,
                        "Autograde-Compact-google-ubuntu-arm64.zip")
    with ZipFile(BytesIO(kit)) as compact:
        files = {"packages.zip": compact.read("packages.zip")}
    del kit
    room = "Autograde-Ubuntu-Field-R10.49.46"
    qa = archive_entry(media / room / f"{room}.zip", _FIELD, f"{room}/offline/google/ubuntu-arm64.zip")
    with ZipFile(BytesIO(qa)) as wheels:
        for name in PINS:
            if name.startswith("qa/"):
                files[name] = wheels.read("wheels/" + Path(name).name)
    _check(files)
    return files


def _members(files):
    with ZipFile(BytesIO(files["packages.zip"])) as packages:
        for name in packages.namelist():
            body = packages.read(name)
            if name.startswith("npm/") and name.endswith(".tgz"):
                key = sha512(body).hexdigest()
                yield ("npm", "_cacache", "content-v2", "sha512", key[:2], key[2:4], key[4:]), body
            elif name.startswith("wheels/") and name.endswith(".whl") and not name.startswith("wheels/school_"):
                yield ("wheels", Path(name).name), body
            else:
                raise ValueError("Unknown dependency type")
    for name in PINS:
        if name.startswith("qa/"):
            yield ("wheels", Path(name).name), files[name]


def extract(files: dict[str, bytes], destination: Path) -> None:
    """Create a fresh cache on the guest. Uses only the Python standard library."""
    files = dict(files)
    _check(files)
    parent_path = destination.parent
    if destination.anchor != "/" or parent_path.resolve(strict=True) != parent_path or not destination.name:
        raise ValueError("Use a new absolute cache path")
    expected = parent_path.lstat()
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    with ExitStack() as handles:
        parent = os.open(parent_path, flags)
        handles.callback(os.close, parent)
        if not os.path.samestat(expected, os.fstat(parent)) or parent_path.resolve(strict=True) != parent_path:
            raise ValueError("Cache parent changed during verification")
        os.mkdir(destination.name, 0o700, dir_fd=parent)
        root = os.open(destination.name, flags, dir_fd=parent)
        handles.callback(os.close, root)
        for path, body in _members(files):
            with ExitStack() as directories:
                folder = root
                for part in path[:-1]:
                    try:
                        os.mkdir(part, 0o700, dir_fd=folder)
                    except FileExistsError:
                        pass
                    folder = os.open(part, flags, dir_fd=folder)
                    directories.callback(os.close, folder)
                fd = os.open(path[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
                with os.fdopen(fd, "wb") as out:
                    out.write(body)
