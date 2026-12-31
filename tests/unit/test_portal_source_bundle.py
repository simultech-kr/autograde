"""Rehearse source review and isolated Git export in the disposable installation checkout."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from test_python_institution_kit import checkout, kit  # noqa: F401 -- synthetic historical server

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import portal_source_bundle as bundle
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX release workstations")


@pytest.fixture
def source(checkout, kit):
    root, selected, head = checkout
    extras = bundle.BUILD_FILES | {f"docs/operations/{name}.md" for name in kit.CURRENT_GUIDES}
    extras |= {f"config/deployment/institution-{name}.example.json" for name in kit.PROFILE_HASHES}
    for name in extras:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"build input {name}\n")
    (root / "README.md").write_text("changed source\n")
    (root / "src/autograde/unreviewed.py").write_bytes(b"private")
    (root / "config/deployment/institution-production.json").write_bytes(b"private")
    return root, selected, extras, head


def test_inspection_reports_unlisted_web_dependency_without_adding_or_disclosing_it(source):
    root = source[0]
    importer = root / "web/src/features/CourseNotice.tsx"
    importer.write_text('import "./not-selected.css?secret";')
    (importer.parent / "not-selected.css").write_text("private")
    with pytest.raises(ValueError, match="CourseNotice.tsx → ./not-selected.css") as failure:
        bundle.inspect(root)
    assert not any(text in str(failure.value) for text in ("private", "secret", str(root), "Traceback"))


COURSE_BOARD = {
    "src/autograde/instructor_trial.py": "from .instructor_trial import render",
    "src/autograde/instructor_course_board.py": "from .instructor_course_board import live",
    "src/autograde/instructor_course_board_browser.py": "from .instructor_course_board_browser import SCRIPT_TAG",
}


def _board_imports(root, statements):
    with (root / "src/autograde/instructor_web.py").open("a") as importer:
        importer.write("\n" + "\n".join(statements) + "\n")


def test_uncommitted_course_board_is_complete_and_stable_after_checkout(source, kit, tmp_path):
    root, selected, extras, _ = source
    before = kit.TRIAL_FILES.copy()
    index = root / ".git/index"
    saved = index.read_bytes()
    _board_imports(root, COURSE_BOARD.values())
    for name in COURSE_BOARD:
        (root / name).write_text("# reviewed " + name)
    (root / "src/autograde/instructor_course_board_private.py").write_text("private")
    inventory, sources = bundle.inspect(root)
    assert set(inventory["inputs"]["installation"]) == selected | COURSE_BOARD.keys()
    assert set(sources) == selected | extras | COURSE_BOARD.keys()
    for name in COURSE_BOARD:
        assert sources[name] == (root / name).read_bytes()
    # create also checks the synthetic checkout where the modules are tracked.
    bundle.create(root, tmp_path / "trial.bundle", inventory["inputs_sha256"])
    assert index.read_bytes() == saved and kit.TRIAL_FILES == before
    (root / "src/autograde/instructor_trial.py").write_text("# edited")
    with pytest.raises(ValueError, match="승인"):
        bundle.create(root, tmp_path / "changed.bundle", inventory["inputs_sha256"])
    assert not (tmp_path / "changed.bundle").exists()


@pytest.mark.parametrize("missing", sorted(COURSE_BOARD))
def test_partial_or_missing_course_board_is_rejected(source, missing):
    root = source[0]
    _board_imports(root, [COURSE_BOARD[missing]])
    with pytest.raises(ValueError, match="수업 현황") as absent:
        bundle.inspect(root)
    assert all(name in str(absent.value) for name in COURSE_BOARD)
    for name in COURSE_BOARD.keys() - {missing}:
        (root / name).write_bytes(b"fixture")
    with pytest.raises(ValueError, match="수업 현황") as incomplete:
        bundle.inspect(root)
    assert missing in str(incomplete.value) and str(root) not in str(incomplete.value)


def test_older_bundle_requires_no_board_but_mixed_files_are_not_silently_ignored(source):
    root, selected, _, _ = source
    inventory, _ = bundle.inspect(root)
    assert set(inventory["inputs"]["installation"]) == selected
    assert not set(selected).intersection(COURSE_BOARD)
    extra = root / "src/autograde/instructor_course_board.py"
    extra.write_bytes(b"fixture")
    with pytest.raises(ValueError, match="수업 현황"):
        bundle.inspect(root)
    extra.unlink()
    assert bundle.inspect(root)[0] == inventory


def test_trial_download_requires_its_new_dependencies_but_earlier_board_still_loads(source):
    root, selected, _, _ = source
    _board_imports(root, COURSE_BOARD.values())
    for name in COURSE_BOARD:
        (root / name).write_text("# original board")
    initial, _ = bundle.inspect(root)
    assert set(initial["inputs"]["installation"]) == selected | COURSE_BOARD.keys()

    # The original guide used the same path. The new guide imports its materials
    # and the new download handler lazily, so the package must contain both.
    (root / "src/autograde/instructor_trial.py").write_text("from .instructor_trial_files import STUDENTS")
    with pytest.raises(ValueError):
        bundle.inspect(root)
    _board_imports(root, ["from .instructor_trial_pack import download"])
    additions = {"src/autograde/instructor_trial_pack.py", "src/autograde/instructor_trial_files.py"}
    for name in additions:
        (root / name).write_text("# trial download")
    updated, _ = bundle.inspect(root)
    assert set(updated["inputs"]["installation"]) == selected | COURSE_BOARD.keys() | additions
    assert updated["inputs_sha256"] != initial["inputs_sha256"]
    for name in additions:
        (root / name).unlink()
        with pytest.raises(ValueError):
            bundle.inspect(root)
        (root / name).write_text("# trial download")


def test_clean_root_commit_stable_across_locations_ignores_hook_history_and_git_environment(
        source, monkeypatch, tmp_path):
    root, selected, extras, head = source
    hook = root / ".git/hooks/post-index-change"
    hook.write_text('#!/bin/sh\ntouch "unexpected-hook"\n')
    hook.chmod(0o700)
    protected = {p: p.read_bytes() for p in [root / ".git" / name for name in ("config", "HEAD", "index")]}
    with monkeypatch.context() as env:
        env.setenv("GIT_DIR", str(root / ".git"))
        env.setenv("GIT_WORK_TREE", str(root))
        env.setenv("GIT_TEMPLATE_DIR", str(root / ".git"))
        env.setenv("GIT_AUTHOR_NAME", "Private Name")
        env.setenv("GIT_INDEX_FILE", str(tmp_path / "other"))
        env.setenv("GIT_OBJECT_DIRECTORY", str(tmp_path / "objects"))
        env.setenv("GIT_CONFIG_COUNT", "1")
        env.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
        env.setenv("GIT_CONFIG_VALUE_0", str(hook.parent))
        env.setenv("GIT_COMMITTER_DATE", "invalid")
        inventory, _ = bundle.inspect(root)
        assert set(inventory["inputs"]["installation"]) == selected
        assert set(inventory["inputs"]["build"]) == extras
        assert "docs/operations/rubric-workflow.md" in inventory["inputs"]["build"]
        pin = inventory["inputs_sha256"]
        assert pin == sha256(json.dumps(inventory["inputs"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        output = tmp_path / "수업 자료.bundle"
        result = bundle.create(root, output, pin)
        second = bundle.create(root, tmp_path / "again.bundle", pin)
    assert result["source_commit"] == second["source_commit"] != head
    assert result["synthetic_snapshot"] and not result["production_approved"]
    assert result["bundle_sha256"] == sha256(output.read_bytes()).hexdigest()
    assert output.stat().st_mode & 0o777 == 0o600
    assert not (root / "unexpected-hook").exists() and not (tmp_path / "other").exists()
    assert all(path.read_bytes() == before for path, before in protected.items())
    clone = tmp_path / "clean"
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false",
                    "clone", "--template=", "--quiet", output, clone], check=True)
    assert bundle._git(clone, "status", "--porcelain") == b""
    assert bundle._git(clone, "rev-list", "--all").strip().decode() == result["source_commit"]
    assert b"Private Name" not in bundle._git(clone, "cat-file", "commit", "HEAD")
    assert set(bundle._git(clone, "ls-files").decode().splitlines()) == selected | extras
    assert (clone / "README.md").read_text() == "changed source\n"
    assert bundle.inspect(clone)[0] == inventory


@pytest.mark.parametrize("name", ["README.md", "scripts/portal_installer/start.html",
                                  "docs/operations/google-classroom.md", "docs/operations/rubric-workflow.md"])
def test_source_and_build_changes_revoke_review(source, name, tmp_path):
    root = source[0]
    pin = bundle.inspect(root)[0]["inputs_sha256"]
    (root / name).write_text("changed")
    output = tmp_path / "new.bundle"
    with pytest.raises(ValueError, match="승인"):
        bundle.create(root, output, pin)
    assert not output.exists()


def test_rechecks_before_publishing_and_refuses_existing_or_linked_destinations(source, tmp_path, monkeypatch):
    root = source[0]
    pin = bundle.inspect(root)[0]["inputs_sha256"]
    protected = tmp_path / "prior.bundle"
    protected.write_bytes(b"original")
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path, target_is_directory=True)
    for path in (protected, alias / "hidden.bundle", root / ".git/source.bundle"):
        with pytest.raises(ValueError):
            bundle.create(root, path, pin)
    assert protected.read_bytes() == b"original"
    original = bundle._write_bundle

    def concurrent_edit(*args):
        result = original(*args)
        (root / "scripts/pack_portal_trial.py").write_text("concurrent change")
        return result

    monkeypatch.setattr(bundle, "_write_bundle", concurrent_edit)
    output = tmp_path / "changed.bundle"
    with pytest.raises(ValueError, match="제작 도중"):
        bundle.create(root, output, pin)
    assert not output.exists()


@pytest.mark.parametrize("fault", ["private-key", "link", "hardlink"])
def test_never_exports_private_key_or_shared_build_input(source, tmp_path, fault):
    root = source[0]
    target = root / "scripts/portal_installer/start.html"
    if fault == "private-key":
        target.write_bytes(b"-----BEGIN " + b"PRIVATE KEY-----")
    elif fault == "link":
        target.unlink()
        target.symlink_to(root / "README.md")
    else:
        os.link(target, tmp_path / "second")
    with pytest.raises(ValueError):
        bundle.inspect(root)


@pytest.mark.parametrize("args", [[], ["--output", "out"], ["--expected-inputs-sha256", "a" * 64],
                                  ["--inspect", "--output", "out"],
                                  ["--expected-inputs-sha256", "bad", "--output", "out"]])
def test_command_requires_independent_approval_for_writes(args):
    with pytest.raises(SystemExit) as failure:
        bundle.main(args)
    assert failure.value.code == 2
