"""Remove only redundant, verified Mac trial expansions. Never follow links or extract archives."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
APP = "Autograde IDE.app"
AGE = 24 * 60 * 60
# Reviewed historical trial paths only. The unversioned IDE, .28 and .34 are
# documentation inputs. No discovery of arbitrary .app directories.
OLD = {
    "0.5.29": "e6670b4115ee9385358c80f081b68528f769807d9ab79a05e504e03f550ca859",
    "0.5.31": "3155c43b03e8661d7cda88dfebc87a2712ed0f8584069ad42a65adfd7701b151",
    "0.5.32": "3d9a94b37c6f0fffff2bfbf4acd5a0063071602c2751a8c52bff9e85e7797ebd",
    "0.5.33": "65fd6f5c1233b15afaed6e48cc2988be36ab7ba5c3869eb1c2610143f0283d6d",
    "mac-proof-93": "56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054",
    "teaching-32": "c1db6c31bc7682b5e39fb62302c8bc164fa521e0719b2fda0ed1e12baf8a9b9f",
}
TRIAL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_nlink, s.st_mtime_ns, s.st_ctime_ns)


def regular(path, limit, cutoff):
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == os.getuid() and
            0 < s.st_size <= limit and s.st_mtime <= cutoff and path.resolve(strict=True) == path, "기록 확인 필요")
    return stamp(s)


def check_receipts(gui, rotation):
    """Require both complete records published by check-python-mac-trial."""
    version = gui["version"]
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "앱 버전 확인 필요")
    expected_gui = dict(version=version, arch="arm64", signature="ad-hoc", archiveSha256=gui["archiveSha256"],
                        loopback_launch=True, workspace_trust_control=True, concurrent_launch_blocked=True,
                        normal_exit_cleanup=True, early_finish_blocked=True)
    expected_rotation = dict(extension=version, platform="macOS", client="bundled-node", graphical=False,
                             synthetic=True, students=2, clean_exits=2, fresh_claims=4, saved_versions_each=2,
                             same_session_account_switch_blocked=True, duplicate_launch_blocked=True,
                             interrupted_launcher_recovered=True, killed_client_cleaned=True,
                             restored_latest_each=True, cold_material_downloads=4, export_preserved=True)
    for actual, expected in ((gui, expected_gui), (rotation, expected_rotation)):
        require(actual == expected and all(type(actual[k]) is type(v) for k, v in expected.items()),
                "시험 기록 불일치")


def folder(root, path):
    here = root
    for part in path.relative_to(root).parts:
        require(part not in ("..", "."), "경로 오류")
        here /= part
        s = here.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_dev == root.stat().st_dev and s.st_uid == os.getuid()
                and not here.is_mount(), "연결·소유자 확인 필요")


def protected_check(root, target):
    folder(root, target)
    require(not any(os.path.lexists(target.parent / name) for name in (".keep", ".building")), "보존 표시")
    rel = str(target.relative_to(root))
    git = ["git", "-C", str(root)]
    ignored = subprocess.run([*git, "check-ignore", "-q", "--", rel], capture_output=True)
    tracked = subprocess.run([*git, "ls-files", "-z", "--", rel], capture_output=True)
    require(ignored.returncode == tracked.returncode == 0 and not tracked.stdout, "Git 보호 경로")


def approved(root, path, cutoff):
    target = path / APP
    protected_check(root, target)
    legacy = path.parent == root / "build/python-class-demo"
    require((legacy and path.name in OLD) or (path.parent == root / "build/ide-trials" and
            TRIAL.fullmatch(path.name)), "관리 범위 밖")
    version = {"mac-proof-93": "0.5.34", "teaching-32": "0.5.32"}.get(path.name, path.name) if legacy else None
    archive = path / (f"Autograde-IDE-{version}-macOS-arm64.zip"
                      if version in ("0.5.29", "0.5.31", "0.5.32") and path.name == version else APP + ".zip")
    files = {}

    def read(source, limit=65536):
        files[source] = regular(source, limit, cutoff)
        return source.read_text(encoding="utf-8")

    if path.name == "teaching-32" and legacy:
        result = json.loads(read(path / "acceptance.json"))["checks"]["mac"]["student_rotation"]
    elif not legacy or path.name == "mac-proof-93":
        result = json.loads(read(path / "qa/seat-rotation.json"))
        gui = json.loads(read(path / "qa/mac_graphical.json"))
        if not legacy:
            check_receipts(gui, result)
        require(gui["normal_exit_cleanup"] is True and gui["loopback_launch"] is True, "실행 시험 확인 필요")
        version = gui["version"]
    else:
        result = json.loads(read(path / "seat-rotation.json"))
    require(result["extension"] == version and result["synthetic"] is True and result["platform"] == "macOS"
            and result["students"] == 2 and result["duplicate_launch_blocked"] is True
            and result["killed_client_cleaned"] is True and result["same_session_account_switch_blocked"] is True
            and result["clean_exits"] == 2 and result["restored_latest_each"] is True
            and result["export_preserved"] is True and result["interrupted_launcher_recovered"] is True,
            "교대 시험 확인 필요")
    files[archive] = regular(archive, 2 << 30, cutoff)
    sidecar = path / ("SHA256SUMS" if legacy and path.name != "mac-proof-93" else archive.name + ".sha256")
    pins = [row[:64] for row in read(sidecar).splitlines() if row[64:] == "  " + archive.name]
    expected = OLD[path.name] if legacy else gui["archiveSha256"]
    require(pins == [expected] and re.fullmatch("[a-f0-9]{64}", expected), "ZIP 확인값 불일치")
    return archive, expected, files


class StillOpen(ValueError):
    """A positive match, distinct from an unavailable file listing."""


def _open_names(path):
    # Do not infer inactivity from a stale PID. Only a successful enumeration
    # of open files for the current user can qualify a Mac app for removal.
    result = subprocess.run(["/usr/sbin/lsof", "-nP", "-u", str(os.getuid()), "-Fn"],
                            capture_output=True, timeout=30)
    require(result.returncode == 0 and not result.stderr and b"\nn/" in result.stdout,
            "열린 파일 확인 불가")
    prefix = b"n" + os.fsencode(path)
    return {row[len(prefix):] for row in result.stdout.splitlines()
            if row == prefix or row.startswith(prefix + b"/")}


def _probe_until_free(path, attempts):
    for probe in range(attempts):
        if not _open_names(path):
            return
        if probe + 1 < attempts:
            time.sleep(1)
    raise StillOpen("사용 중")


def idle(path):
    # The OS can open a ZIP between an earlier wait and committing the
    # verification receipt. Only a confirmed open handle merits a retry.
    _probe_until_free(path, 2)


def wait_idle(path):
    """Give short-lived GUI helpers time to release a verified trial, never kill them."""
    _probe_until_free(path, 16)


def retained_classroom_dirs(path):
    """Docker Desktop can keep the deleted HTTPS grading paths open.

    Limit this case to one synthetic class whose TemporaryDirectory has
    already removed all session contents. The caller checks emptiness again
    through a directory descriptor before removing any sibling.
    """
    # Next.js helpers sometimes release the web build several seconds after
    # the HTTPS trial exits. Recheck all handles on each pass, as for grading.
    attempts = 16
    for retry in range(attempts):
        names = _open_names(path)
        if not names:
            return ()
        sessions = {p for p in names if re.fullmatch(rb"/build/tls-class-[a-z0-9_]{8}", p)}
        if len(sessions) == 1 and b"/build" in names:
            folder = next(iter(sessions))
            mount = folder + b"/data/workspaces"
            allowed = {b"", b"/build", folder, folder + b"/data", mount}
            if mount in names and all(p in allowed or p.startswith(mount + b"/") for p in names):
                return ("build",)
        if retry + 1 < attempts:
            time.sleep(1)
    raise StillOpen("사용 중")


def retained_grader_dirs(path, *, replacement=False):
    """Mac file sharing can retain handles to an already empty grading mount.

    Only the fresh installation trial may call this. Never grant an exception
    for an editor, database, log or any other open file in the installation.
    """
    servers = ("server", "previous") if replacement else ("server",)
    for retry in range(16):
        names = _open_names(path)
        if not names:
            return ()
        remaining = names - {b""}
        branches = []
        for server in servers:
            root = b"/" + server.encode("ascii")
            mount = root + b"/data/workspaces"
            if mount in names:
                remaining -= {root, root + b"/data", mount}
                remaining = {n for n in remaining if not n.startswith(mount + b"/")}
                branches.append((server, "data", "workspaces"))
        if branches and not remaining:
            return branches[0] if len(branches) == 1 else tuple(branches)
        if retry == 15:
            raise StillOpen("사용 중")
        time.sleep(1)


def check_metadata(path):
    # ditto recreates OS provenance. Preserve user tags, comments, resource
    # forks and unknown metadata. -s checks symlinks themselves.
    if sys.platform == "darwin":
        result = subprocess.run(["/usr/bin/xattr", "-rs", str(path)], capture_output=True, timeout=60)
        require(result.returncode == 0 and not result.stderr and
                all(row.startswith(os.fsencode(path)) and row.partition(b": ")[2] == b"com.apple.provenance"
                    for row in result.stdout.splitlines()), "추가 메타데이터 확인 필요")


DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY if os.name == "posix" else 0


def walk(parent, name, key, *, bottom_up, snapshot):
    # fwalk can still try to open an alias to a directory after its target
    # has been removed. Never enter an alias, even when it resolves locally.
    fd = os.open(name, DIRECTORY, dir_fd=parent)
    try:
        if bottom_up:
            require(stamp(os.fstat(fd))[:2] == snapshot[key][:2], "폴더 변경")
        names = os.listdir(fd)
        if not bottom_up:
            yield key, names, fd
        for child in names:
            info = os.stat(child, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                require(info.st_dev == os.fstat(fd).st_dev, "다른 볼륨")
                yield from walk(fd, child, key + "/" + child, bottom_up=bottom_up, snapshot=snapshot)
        if bottom_up:
            yield key, names, fd
    finally:
        os.close(fd)


def matches_mode(archived, actual):
    # On macOS ditto -x under our private umask (077) recreates 0755
    # framework symlinks as 0700. Link text and final location must still
    # match, and the second pass compares the original on-disk mode exactly.
    return archived == actual or (
        sys.platform == "darwin" and archived == (stat.S_IFLNK | 0o755)
        and actual == (stat.S_IFLNK | 0o700)
    )


def inspect_tree(target, cutoff, archive=None, previous=None, *, kit=None):
    """Compare the entire tree, or match every identity again before removal."""
    snapshot = {}
    total = 0
    device = target.lstat().st_dev
    require(stat.S_ISDIR(target.lstat().st_mode), "앱 경로 변경")
    members = {}
    top = kit or APP
    if archive:
        for entry in archive.infolist():
            name = entry.filename.rstrip("/")
            if kit:
                # Ubuntu kits have only direct regular files and no root entry.
                require(name == entry.filename and name.startswith(kit + "/") and name.count("/") == 1
                        and stat.S_ISREG(entry.external_attr >> 16), "설치본 구조 불일치")
            if name == "__MACOSX" or name.startswith("__MACOSX/"):
                continue
            require(name not in members and (name == top or name.startswith(top + "/"))
                    and all(part not in ("", ".", "..") for part in name.split("/")), "ZIP 경로 불일치")
            members[name] = entry
    for parent, names, fd in walk(None, target, top, bottom_up=False, snapshot=None):
        for name in (["."] if parent == top else []) + names:
            key = parent if name == "." else parent + "/" + name
            s = os.stat(name, dir_fd=fd, follow_symlinks=False)
            require(s.st_dev == device and s.st_uid == os.getuid() and s.st_mtime <= cutoff,
                    "최근 파일 또는 다른 볼륨")
            require(stat.S_ISDIR(s.st_mode) or (s.st_nlink == 1 and
                    (stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode))), "추가 연결·특수 파일")
            snapshot[key] = stamp(s)
            if previous is not None:
                require(snapshot[key] == previous.get(key), "검사 후 변경")
                continue
            if kit and key == top:
                require(members and s.st_mode == (stat.S_IFDIR | 0o700), "전용 설치본 폴더 확인 필요")
                continue
            entry = members.pop(key, None)
            require(entry is not None and matches_mode(entry.external_attr >> 16, s.st_mode), "파일 목록·권한 불일치")
            if stat.S_ISDIR(s.st_mode):
                require(entry.is_dir(), "폴더 불일치")
            elif stat.S_ISLNK(s.st_mode):
                link = os.readlink(name, dir_fd=fd)
                require(entry.file_size <= 4096 and not os.path.isabs(link) and archive.read(entry) == os.fsencode(link)
                        and (target.parent / parent / link).resolve(strict=True).is_relative_to(target), "링크 불일치")
            else:
                require(entry.file_size == s.st_size, "파일 크기 불일치")
                with archive.open(entry) as original, os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as local:
                    require(stamp(os.fstat(local.fileno())) == snapshot[key], "파일 변경")
                    while chunk := original.read(1 << 20):
                        require(local.read(len(chunk)) == chunk, "내용 불일치")
                    require(not local.read(1), "파일 변경")
                total += s.st_size
    require(not members and (previous is None or len(snapshot) == len(previous)), "누락된 파일")
    return snapshot, total


def discard(target, snapshot):
    """Unlink approved leaves only, never recursively remove unexpected files."""
    top = target.name
    parent = os.open(target.parent, DIRECTORY)
    try:
        for base, names, fd in walk(parent, target.name, top, bottom_up=True, snapshot=snapshot):
            for name in names:
                s = os.stat(name, dir_fd=fd, follow_symlinks=False)
                expected = snapshot[base + "/" + name]
                if stat.S_ISDIR(s.st_mode):
                    require(stamp(s)[:2] == expected[:2], "폴더 변경")
                    os.rmdir(name, dir_fd=fd)
                else:
                    require(stamp(s) == expected, "파일 변경")
                    os.unlink(name, dir_fd=fd)
        require(stamp(os.stat(target.name, dir_fd=parent, follow_symlinks=False))[:2] == snapshot[top][:2], "폴더 변경")
        os.rmdir(target.name, dir_fd=parent)
    finally:
        os.close(parent)


class ReviewRequired(RuntimeError):
    """An isolated copy may contain unremoved files. Never retry blindly."""


def retire(target, snapshot, markers, cutoff, *, kit=None):
    # Isolate this copy in one rename, never overwriting a new build.
    require(kit is None or TRIAL.fullmatch(kit), "설치본 이름 확인 필요")
    scratch = Path(tempfile.mkdtemp(prefix=".retiring-", dir=target.parent))
    top = kit or APP
    staged = scratch / top
    try:
        target.rename(staged)
    except BaseException:
        scratch.rmdir()
        raise
    try:
        state = stamp(staged.lstat())
        # Renaming changes ctime only on the top directory.
        require(state[:-1] == snapshot[top][:-1], "폴더 변경")
        snapshot[top] = state
        inspect_tree(staged, cutoff, previous=snapshot, kit=kit)
        check_metadata(staged)
        idle(staged)
        for marker, expected in markers.items():
            require(regular(marker, 2 << 30, cutoff) == expected, "기록 변경")
        require(not any(os.path.lexists(target.parent / flag) for flag in (".keep", ".building")), "보존 표시")
        discard(staged, snapshot)
        scratch.rmdir()
    except Exception as error:
        raise ReviewRequired(scratch.name) from error


@contextlib.contextmanager
def exclusive(path):
    import fcntl
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def process(root, path, apply, now, *, completed_pin=None):
    # The only immediate removal is the app just tested by this process,
    # under the dedicated scratch root. Old unattended candidates wait a day.
    if completed_pin is not None:
        require(path.parent == root / "build/ide-trials", "관리 범위 밖")
    cutoff = now if completed_pin is not None else now - AGE
    archive, expected, markers = approved(root, path, cutoff)
    require(completed_pin is None or completed_pin == expected, "시험 대상 변경")
    target = path / APP
    idle(target)
    check_metadata(target)
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "ZIP 손상")
        with zipfile.ZipFile(stream) as bundle:
            snapshot, total = inspect_tree(target, cutoff, bundle)
    if apply:
        inspect_tree(target, cutoff, previous=snapshot)
        require(approved(root, path, cutoff) == (archive, expected, markers), "검증 기록 변경")
        idle(target)
        retire(target, snapshot, markers, cutoff)
    return total


def after_trial(root, archive, output, pin):
    """Run only for the explicit scratch layout, after successful publication."""
    path = archive.absolute().parent
    if (path.parent != root / "build/ide-trials" or archive.name != APP + ".zip"
            or output.absolute() != path / "qa" or not TRIAL.fullmatch(path.name)):
        return None
    folder(root, path)
    with exclusive(path):
        return process(root, path, True, time.time(), completed_pin=pin)


def sweep(root, apply=False):
    require(root.resolve(strict=True) == root, "실제 저장소 경로 필요")
    paths = [root / "build/python-class-demo" / name for name in OLD]
    base = root / "build/ide-trials"
    if os.path.lexists(base):
        folder(root, base)
        paths.extend(p for p in sorted(base.iterdir()) if TRIAL.fullmatch(p.name))
    rows = []
    for path in paths:
        if not os.path.lexists(path / APP):
            continue
        try:
            folder(root, path)
            with exclusive(path):
                size = process(root, path, apply, time.time())
            row = dict(trial=path.name, status="removed" if apply else "verified", bytes=size)
        except ReviewRequired as exc:
            row = dict(trial=path.name, status="review_required", folder=str(exc))
        except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
            row = dict(trial=path.name, status="retained", reason=str(exc) if type(exc) is ValueError else type(exc).__name__)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="완료한 Mac 시험의 ZIP과 일치하는 임시 앱만 정리합니다.")
    parser.add_argument("--apply", action="store_true", help="검증된 풀린 앱만 삭제합니다.")
    options = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0:
        parser.error("Mac의 일반 계정으로 실행하세요.")
    sweep(ROOT, options.apply)
