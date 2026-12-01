"""Report development checkout sizes. Use --apply after stopping local builds."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
DAY = 24 * 60 * 60
GROUPS = {
    "Git 메타데이터 (연결 worktree는 포인터 파일)": [".git"],
    "IDE 배포본": ["dist"],
    "빌드 및 실기 시험 자료": ["build"],
    "Code-OSS 빌드·재개 경로, 개발 도구 및 캐시": [".cache"],
    "웹 빌드 및 캐시": ["web/.next"],
    "웹·확장·Python 의존성": ["web/node_modules", "extensions/vscode/node_modules", ".venv"],
    "확장 컴파일 결과": ["extensions/vscode/out"],
    "내장 Python 원본": ["extensions/vscode/resources/local-python"],
}
PACK = re.compile(r"(?:index|[0-9]+)\.pack(?:\.gz|\.br)?(?:\.old)?")
STAGE = re.compile(r"autograde-extension-[A-Za-z0-9]{6}")
BUNDLERS = [f"{side}-{mode}" for side in ("client", "server", "edge-server")
            for mode in ("development", "production")]
LOCKS = ("web/.next/lock", "web/.next/dev/lock")


def link(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def checked(root, relative):
    """Inspect each path component, including Windows junctions and mount boundaries."""
    path = Path(relative)
    if not path.parts or path.anchor or ".." in path.parts:
        raise ValueError("저장소 내부 상대 경로가 필요합니다.")
    current = root
    device = root.stat().st_dev
    for part in path.parts:
        current /= part
        info = current.lstat()
        if link(info) or info.st_dev != device or (os.name == "posix" and current.is_mount()):
            raise ValueError("연결 또는 마운트 경로")
    return info


def children(root, relative, incomplete=None):
    try:
        if stat.S_ISDIR(checked(root, relative).st_mode):
            return sorted(os.listdir(root / relative))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        pass
    except OSError:
        if incomplete is not None:
            incomplete.add(relative)
    return []


def size(root, relative, incomplete):
    """Sum logical bytes without traversing links. Report areas with missing permissions."""
    try:
        info = checked(root, relative)
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return 0
    except OSError:
        incomplete.add(relative)
        return 0
    if stat.S_ISREG(info.st_mode):
        return info.st_size
    total = 0
    pending = [root / relative] if stat.S_ISDIR(info.st_mode) else []
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        item = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    except OSError:
                        incomplete.add(relative)
                        continue
                    if link(item) or item.st_dev != info.st_dev:
                        continue
                    if stat.S_ISREG(item.st_mode):
                        total += item.st_size
                    elif stat.S_ISDIR(item.st_mode):
                        pending.append(entry.path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            incomplete.add(relative)
    return total


class Candidate(NamedTuple):
    path: str
    identity: tuple
    size: int
    directory: bool


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def next_locked(root):
    return any(os.path.lexists(root / name) for name in LOCKS)


def candidates(root, incomplete=None):
    incomplete = set() if incomplete is None else incomplete
    paths = [(".pytest_cache/v/cache/" + name, False) for name in ("lastfailed", "nodeids", "stepwise")]
    if not next_locked(root):
        paths += [("web/tsconfig.tsbuildinfo", False), ("web/.next/cache/.tsbuildinfo", False)]
        for name in BUNDLERS:
            directory = "web/.next/cache/webpack/" + name
            paths.extend((directory + "/" + item, False) for item in children(root, directory, incomplete) if PACK.fullmatch(item))
    paths.extend(("build/" + name, True) for name in children(root, "build", incomplete) if STAGE.fullmatch(name))
    cutoff = time.time() - DAY
    found = []
    for relative, directory in paths:
        try:
            info = checked(root, relative)
            if info.st_mtime > cutoff:
                continue
            if directory:
                if not stat.S_ISDIR(info.st_mode) or os.listdir(root / relative):
                    continue
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                continue
            found.append(Candidate(relative, identity(info), 0 if directory else info.st_size, directory))
        except (FileNotFoundError, NotADirectoryError, ValueError):
            continue
        except OSError:
            incomplete.add(relative.split("/")[0])
    if not found:
        return []
    # A tracked (including staged) file is not an ignored file. Exit 1 means none matched.
    git = subprocess.run(["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
                         input=b"".join(os.fsencode(item.path) + b"\0" for item in found),
                         capture_output=True)
    if git.returncode not in (0, 1):
        raise RuntimeError("Git 제외 여부를 확인할 수 없습니다.")
    allowed = set(git.stdout.split(b"\0"))
    return [item for item in found if os.fsencode(item.path) in allowed]


def remove(root, item):
    """Recheck at deletion time. rmdir can only remove a still-empty stage."""
    if item.path.startswith("web/") and next_locked(root):
        return False
    with ExitStack() as opened:
        parent_fd = None
        target = root / item.path
        checked(root, item.path)
        if os.unlink in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            parent_fd = os.open(root, flags)
            opened.callback(os.close, parent_fd)
            for part in Path(item.path).parts[:-1]:
                parent_fd = os.open(part, flags, dir_fd=parent_fd)
                opened.callback(os.close, parent_fd)
            target = target.name
        info = os.stat(target, dir_fd=parent_fd, follow_symlinks=False)
        if link(info) or identity(info) != item.identity:
            return False
        operation = os.rmdir if item.directory else os.unlink
        operation(target, dir_fd=parent_fd)
    return True


def main(argv=None, *, root=ROOT):
    parser = argparse.ArgumentParser(description="개발 저장소 경로별 논리 용량과 24시간 이상 된 정리 후보를 표시합니다.")
    parser.add_argument("--apply", action="store_true", help="빌드·개발 서버 종료 후, 허용한 캐시 파일과 빈 임시 폴더만 정리")
    options = parser.parse_args(argv)
    print(f"작업 경로 {root} (MiB는 1,048,576바이트)")
    incomplete = set()
    for group, paths in GROUPS.items():
        amount = sum(size(root, name, incomplete) for name in paths)
        print(f"{amount / 2**20:10,.1f} MiB  {group} ({', '.join(paths)})")
    packages = [name for name in children(root, "extensions/vscode", incomplete) if name.lower().endswith(".vsix")]
    amount = sum(size(root, 'extensions/vscode/' + name, incomplete) for name in packages)
    print(f"{amount / 2**20:10,.1f} MiB  확장 VSIX 파일")
    plan = candidates(root, incomplete)
    if incomplete:
        print("일부 항목 집계 불가 (확인한 파일만 포함)  " + ", ".join(sorted(incomplete)))
    print(f"정리 후보 {len(plan)}개, 논리 용량 {sum(item.size for item in plan) / 2**20:,.1f} MiB")
    for area in sorted({item.path.split('/')[0] for item in plan}):
        subset = [item for item in plan if item.path.startswith(area + '/')]
        print(f"  {area}  {len(subset)}개  {sum(item.size for item in subset) / 2**20:,.1f} MiB")
    if options.apply:
        removed = removed_bytes = 0
        for item in plan:
            try:
                if remove(root, item):
                    removed += 1
                    removed_bytes += item.size
            except (OSError, ValueError):
                print(f"  변경·사용 중 또는 접근 불가로 보존  {item.path}")
        print(f"정리 {removed}개, 보존 {len(plan) - removed}개, 삭제한 논리 크기 {removed_bytes:,}바이트")
    print(f"파일시스템 여유 공간 {shutil.disk_usage(root).free / 2**30:,.1f} GiB")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        raise SystemExit(f"저장소 점검 중단: {error}") from error
