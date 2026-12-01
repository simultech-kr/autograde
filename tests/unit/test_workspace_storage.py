import importlib.util
import os
from pathlib import Path
import subprocess
import time

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "scripts/maintenance/workspace_storage.py"
SPEC = importlib.util.spec_from_file_location("workspace_storage", SOURCE)
storage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(storage)
PACK = "web/.next/cache/webpack/server-production/0.pack"


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    (root / ".gitignore").write_text("build/\n.next/\n*.tsbuildinfo\n.pytest_cache/\n", encoding="utf-8")
    return root


def old(path):
    previous = time.time() - 3 * storage.DAY
    os.utime(path, (previous, previous))
    return path


def file(root, name, content=b"test"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return old(path)


def test_dry_run_and_apply_retain_data_dependencies_in_use_and_explicitly_tracked_cache(checkout, capsys):
    pack = file(checkout, PACK)
    state = file(checkout, ".pytest_cache/v/cache/nodeids")
    tracked = file(checkout, "web/.next/cache/webpack/client-production/index.pack")
    subprocess.run(["git", "-C", str(checkout), "add", "-f", tracked.relative_to(checkout).as_posix()], check=True)
    retained_paths = ["web/.next/cache/webpack/server-production/student.zip", "web/.next/server/pages.js",
                      "build/autograde-extension-r98765/previous-out/source.js",
                      "dist/ide.zip", ".cache/code-oss/build-checkpoint.json",
                      "web/node_modules/library/index.js", "student_roster.csv"]
    retained = [file(checkout, name) for name in retained_paths]
    empty_stage = checkout / "build/autograde-extension-A123bC"
    empty_stage.mkdir()
    old(empty_stage)
    recent = file(checkout, "web/tsconfig.tsbuildinfo")
    os.utime(recent)
    assert {c.path for c in storage.candidates(checkout)} == {PACK, state.relative_to(checkout).as_posix(),
                                                               empty_stage.relative_to(checkout).as_posix()}
    storage.main([], root=checkout)
    assert all(p.exists() for p in (pack, state, empty_stage))
    assert "정리 후보 3개" in capsys.readouterr().out
    storage.main(["--apply"], root=checkout)
    assert "삭제한 논리 크기 8바이트" in capsys.readouterr().out
    assert all(not p.exists() for p in (pack, state, empty_stage))
    assert all(p.is_file() for p in [tracked, recent, *retained])
    assert storage.candidates(checkout) == []


def test_lock_or_changed_file_prevents_cleanup(checkout):
    pack = file(checkout, PACK)
    original, = storage.candidates(checkout)
    lock = file(checkout, "web/.next/dev/lock")
    assert storage.candidates(checkout) == []
    assert not storage.remove(checkout, original)
    lock.unlink()
    pack.write_bytes(b"changed")
    assert not storage.remove(checkout, original)
    assert pack.read_bytes() == b"changed"


def test_file_links_and_linked_parent_are_protected(checkout):
    target = file(checkout.parent, "external/answer")
    for outside in (target, "../external/answer"):
        with pytest.raises(ValueError):
            storage.checked(checkout, outside)
    hard = checkout / PACK
    hard.parent.mkdir(parents=True)
    os.link(target, hard)
    assert not storage.candidates(checkout)
    hard.unlink()
    target_dir = checkout.parent / "other"
    sentinel = file(target_dir, "1.pack")
    directory = checkout / "web/.next/cache/webpack/client-production"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(directory), str(target_dir)], check=True, capture_output=True)
    else:
        directory.symlink_to(target_dir, target_is_directory=True)
        hard.symlink_to(target)
    assert storage.size(checkout, directory.relative_to(checkout), set()) == 0
    storage.main(["--apply"], root=checkout)
    assert sentinel.is_file() and target.is_file()

def test_unreadable_subdirectory_is_reported_without_losing_other_sizes(checkout, monkeypatch, capsys):
    cache = file(checkout, ".cache/good")
    hidden = file(checkout, ".cache/private/child").parent
    scan = os.scandir

    def deny_hidden(path):
        if Path(path) == hidden:
            raise PermissionError
        return scan(path)

    monkeypatch.setattr(os, "scandir", deny_hidden)
    incomplete = set()
    assert storage.size(checkout, ".cache", incomplete) == cache.stat().st_size
    assert incomplete == {".cache"}
    storage.main([], root=checkout)
    output = capsys.readouterr().out
    assert "Git 메타데이터" in output
    assert "일부 항목 집계 불가" in output
    assert "파일시스템 여유 공간" in output
