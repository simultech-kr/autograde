"""Reproduce the standalone R10.49.25 offline backup rehearsal from the reviewed .24 source."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path


TEMPLATE = Path(__file__).resolve().with_name("check_cohort_restore.py")
TEMPLATE_SHA256 = "1db7bbd299035a9141a8612ed111d47aeb425a55d14c32a9d911108bb218a3ec"
RESTORE_SHA256 = "bf820b9fbe93b70d137d95322a656689e62b2f3bf3744dbfab38b7c5bac13393"
NAME = "check_studio_restore.py"
# Replace the two installation manifests, never extend the allowlist.
REPLACEMENTS = (
    (b"R10.49.24", b"R10.49.25", 3),
    (b"bafe0edc8b52dcd07aa240cbb880bdafbd5aaee19a843a094ba62617808b5ffc",
     b"3191d4629883f3206341924f1837fc8110e45ee9771daea4ea83127b0baf1f04", 1),
    (b"3f50acb9160c82a68f0b1b6137b38471a96992c25733564af6e4e014ffd29961",
     b"2c44358e2632b62a44f3ce36ef345ca3be02ecdcbfd6f42e6fb77e7cd0619d11", 1),
)


def _read(path: Path) -> bytes:
    if (path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1
            or not 0 < path.stat().st_size <= 32 << 10):
        raise ValueError("검토한 일반 파일을 실제 경로에서 확인하세요.")
    with path.open("rb") as stream:
        return stream.read((32 << 10) + 1)


def render() -> bytes:
    raw = _read(TEMPLATE)
    if sha256(raw).hexdigest() != TEMPLATE_SHA256:
        raise ValueError("R10.49.24 백업 대조 도구 원본을 확인하세요.")
    for old, new, count in REPLACEMENTS:
        if raw.count(old) != count:
            raise ValueError("원본 버전과 설치 목록을 확인하세요.")
        raw = raw.replace(old, new)
    if sha256(raw).hexdigest() != RESTORE_SHA256:
        raise ValueError("검토한 R10.49.25 도구와 일치하지 않습니다.")
    return raw


def build(output: Path, *, check=False) -> str:
    output = Path(os.path.abspath(output))
    if output.name != NAME or output.resolve() != output:
        raise ValueError(f"실제 폴더 안의 {NAME} 경로를 지정하세요.")
    expected = render()
    if not check:
        output.parent.mkdir(mode=0o700, exist_ok=True)
        with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(expected)
    if _read(output) != expected:
        raise ValueError("저장된 백업 대조 도구가 검토한 파일과 다릅니다.")
    return RESTORE_SHA256


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True, help=NAME)
    parser.add_argument("--check", action="store_true", help="Compare an existing file without changing it")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(build(args.output, check=args.check))
    except FileExistsError:
        parser.error("기존 파일을 덮어쓰지 않습니다. --check로 확인하세요.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
