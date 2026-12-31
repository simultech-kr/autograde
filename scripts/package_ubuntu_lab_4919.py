"""Build or check one offline R10.49.19 Ubuntu evaluation ZIP for both editions."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_ubuntu_lab_4919 as lab
from scripts import ubuntu_readiness_4919 as ready

ORIGINALS = (ready.SETUP, "offline/standard/ubuntu-amd64.zip", "offline/google/ubuntu-amd64.zip")
PAGE = "scripts/faculty_tryout/ubuntu-lab-4919.html"
GUIDE = "docs/operations/python-ubuntu-lab-handoff-19.md"


def folder(path):
    # Allow ordinary relative arguments such as ../output without accepting
    # aliases that point to the release or redirect its output directory.
    normalized = Path(os.path.abspath(path))
    if not normalized.is_dir() or normalized.resolve() != normalized or Path(path).resolve() != normalized:
        raise ValueError("링크가 없는 실제 폴더를 지정하세요.")
    return normalized


def regular(path):
    if path.resolve(strict=True) != path:
        raise ValueError(f"{path.name} 원본 경로에 링크가 있습니다.")
    stream = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    info = os.fstat(stream.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        stream.close()
        raise ValueError(f"{path.name} 연결 파일 대신 원본 파일을 사용하세요.")
    return stream


def verify(path, expected, dest=None):
    """Hash exactly the bytes written to the private staging ZIP, one chunk at a time."""
    size, pin = expected
    digest = sha256()
    with regular(path) as source:
        if os.fstat(source.fileno()).st_size != size:
            raise ValueError(f"{path.name} 크기가 다릅니다.")
        remaining = size
        while remaining:
            data = source.read(min(1 << 20, remaining))
            if not data:
                raise ValueError(f"{path.name} 읽는 중 크기가 변경됐습니다.")
            digest.update(data)
            if dest is not None:
                dest.write(data)
            remaining -= len(data)
        if source.read(1) or digest.hexdigest() != pin:
            raise ValueError(f"{path.name} SHA-256이 원본과 다릅니다.")
    return pin


def generated():
    helper = lab.archive()
    with regular(ROOT / PAGE) as source:
        page = source.read().decode("utf-8")
    for marker, pin in (("@@LAB_SHA@@", sha256(helper).hexdigest()), ("@@SETUP_SHA@@", ready.PINS[ready.SETUP][1])):
        if marker not in page:
            raise ValueError(f"시작 화면에서 {marker} 위치를 확인하세요.")
        page = page.replace(marker, pin)
    if re.search("@@[A-Z0-9_]+@@", page):
        raise ValueError("시작 화면에 적용되지 않은 변수가 있습니다.")
    with regular(ROOT / GUIDE) as source:
        guide = source.read()
    if not guide.strip():
        raise ValueError("Ubuntu 검수 교안을 확인하세요.")
    return {"START.html": page.encode("utf-8"), "GUIDE.md": guide, "operations/Ubuntu-Lab.pyz": helper}


def member(name):
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    info.compress_type = ZIP_STORED
    return info


def pack(operations, staged, *, resources=None, originals=None):
    pins = {}
    if resources is None:
        resources = generated()
    if originals is None:
        originals = {key: ready.PINS[key] for key in ORIGINALS}
    with ZipFile(staged, "x", compression=ZIP_STORED) as archive:
        for name, data in resources.items():
            archive.writestr(member(name), data)
            pins[name] = sha256(data).hexdigest()
        for key, expected in originals.items():
            name = "operations/" + key
            with archive.open(member(name), "w") as dest:
                pins[name] = verify(operations / key, expected, dest)
        sums = "".join(f"{pins[name]}  {name}\n" for name in sorted(pins))
        archive.writestr(member("SHA256SUMS"), sums.encode("ascii"))


def build(operations, output, *, check=False, assemble=None):
    source = folder(operations)
    output = Path(output)
    target = folder(output.parent) / output.name
    if target.suffix != ".zip" or target.is_symlink():
        raise ValueError("실제 폴더 아래 .zip 파일을 지정하세요.")
    if not check and os.path.lexists(target):
        raise FileExistsError(f"{target.name} 파일이 이미 있습니다. 새 경로를 지정하세요.")
    with TemporaryDirectory(dir=None if check else target.parent) as temp:
        staged = Path(temp) / "handoff.zip"
        (assemble or pack)(source, staged)
        staged.chmod(0o600)
        with staged.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        if check:
            verify(target, (staged.stat().st_size, digest))
        else:
            # An operator may create the requested file while we verify the originals.
            # Hard-link publication fails atomically in that case, without replacing it.
            os.link(staged, target)
    return digest


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--operations", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    target = args.output or args.check
    try:
        print(build(args.operations, target, check=args.check is not None), target.name)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
