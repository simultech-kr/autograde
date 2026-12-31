"""Read Ubuntu 08ca712571a0 media as data only, independent of the build host."""
from contextlib import ExitStack
from dataclasses import dataclass, field
from hashlib import file_digest, sha256, sha512
from io import BytesIO
import os
from pathlib import Path
import re
from zipfile import ZipFile

from scripts.delivery_signature.verify import _regular, _require


# This module ships in isolation. No manifest, source module or executable from
# the supplied ZIP or checker is used to decide which bytes to trust.
RELEASE = "08ca712571a0"
ARCHIVES = {
    "standard": "b389b41a3d08af8e53c346ded28de9fa444825afbf91029ea9bcf4db326fb102",
    "google": "a3fce23bd067ac1734a534f8febdfbcc5e29de3377fed4deea9916194b813529",
}
SERVERS = {
    "standard": "0c7ec93d7a23614c9e7f42eff0655939b06ae579b1b8acb2daf31268b8a967cc",
    "google": "2d017d0771a0266a42f29032577e4ad4103e81061bb61c1c79dbe16b58fac337",
}
CHECKERS = {
    "arm64": "a0742e828db33c5b10cef6d21c62449676186bf54b49c2cf9305e86b462abda6",
    "amd64": "136a60cd5c5bde4b1d9d2a100276ca62b9d6d3070709e4791d94718627dae409",
}
GRADERS = {
    "arm64": "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    "amd64": "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
}
IMAGES = {
    "arm64": "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6",
    "amd64": "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab",
}
PACKAGES = {
    "arm64": "7596995b673f609ef28bbc9bed68006823086dbf6be8c881b23813edacdb6b41",
    "amd64": "60143a29b27a6df88fba731581b033f9b0d874f09b8c3e89a6ef379d23423375",
}
_WHEELS = frozenset("""
    certifi cffi charset_normalizer click cryptography defusedxml dill et_xmlfile google_auth h11
    idna openpyxl pyasn1 pyasn1_modules pycparser pyjevsim python_multipart requests urllib3 uvicorn
""".split())


def _dependency_path(name, data):
    if name.startswith("npm/") and name.endswith(".tgz"):
        # npm ci locates locked dependencies by content, never by supplied paths.
        key = sha512(data).hexdigest()
        return "npm", "_cacache", "content-v2", "sha512", key[:2], key[2:4], key[4:]
    wheel = name.removeprefix("wheels/")
    _require(name.startswith("wheels/") and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_+.-]*\.whl", wheel)
             and wheel.partition("-")[0] in _WHEELS, "설치 패키지에 허용되지 않은 파일이 있습니다.")
    return "wheels", wheel


def _write(root, parts, body):
    with ExitStack() as handles:
        parent = root
        for name in parts[:-1]:
            try:
                os.mkdir(name, mode=0o700, dir_fd=parent)
            except FileExistsError:
                pass
            parent = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            handles.callback(os.close, parent)
        fd = os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(body)


@dataclass(frozen=True, slots=True)
class Inputs:
    arch: str
    edition: str
    image: str
    archive_sha256: str
    checker_sha256: str
    server: bytes = field(repr=False)
    grader: bytes = field(repr=False)
    _packages: bytes = field(repr=False)

    def extract_cache(self, destination: Path) -> None:
        """Write the runtime wheels and npm cache into a new private work directory."""
        _require(type(self._packages) is bytes and self.arch in PACKAGES
                 and sha256(self._packages).hexdigest() == PACKAGES[self.arch],
                 "검사기의 CPU와 의존성 패키지가 일치하지 않습니다.")
        parent = destination.parent
        _require(destination.anchor == "/" and destination.name not in ("", ".", "..")
                 and parent.resolve(strict=True) == parent, "캐시에는 링크가 없는 새 절대 경로를 지정하세요.")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        expected = parent.lstat()
        with ExitStack() as handles:
            fd = os.open(parent, flags)
            handles.callback(os.close, fd)
            _require(os.path.samestat(expected, os.fstat(fd)) and parent.resolve(strict=True) == parent,
                     "캐시 상위 폴더가 변경됐습니다.")
            os.mkdir(destination.name, mode=0o700, dir_fd=fd)
            root = os.open(destination.name, flags, dir_fd=fd)
            handles.callback(os.close, root)
            with ZipFile(BytesIO(self._packages)) as packages:
                for info in packages.infolist():
                    body = packages.read(info)
                    _write(root, _dependency_path(info.filename, body), body)
            _require(os.path.samestat(destination.lstat(), os.fstat(root))
                     and destination.resolve(strict=True) == destination, "캐시 폴더가 변경됐습니다.")


def _read_media(path, pattern, pins, limit, members):
    key = next((k for k in pins if path.name == pattern.format(k)), None)
    _require(key is not None, "배포된 원래 파일 이름으로 설치 ZIP과 CPU별 검사기를 지정하세요.")
    with _regular(path) as (stream, size):
        _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pins[key],
                 f"{RELEASE} 설치판과 CPU별 검사기의 지문을 확인하세요.")
        stream.seek(0)
        with ZipFile(stream) as bundle:
            selected = []
            for name, approved in members:
                data = bundle.read(name.format(key))
                _require(sha256(data).hexdigest() == approved[key], "배포본 내부 파일의 지문을 확인하세요.")
                selected.append(data)
    return key, selected


def load(archive: Path, checker: Path) -> Inputs:
    """Load only the server, matching grader and runtime package cache. Never run the checker."""
    edition, (server,) = _read_media(archive, "Autograde-Portal-{}.zip", ARCHIVES, 34 << 20,
                                    [("{}.tar.gz", SERVERS)])
    arch, (grader, packages) = _read_media(checker, "Autograde-Check-ubuntu-{}.pyz", CHECKERS, 192 << 20,
                                          [("grader.pyz", GRADERS), ("packages.zip", PACKAGES)])
    digest = IMAGES[arch]
    image = f"docker.io/library/autograde-kit-python-312-{digest[:16]}@sha256:{digest}"
    return Inputs(arch, edition, image, ARCHIVES[edition], CHECKERS[arch], server, grader, packages)
