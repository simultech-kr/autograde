"""First stage for the offline compact portal. Check the original ZIP before running."""
from hashlib import sha256
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

TOOL = "@TOOL_SHA256@"


def launch():
    if sys.version_info[:2] != (3, 12) or not (
            sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("python3.12 -ISB prepare.py 명령을 사용하세요.")
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        raise ValueError("Ubuntu 또는 Mac의 설치 전용 일반 계정으로 실행하세요. sudo는 사용하지 않습니다.")
    os.umask(0o077)
    root = Path(__file__).absolute().parent
    if root.resolve(strict=True) != root or Path(__file__).is_symlink():
        raise ValueError("압축을 푼 실제 폴더에서 실행하세요.")
    path = root / "tool.pyz"
    with os.fdopen(os.open(path, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY), "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 2 << 20:
            raise ValueError("설치 도구 파일이 잘못되었습니다.")
        data = handle.read(info.st_size + 1)
    if sha256(data).hexdigest() != TOOL:
        raise ValueError("설치 도구가 원본과 다릅니다. 압축 파일을 다시 확인하세요.")
    # Never run a module from a replaceable path in the extracted directory.
    with TemporaryDirectory() as scratch:
        private = Path(scratch) / "tool.pyz"
        private.write_bytes(data)
        return subprocess.call([sys.executable, "-ISB", private, root, *sys.argv[1:]])


if __name__ == "__main__":
    try:
        sys.exit(launch())
    except (ValueError, OSError) as error:
        print(str(error) if isinstance(error, ValueError) else
              "설치 도구와 임시 폴더에 접근할 수 없습니다. 파일과 권한을 확인하세요.", file=sys.stderr)
        sys.exit(2)
