"""R10.49.42 기관 평가판 두 판의 공통 소스를 대조하고 오프라인으로 복원합니다.

같은 폴더에 python_source_4930.py와 python_source_base_4940.json이 필요합니다.
--rebuild를 선택한 경우에만 검토한 설치 파일의 빌드 코드를 실행합니다.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from types import ModuleType


ENGINE = "63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538"
ARCHIVES = {
    "standard": (10046099, "e4bfc2f1e842cab9924b2c996986f4f122d73ea5d6263f2e98d7e12ffc2a999e"),
    "google": (10060529, "80143ae75a5498bdc3275f9410b32f4950b3371c2f22c4bfac61e00a73dd3544"),
}


def load_engine():
    """Use the issued inspection code without changing it or loading sibling bytecode."""
    path = Path(__file__).resolve().with_name("python_source_4930.py")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 64 << 10:
            raise ValueError("Unexpected inspection tool")
        code = stream.read((64 << 10) + 1)
    if hashlib.sha256(code).hexdigest() != ENGINE:
        raise ValueError("Unexpected inspection tool")
    engine = ModuleType("_reviewed_classroom_source")
    engine.__file__ = str(path)
    exec(compile(code, str(path), "exec"), vars(engine))
    # All five edited files were already different from the same Git baseline.
    # Reuse its comparison list and manifest size, never the .41 installer pins.
    release = engine.PRACTICE._replace(version="R10.49.42", archives=dict(ARCHIVES))
    engine.RELEASES = {42: release}
    return engine


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        print(__doc__)
        print("python3.12 -ISB python_source_4942.py --server SERVER [--output NEW | --check COPY]")
        print("  [--repository REPO [--require-head]] [--rebuild --setuptools WHEEL --npm-cache CACHE]")
        return 0
    try:
        engine = load_engine()
    except (OSError, ValueError):
        print(json.dumps(dict(ok=False, production_approved=False,
                              error="같은 폴더에 원본 python_source_4930.py가 있는지 확인하세요."),
                         ensure_ascii=False), file=sys.stderr)
        return 1
    # The engine's mutually exclusive version flags also reject --coaching.
    return engine.main(["--target", "42", *args])


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
