"""Build the independent HTTPS diagnostic from three reviewed sources, offline."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "__main__.py": "scripts/public_check_entry.py",
    "autograde/operations_probe.py": "src/autograde/operations_probe.py",
    "autograde/operations_public.py": "src/autograde/operations_public.py",
}


def build(output: Path, *, root: Path = ROOT) -> dict:
    output = output.absolute()
    if (output.suffix != ".pyz" or os.path.lexists(output) or output.parent.resolve() != output.parent
            or root.resolve(strict=True) != root):
        raise ValueError("원본 폴더에서 새로운 .pyz 파일 경로를 지정하세요.")
    files = {"autograde/__init__.py": b""}
    for name, relative in SOURCES.items():
        source = root / relative
        if source.resolve(strict=True) != source or not source.is_file() or source.stat().st_nlink != 1:
            raise ValueError("점검 도구 소스의 경로와 파일 형식을 확인하세요.")
        data = source.read_bytes().replace(b"\r\n", b"\n")
        if not data.strip():
            raise ValueError("점검 도구 소스가 비어 있습니다.")
        compile(data, name, "exec", dont_inherit=True)
        files[name] = data
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, data)
    payload = buffer.getvalue()
    output.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        file = Path(stage) / "public-check.pyz"
        file.write_bytes(payload)
        file.chmod(0o600)
        os.link(file, output)
    return {"sha256": sha256(payload).hexdigest(), "files": len(files), "bytes": len(payload)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Autograde 공개 연결 점검 도구 만들기")
    parser.add_argument("--output", type=Path, required=True, help="새 .pyz 파일 경로")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.output)))
    except (OSError, ValueError, SyntaxError):
        parser.error("점검 도구 소스와 출력 경로를 확인하세요. 기존 파일은 덮어쓰지 않습니다.")
