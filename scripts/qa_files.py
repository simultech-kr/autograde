"""Lightweight POSIX file helpers for isolated QA tools, independent of the release builders."""
from pathlib import Path

from scripts.delivery_signature.verify import _regular, _require


def _cli_path(value):
    # Keep links and non-leading .. for the physical path checks at the I/O boundary.
    path = Path(value)
    if path.is_absolute():
        return path
    base, parts = Path.cwd(), path.parts
    while parts and parts[0] == "..":
        base, parts = base.parent, parts[1:]
    return base.joinpath(*parts)


def _read(path, limit):
    with _regular(path) as (source, size):
        _require(0 < size <= limit, "파일 크기를 확인하세요.")
        data = source.read(size + 1)
        _require(len(data) == size, "읽는 동안 파일이 변경됐습니다.")
    return data
