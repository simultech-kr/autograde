"""Offline, read-only installation review. No local service or Internet access required."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
import tarfile
import zipfile

from . import kit, report, view


def destination(root, requested):
    path = kit.regular_path(requested)
    if not path.parent.is_dir() or os.path.lexists(path):
        raise ValueError("existing or inaccessible output")
    # samefile also handles case-insensitive macOS installation aliases.
    if any(os.path.samefile(root, p) for p in path.parents):
        raise ValueError("output inside the installation")
    return path


def publish(path: Path, inventory: dict) -> None:
    files = {"inventory.json": report.encode(inventory), "index.html": view.render(inventory)}
    if inventory["passed"]:
        files["components.cdx.json"] = report.encode(report.cyclonedx(inventory))
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()
    # Own a new directory and never write through a prior result. SHA256SUMS
    # is written last, so interrupted inspections are detectable.
    path.mkdir(mode=0o700)
    folder = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        for name, data in files.items():
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(name, flags, 0o600, dir_fd=folder), "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
    finally:
        os.close(folder)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "설치 경로와 배포 원본, 새 결과 폴더를 모두 지정해 주세요.\n")


def main(argv=None) -> int:
    versions = " · ".join(name for name, _ in kit.approved_archives())
    parser = Parser(allow_abbrev=False, description=f"Autograde {versions} 기관 서버 설치 대조 · 오프라인")
    parser.add_argument("--kit", required=True, type=Path, help="Autograde-Institution-Python.tar.gz 원본")
    parser.add_argument("--root", required=True, type=Path, help="기관 서버 설치 폴더")
    parser.add_argument("--output", required=True, type=Path, help="설치 폴더 밖의 새 결과 폴더")
    args = parser.parse_args(argv)
    if os.name != "posix" or sys.version_info < (3, 12):
        print("Ubuntu 또는 macOS에서 Python 3.12 이상으로 실행하세요.", file=sys.stderr)
        return 2
    try:
        root = kit.regular_path(args.root)
        path = destination(root, args.output)
    except (OSError, RuntimeError, ValueError):
        print("설치 경로를 확인하고 설치 폴더 밖에 아직 없는 결과 폴더를 지정하세요. 링크는 사용할 수 없습니다.", file=sys.stderr)
        return 2
    try:
        reference = kit.read_kit(args.kit)
    except (ValueError, KeyError, OSError, RuntimeError, tarfile.TarError, zipfile.BadZipFile):
        print("설치한 버전과 일치하는 배포 원본을 선택하세요. 버전별 SHA-256을 확인하세요.", file=sys.stderr)
        for version, digest in kit.approved_archives():
            print(f"{version}  {digest}", file=sys.stderr)
        return 2
    try:
        result = report.inspect(root, reference)
    except (ValueError, KeyError, RuntimeError, OSError, zipfile.BadZipFile):
        print("설치본을 대조할 수 없습니다. 설치와 갱신이 끝났는지 확인하고 source, .venv, "
              "웹 node_modules의 링크와 읽기 권한을 점검하세요.", file=sys.stderr)
        return 2
    try:
        publish(path, result)
    except (ValueError, KeyError, RuntimeError, OSError):
        print("결과 저장에 실패했습니다. 쓰기 권한과 여유 공간을 확인하고 새 폴더로 재시도하세요. "
              "완성되지 않은 결과는 사용하지 마세요.", file=sys.stderr)
        return 2
    issues = sum(c["status"] in ("missing", "mismatch", "unexpected") for c in result["components"])
    print(f'{reference.release} 배포 원본 {result["source_count"]}개 중 차이 {len(result["changed_sources"])}개 · 구성 항목 차이 {issues}개')
    if not result["passed"]:
        print("결과 폴더의 index.html에서 차이를 확인한 뒤 다시 점검하세요. 구성 명세서는 생성하지 않았습니다.")
        return 1
    print("대조 완료 · index.html에서 결과를 확인하세요. 기관 검토용 구성 목록은 components.cdx.json입니다.")
    return 0
