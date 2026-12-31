"""A private scratch tree owned by one offline verification, never a general cleanup command."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import mkdtemp
from xml.etree import ElementTree


def verified_cases(xml, modules):
    """A zero exit status alone does not establish that every requested file ran."""
    report = ElementTree.parse(xml)
    rows = report.findall(".//testcase")
    required = {Path(name).stem for name in modules}
    observed = {part for row in rows for part in row.get("classname", "").split(".")}
    problems = ("skipped", "failure", "error")
    if (not rows or not required or not required <= observed
            or any(row.find(tag) is not None for row in rows for tag in problems)
            or any(int(s.get(key, "0")) for s in report.iter("testsuite")
                   for key in ("skipped", "failures", "errors"))):
        raise ValueError("회귀시험이 누락되었거나 통과하지 못했습니다.")
    return len(rows)


def run_tests(project, media, root, modules):
    """Require every specified unit test module and keep pytest output in this attempt."""
    xml = root / "results.xml"
    files = [f"tests/unit/test_{name}.py" for name in modules]
    # Keep large disposable checkouts out of Spotlight's indexing queue.
    # Pytest empties --basetemp on entry, so neither spelling may pre-exist.
    temp = root / ("pytest.noindex" if sys.platform == "darwin" else "pytest")
    if not files or any(os.path.lexists(root / name) for name in ("pytest", "pytest.noindex")):
        raise ValueError("새 검사 경로와 시험 목록을 확인하세요.")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PYTHON"))}
    env.update(AUTOGRADE_SOURCE_TEST_KITS=str(media), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               PYTHONPATH=os.pathsep.join(map(str, (project, project / "src", project / "tests/integration"))))
    command = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short",
               "--basetemp", temp, "--junitxml", xml, *files]
    with (root / "tests.log").open("xb") as log:
        subprocess.run(command, cwd=project, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    return verified_cases(xml, files)


def _identity(info):
    return info.st_dev, info.st_ino, info.st_uid


def _discard(parent, name, expected, *, keep=()):
    # A validator can generate read-only course bundles and aliases. Never follow
    # a fixture link, chmod a file (it could have another name), or cross devices.
    if not shutil.rmtree.avoids_symlink_attacks:
        raise RuntimeError("이 시스템에서는 시험 폴더를 안전하게 정리할 수 없습니다.")
    current = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if _identity(current) != expected or not stat.S_ISDIR(current.st_mode):
        raise RuntimeError("시험 폴더가 교체되어 보존합니다.")
    first = True
    for _, _, _, descriptor in os.fwalk(name, dir_fd=parent, follow_symlinks=False,
                                       onerror=_propagate):
        meta = os.fstat(descriptor)
        if first and _identity(meta) != expected:
            raise RuntimeError("시험 폴더가 교체되어 보존합니다.")
        first = False
        if meta.st_dev != expected[0] or meta.st_uid != expected[2]:
            raise RuntimeError("시험 폴더의 파일 시스템 또는 소유자가 달라 보존합니다.")
        if not meta.st_mode & stat.S_IWUSR:
            os.fchmod(descriptor, meta.st_mode | stat.S_IWUSR)
    if first or _identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) != expected:
        raise RuntimeError("정리 직전 시험 폴더가 교체되어 보존합니다.")
    if not keep:
        shutil.rmtree(name, dir_fd=parent)
        return
    # A restored classroom can have TWO File Sharing handles. Check both
    # leaves before removing any siblings, including those in the first tree.
    current = ("server", "data", "workspaces")
    prior = ("previous", "data", "workspaces")
    if keep not in (current, prior, (current, prior), ("build",)):
        raise ValueError("시험용 채점 경로를 확인하세요.")
    paths = keep if keep == (current, prior) else (keep,)
    handles, protected = {}, {}
    try:
        def hold(base, part, path):
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=base)
            handles[path] = fd
            protected[path] = set()
            identity = _identity(os.fstat(fd))
            if identity[0] != expected[0] or identity[2] != expected[2] or (not path and identity != expected):
                raise RuntimeError("시험용 채점 폴더가 교체됐습니다.")

        hold(parent, name, ())
        for path in paths:
            for index, part in enumerate(path):
                base = path[:index]
                protected[base].add(part)
                hold(handles[base], part, path[:index + 1])
        if any(os.listdir(handles[path]) for path in paths):
            raise RuntimeError("채점 폴더가 비어 있지 않아 시험 자료를 보존합니다.")
        for path, fd in handles.items():
            if not protected[path]:
                continue
            for child in os.listdir(fd):
                if child not in protected[path]:
                    if stat.S_ISDIR(os.stat(child, dir_fd=fd, follow_symlinks=False).st_mode):
                        shutil.rmtree(child, dir_fd=fd)
                    else:
                        os.unlink(child, dir_fd=fd)
        if any(set(os.listdir(fd)) != protected[path] for path, fd in handles.items()):
            raise RuntimeError("시험용 채점 폴더 정리를 확인하세요.")
        return len(handles)
    finally:
        for fd in reversed(handles.values()):
            os.close(fd)


def _propagate(error):
    raise error


def _record(parent, name, data):
    raw = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    flags = os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_RDWR
    pending = f".{name}.part"
    with os.fdopen(os.open(pending, flags, 0o600, dir_fd=parent), "w+b") as report:
        expected = _identity(os.fstat(report.fileno()))

        def unchanged(entry):
            return _identity(os.stat(entry, dir_fd=parent, follow_symlinks=False)) == expected

        report.write(raw)
        report.flush()
        os.fsync(report.fileno())
        report.seek(0)
        if report.read() != raw or not unchanged(pending):
            raise RuntimeError("검사 기록을 다시 읽을 수 없어 시험 자료를 보존합니다.")
        # Publish complete bytes without ever replacing an existing result.
        os.link(pending, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        try:
            os.fsync(parent)
            if not unchanged(name) or not unchanged(pending):
                raise RuntimeError("검사 기록이 교체됐습니다.")
            os.unlink(pending, dir_fd=parent)
        except BaseException:
            if unchanged(name):
                os.unlink(name, dir_fd=parent)
            raise


def _available(output, parent):
    if _identity(output.lstat()) != _identity(os.fstat(parent)):
        raise RuntimeError("검사 기록 경로가 바뀌어 시험 자료를 보존합니다.")
    try:
        os.stat("summary.json", dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise FileExistsError("검사 기록 위치에 기존 파일이 있습니다.")


@contextmanager
def attempt(output, media, *, mac_grading=False, preserve_busy=False, mac_classroom=False):
    """Yield (scratch, report), keeping failed or interrupted runs for diagnosis.

    Only the new private child is eligible. A passed result must be durable
    before cleanup. A summary is published only after cleanup succeeds.
    """
    if mac_classroom and (mac_grading or not preserve_busy or sys.platform != "darwin"):
        raise ValueError("Mac 모의 수업 전용 정리 옵션을 확인하세요.")
    if (os.name != "posix" or not output.is_absolute()
            or output.resolve(strict=False) != output or output.is_relative_to(media.resolve())
            or output.name in ("", ".", "..")):
        raise ValueError("원본 밖의 실제 경로에 새 검사 폴더를 지정하세요.")
    output.mkdir(mode=0o700)
    parent = os.open(output, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        root = Path(mkdtemp(prefix="work-", dir=output))
        expected = _identity(root.lstat())
        result = {}
        yield root, result
        if ("scratch_removed" in result or "retained_empty_directories" in result or result.get("passed") is not True
                or result.get("production_approved") is not False):
            raise ValueError("평가판 검사에 통과하지 않아 작업 파일을 보존합니다.")
        _available(output, parent)
        _record(parent, "verified.json", result)
        _available(output, parent)
        keep = ()
        if preserve_busy:
            from scripts.maintenance.verified_builds import StillOpen, idle
            try:
                if mac_classroom:
                    if result.get("synthetic") is not True or result.get("local_https") is not True:
                        raise ValueError("Mac 합성 HTTPS 수업만 지원합니다.")
                    from scripts.maintenance.verified_builds import retained_classroom_dirs
                    keep = retained_classroom_dirs(root)
                else:
                    idle(root)
            except StillOpen:
                if _identity(root.lstat()) != expected:
                    raise RuntimeError("시험 폴더가 교체되어 보존합니다.")
                _available(output, parent)
                _record(parent, "summary.json", dict(result, scratch_removed=False, busy_scratch=True))
                return
            _available(output, parent)
        if mac_grading:
            from scripts.maintenance.verified_builds import retained_grader_dirs
            if sys.platform != "darwin" or result.get("synthetic") is not True:
                raise ValueError("Mac 합성 수업만 지원합니다.")
            keep = retained_grader_dirs(root, replacement=result.get("replacement_restore") is True)
            _available(output, parent)
        retained = _discard(parent, root.name, expected, keep=keep)
        cleanup = dict(scratch_removed=not keep)
        if keep:
            cleanup["retained_empty_directories"] = retained
        _record(parent, "summary.json", dict(result, **cleanup))
    finally:
        os.close(parent)
