"""Pinned offline dependencies for the Ubuntu 24.04 institutional field test.

The d833beb51633 portal uses the same lock files as .61. Both CPU kits use
the same portable QA wheels. Native dependencies come only from the matching
architecture's Google package set, which also includes the standard subset.
The portal itself always comes from the operator's ZIP.
"""
from contextlib import ExitStack
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile

from scripts.portal_installer import arm_cache


_SERVERS = {
    "arm64": arm_cache._SERVER,
    "amd64": "df1f0f0dd6d0ed24e2e21d0b6f4303081069bc9d3aab677c51410fde78be7b70",
}
PINS = {
    "arm64": dict(arm_cache.PINS),
    "amd64": {**arm_cache.PINS,
              "packages.zip": "60143a29b27a6df88fba731581b033f9b0d874f09b8c3e89a6ef379d23423375"},
}


def _pins(arch):
    if type(arch) is not str or arch not in PINS:
        raise ValueError("Ubuntu용 검사 도구의 CPU 종류를 확인하세요.")
    return PINS[arch]


def check(files, arch):
    pins = _pins(arch)
    if (not isinstance(files, dict) or files.keys() != pins.keys()
            or any(type(files[name]) is not bytes or sha256(files[name]).hexdigest() != pin
                   for name, pin in pins.items())):
        raise ValueError("검사 도구에 포함된 오프라인 패키지와 CPU 종류를 확인하세요.")


def _entry(path, pin, member):
    from scripts.delivery_signature.verify import _regular

    with _regular(path) as (stream, size):
        if not 0 < size < 700 << 20 or file_digest(stream, "sha256").hexdigest() != pin:
            raise ValueError("검사 도구 제작에 필요한 원본 ZIP의 지문이 다릅니다.")
        with ZipFile(stream) as archive:
            return archive.read(member)


def payload(media: Path, arch: str) -> dict[str, bytes]:
    """Read only pinned media. Do not install anything on the build host."""
    pins = _pins(arch)
    release = "Autograde-Server-R10.49.61"
    kit = _entry(media / release / f"{release}-google-ubuntu-{arch}.zip", _SERVERS[arch],
                 f"Autograde-Compact-google-ubuntu-{arch}.zip")
    with ZipFile(BytesIO(kit)) as compact:
        files = {"packages.zip": compact.read("packages.zip")}
    del kit
    room = "Autograde-Ubuntu-Field-R10.49.46"
    # Only py3-none-any QA wheels are shared. Never copy the previous server.
    qa = _entry(media / room / f"{room}.zip", arm_cache._FIELD, f"{room}/offline/google/ubuntu-arm64.zip")
    with ZipFile(BytesIO(qa)) as wheels:
        for name in pins:
            if name.startswith("qa/") and name.endswith("-py3-none-any.whl"):
                files[name] = wheels.read("wheels/" + Path(name).name)
    check(files, arch)
    return files


def extract(files: dict[str, bytes], destination: Path, arch: str) -> None:
    """Populate a new private directory, without following links or replacing files."""
    files = dict(files)
    check(files, arch)
    parent = destination.parent
    if (destination.anchor != "/" or destination.name in ("", ".", "..")
            or parent.resolve(strict=True) != parent):
        raise ValueError("캐시를 준비할 새 폴더의 실제 절대 경로를 사용하세요.")
    expected = parent.lstat()
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    with ExitStack() as handles:
        parent_fd = os.open(parent, flags)
        handles.callback(os.close, parent_fd)
        if not os.path.samestat(expected, os.fstat(parent_fd)) or parent.resolve(strict=True) != parent:
            raise ValueError("점검 중 캐시 상위 경로가 바뀌었습니다.")
        os.mkdir(destination.name, 0o700, dir_fd=parent_fd)
        root = os.open(destination.name, flags, dir_fd=parent_fd)
        handles.callback(os.close, root)
        # _members derives npm paths from content and returns only wheel basenames.
        # Both architectures have identical QA filenames and cache layout.
        for parts, data in arm_cache._members(files):
            with ExitStack() as subdirs:
                folder = root
                for name in parts[:-1]:
                    try:
                        os.mkdir(name, 0o700, dir_fd=folder)
                    except FileExistsError:
                        pass
                    folder = os.open(name, flags, dir_fd=folder)
                    subdirs.callback(os.close, folder)
                fd = os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=folder)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
        if (not os.path.samestat(os.fstat(root), destination.lstat())
                or destination.resolve(strict=True) != destination):
            raise ValueError("점검 중 캐시 폴더가 바뀌었습니다.")
