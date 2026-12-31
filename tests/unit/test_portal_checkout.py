"""Checkout contracts. Use only disposable Git data and synthetic test reports."""

import hashlib
import json
import os
import signal
import stat
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock
from xml.etree import ElementTree as ET

import pytest

from scripts import check_portal_checkout as checkout
from scripts.portal_browser_smoke import CHECKS, RECORD_SHOTS, RECORD_VIEWS

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX checkout runner")


def git(folder, *args, stdin=None):
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", folder, *args],
        input=stdin,
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    # No inherited index, templates, credentials, signing or global hooks.
    base = tmp_path.resolve()
    home = base / "home"
    home.mkdir()
    for key in tuple(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    for key, value in {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CEILING_DIRECTORIES": str(base),
        "GIT_TERMINAL_PROMPT": "0",
    }.items():
        monkeypatch.setenv(key, value)
    root = base / "source"
    root.mkdir()
    git(root, "init", "--quiet", "--template=")
    git(root, "config", "--local", "core.hooksPath", os.devnull)
    for name in checkout.REQUIRED | {"optional.txt"}:
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b"sample\n")
    (root / ".gitignore").write_text("*.local\nbuild/\n")
    git(root, "add", "--all")
    # A private synthetic HEAD, without invoking hooks or touching a real branch.
    tree = git(root, "write-tree")
    base_id = git(
        root,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit-tree",
        tree,
        "-m",
        "fixture",
    )
    git(root, "update-ref", "--no-deref", "HEAD", base_id)
    return root


def test_clean_and_explicit_worktree_preserve_index_and_exclude_ignored_files(
    repo, tmp_path
):
    (repo / "private.local").write_bytes(b"excluded")
    original = git(repo, "rev-parse", "HEAD")
    head, dirty, names = checkout.candidate(repo, False)
    assert head == original and not dirty
    assert names == checkout.REQUIRED | {".gitignore", "optional.txt"}

    (repo / "README.md").write_bytes(b"staged")
    git(repo, "add", "README.md")
    (repo / "README.md").write_bytes(b"newer on disk")
    (repo / "optional.txt").unlink()
    (repo / "new file.txt").write_bytes(b"new")
    index = (repo / ".git/index").read_bytes()
    with pytest.raises(checkout.Failed, match="--worktree"):
        checkout.candidate(repo, False)
    head, dirty, names = checkout.candidate(repo, True)
    assert head == original and dirty
    assert names == checkout.REQUIRED | {".gitignore", "new file.txt"}
    dest = tmp_path.resolve() / "copy"
    checkout.copy_inputs(repo, dest, names)
    assert (dest / "README.md").read_bytes() == b"newer on disk"
    assert not (dest / "private.local").exists() and not (dest / ".git").exists()
    assert (repo / ".git/index").read_bytes() == index
    assert git(repo, "rev-parse", "HEAD") == original


@pytest.mark.parametrize("issue", ["required", "sync", "unmerged"])
def test_worktree_still_refuses_missing_inputs_and_conflicts(repo, issue):
    if issue == "required":
        (repo / "web/package-lock.json").unlink()
    elif issue == "sync":
        (repo / "source.sync-conflict-20260801-123456-XYZ.py").touch()
    else:
        entry = git(repo, "rev-parse", "HEAD:README.md")
        git(
            repo,
            "update-index",
            "--index-info",
            stdin=f"0 {'0' * len(entry)}\tREADME.md\n100644 {entry} 1\tREADME.md\n",
        )
        assert git(repo, "ls-files", "-u")
    with pytest.raises(checkout.Failed):
        checkout.candidate(repo, True)


@pytest.mark.parametrize("link", ["file", "directory"])
def test_copy_rejects_links_even_through_parents(tmp_path, link):
    base = tmp_path.resolve()
    source = base / "source"
    source.mkdir()
    outside = base / "outside"
    outside.mkdir()
    (outside / "private").write_bytes(b"outside")
    if link == "file":
        (source / "linked").symlink_to(outside / "private")
        name = "linked"
    else:
        (source / "linked").symlink_to(outside, target_is_directory=True)
        name = "linked/private"
    with pytest.raises(checkout.Failed):
        checkout.copy_inputs(source, base / "copy", [name])
    assert not (base / "copy" / name).exists()


def test_copy_digest_tracks_names_bytes_and_execution_not_enumeration_order(tmp_path):
    base = tmp_path.resolve()
    source = base / "source"
    source.mkdir()
    a, b = source / "a", source / "b"
    a.write_bytes(b"one")
    b.write_bytes(b"two")
    a.chmod(0o644)
    b.chmod(0o755)
    copied = base / "copy"
    first = checkout.copy_inputs(source, copied, ["b", "a"])
    assert first == checkout.copy_inputs(source, base / "second", ["a", "b"])
    expected = hashlib.sha256(
        b"a\0\x00"
        + hashlib.sha256(b"one").digest()
        + b"b\0\x01"
        + hashlib.sha256(b"two").digest()
    ).hexdigest()
    assert first == expected
    assert stat.S_IMODE((copied / "a").stat().st_mode) == 0o600
    assert stat.S_IMODE((copied / "b").stat().st_mode) == 0o700
    b.chmod(0o644)
    assert checkout.copy_inputs(source, base / "mode", ["a", "b"]) != first
    b.chmod(0o755)
    b.write_bytes(b"six")
    assert checkout.copy_inputs(source, base / "body", ["a", "b"]) != first
    b.write_bytes(b"two")
    b.rename(source / "c")
    assert checkout.copy_inputs(source, base / "renamed", ["a", "c"]) != first


def test_copy_rejects_replacement_during_read(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    original = base / "source"
    original.write_bytes(b"old")
    real_copy = checkout.shutil.copyfileobj

    def switch_file(*args, **kwargs):
        real_copy(*args, **kwargs)
        replacement = base / "replacement"
        replacement.write_bytes(b"new")
        replacement.replace(original)

    monkeypatch.setattr(checkout.shutil, "copyfileobj", switch_file)
    with pytest.raises(checkout.Failed):
        checkout.copy_inputs(base, base / "dest", ["source"])


def test_portal_digest_separates_changed_notes_but_detects_server_web_and_locks(tmp_path):
    root = tmp_path.resolve()
    names = {"src/api.py", "web/page.ts", "uv.lock", "pyproject.toml", "docs/notes.md"}
    for name in names:
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("before")
    copy = root / "snapshot"
    complete = checkout.copy_inputs(root, copy, names)
    portal = checkout.portal_fingerprint(copy, names)
    assert complete == checkout.fingerprint(root, names)
    (root / "docs/notes.md").write_text("after")
    assert complete != checkout.fingerprint(root, names)
    assert portal == checkout.portal_fingerprint(root, names)
    for name in names - {"docs/notes.md"}:
        assert portal != checkout.portal_fingerprint(root, names - {name})
        (root / name).write_text("changed")
        assert portal != checkout.portal_fingerprint(root, names)
        (root / name).write_text("before")


def test_recheck_distinguishes_notes_from_modified_checks_and_portal_code(repo):
    head, _, names = checkout.candidate(repo, False)
    report = {
        "base_commit": head,
        "source_sha256": checkout.fingerprint(repo, names),
        "portal_sha256": checkout.portal_fingerprint(repo, names),
        "checks_sha256": checkout.fingerprint(repo, checkout.CHECK_INPUTS),
    }
    checkout.verify_inputs(repo, report, False)
    assert report["source_unchanged"]
    (repo / "README.md").write_bytes(b"new")
    with pytest.raises(checkout.Failed):
        checkout.verify_inputs(repo, report, False)
    checkout.verify_inputs(repo, report, True)
    assert not report["source_unchanged"]
    assert report["checks_unchanged"] and report["portal_unchanged"]

    check = repo / "tests/isolated/check_student_handoff.py"
    original = check.read_bytes()
    check.write_bytes(b"changed")
    with pytest.raises(checkout.Failed, match="시험 파일"):
        checkout.verify_inputs(repo, report, True)
    check.write_bytes(original)
    (repo / "src/autograde/new.py").touch()
    with pytest.raises(checkout.Failed, match="서버·웹"):
        checkout.verify_inputs(repo, report, True)


def test_environment_discards_deployment_and_interpreter_overrides(monkeypatch):
    keys = (
        "AUTOGRADE_SECRET",
        "NEXT_PUBLIC_SERVER",
        "PYTHONPATH",
        "PYTHONOPTIMIZE",
        "PYTEST_ADDOPTS",
        "UV_PROJECT",
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GITHUB_TOKEN",
        "VIRTUAL_ENV",
        "NPM_CONFIG_PREFIX",
        "npm_config_registry",
        "NODE_OPTIONS",
        "PLAYWRIGHT_BROWSERS_PATH",
        "SSH_AUTH_SOCK",
    )
    for key in keys:
        monkeypatch.setenv(key, "private")
    monkeypatch.setenv("NEXT_TELEMETRY_DISABLED", "0")
    monkeypatch.setenv("NO_PROXY", "outside.invalid")
    env = checkout.environment()
    assert not env.keys() & set(keys)
    assert env["PATH"] == os.environ["PATH"]
    assert env["NEXT_TELEMETRY_DISABLED"] == env["PYTHONNOUSERSITE"] == "1"
    assert env["UV_PYTHON_DOWNLOADS"] == "never"
    assert (
        "127.0.0.1" in env["NO_PROXY"].split(",") and env["NO_PROXY"] == env["no_proxy"]
    )


WEB = "# tests 7\n# pass 7\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"


@pytest.mark.parametrize("prefix", ["#", "ℹ"])
def test_web_summary_supports_tap_and_spec(prefix):
    assert checkout.web_results(WEB.replace("#", prefix)) == 7


@pytest.mark.parametrize(
    "text",
    [
        "",
        WEB * 2,
        WEB.replace("7", "0"),
        WEB.replace("pass 7", "pass 6"),
        WEB.replace("# fail 0\n", ""),
        *(
            WEB.replace(key + " 0", key + " 1")
            for key in ("fail", "cancelled", "skipped", "todo")
        ),
    ],
)
def test_web_rejects_incomplete_or_nonpassing_summary(text):
    with pytest.raises(checkout.Failed):
        checkout.web_results(text)


@pytest.mark.parametrize(
    "issue", [None, "failure", "skipped", "error", "absent", "empty"]
)
def test_junit_requires_all_core_modules_and_no_skips(tmp_path, issue):
    xml = tmp_path / "tests.xml"
    doc = ET.Element("testsuites")
    suite = ET.SubElement(doc, "testsuite")
    for name in checkout.TESTS:
        ET.SubElement(
            suite, "testcase", classname=f"tests.unit.{Path(name).stem}.Sample"
        )
    if issue == "empty":
        suite.clear()
    elif issue == "absent":
        suite.remove(suite[0])
    elif issue:
        ET.SubElement(suite[0], issue)
    ET.ElementTree(doc).write(xml)
    if issue:
        with pytest.raises(checkout.Failed):
            checkout.python_results(xml)
    else:
        assert checkout.python_results(xml) == len(checkout.TESTS)


def screens(folder):
    rows = []
    for check in CHECKS:
        report = folder / check.name / check.report
        report.parent.mkdir()
        if check.name == "assignment_navigation":
            shots = {}
            for role, width in (("student", 390), ("instructor", 1440)):
                name = f"{role}-{width}.png"
                raw = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + width.to_bytes(4, "big")
                       + (960).to_bytes(4, "big") + name.encode())
                (report.parent / name).write_bytes(raw)
                shots[name] = hashlib.sha256(raw).hexdigest()
            paths = {
                "instructor": ["room", "legacy", "room", "results", "room", "other-section-cleared"],
                "student": ["login-scoped", "latest-35-best-95", "back", "tabs", "all", "missing", "duplicate"],
            }
            report.write_text(json.dumps(dict(synthetic=True, passed=True, production_approved=False,
                                             chrome="150.0.1.2", checks={"390": paths, "1440": paths},
                                             screenshots=shots)))
        elif check.name == "student_records":
            shots = {}
            for name, width in RECORD_SHOTS.items():
                raw = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + width.to_bytes(4, "big")
                       + (920).to_bytes(4, "big") + name.encode())
                (report.parent / name).write_bytes(raw)
                shots[name] = hashlib.sha256(raw).hexdigest()
            before = dict(synthetic=True, passed=True, production_approved=False, chrome="150.0.1.2",
                          views=RECORD_VIEWS, temporary_file_bytes=128, screenshots=shots)
            (report.parent / "verified.json").write_text(json.dumps(before))
            report.write_text(json.dumps(dict(before, scratch_removed=True)))
        else:
            report.write_text('{"tested": true}')
        rows.append(
            {
                "name": check.name,
                "status": "passed",
                "result": report.relative_to(folder).as_posix(),
            }
        )
    return rows


def test_browser_accepts_full_current_runner_contract(tmp_path):
    folder = tmp_path.resolve()
    rows = screens(folder)
    assert "portal_navigation_archived" in checkout.SCREENS
    assert "student_handoff" in checkout.SCREENS
    assert "assignment_navigation" in checkout.SCREENS
    assert "tests/isolated/check_assignment_navigation.py" in checkout.CHECK_INPUTS
    assert "student_records" in checkout.SCREENS
    assert "tests/isolated/check_student_records.py" in checkout.CHECK_INPUTS
    (folder / "summary.json").write_text(json.dumps({"checks": rows[::-1]}))
    assert checkout.browser_results(folder) == sorted(row["name"] for row in rows)


@pytest.mark.parametrize("fault", ["missing", "tampered", "wrong-width", "wrong-height", "symlink",
                                  "hardlink", "invalid-route", "duplicate-key", "wrong-summary", "linked-report"])
def test_assignment_navigation_binds_both_roles_and_screens(tmp_path, fault):
    folder = tmp_path.resolve()
    rows = screens(folder)
    base = folder / "assignment_navigation"
    image, report = base / "instructor-1440.png", base / "check.json"
    data = json.loads(report.read_bytes())
    if fault == "missing":
        (base / "student-390.png").unlink()
    elif fault == "tampered":
        image.write_bytes(image.read_bytes() + b"changed")
    elif fault in ("wrong-width", "wrong-height"):
        index = 16 if fault == "wrong-width" else 20
        raw = image.read_bytes()
        image.write_bytes(raw[:index] + (920).to_bytes(4, "big") + raw[index + 4:])
        data["screenshots"][image.name] = hashlib.sha256(image.read_bytes()).hexdigest()
        report.write_text(json.dumps(data))
    elif fault == "symlink":
        image.symlink_to(image.rename(folder / "outside.png"))
    elif fault in ("hardlink", "linked-report"):
        (folder / "copy").hardlink_to(image if fault == "hardlink" else report)
    elif fault == "invalid-route":
        data["checks"]["1440"]["instructor"].remove("legacy")
        report.write_text(json.dumps(data))
    elif fault == "duplicate-key":
        report.write_text('{"passed":false,' + report.read_text()[1:])
    else:
        (base / "other.json").write_bytes(report.read_bytes())
        next(row for row in rows if row["name"] == "assignment_navigation")["result"] = "assignment_navigation/other.json"
    (folder / "summary.json").write_text(json.dumps({"checks": rows}))
    with pytest.raises(checkout.Failed):
        checkout.browser_results(folder)


@pytest.mark.parametrize("fault", ["missing", "tampered", "swapped", "symlink", "hardlink",
                                  "wrong-dimensions", "receipt", "wrong-summary"])
def test_long_semester_requires_matching_private_screens_and_receipts(tmp_path, fault):
    folder = tmp_path.resolve()
    rows = screens(folder)
    base = folder / "student_records"
    image = base / "history-375.png"
    if fault == "missing":
        image.unlink()
    elif fault == "tampered":
        image.write_bytes(image.read_bytes() + b"changed")
    elif fault == "swapped":
        image.write_bytes((base / "assignments-375.png").read_bytes())
    elif fault == "symlink":
        saved = image.rename(folder / "elsewhere.png")
        image.symlink_to(saved)
    elif fault == "hardlink":
        (folder / "duplicate").hardlink_to(image)
    elif fault == "wrong-dimensions":
        raw = image.read_bytes()
        image.write_bytes(raw[:16] + (320).to_bytes(4, "big") + raw[20:])
        for leaf in ("summary.json", "verified.json"):
            data = json.loads((base / leaf).read_bytes())
            data["screenshots"][image.name] = hashlib.sha256(image.read_bytes()).hexdigest()
            (base / leaf).write_text(json.dumps(data))
    elif fault == "receipt":
        (base / "verified.json").write_text('{"passed":true}')
    else:
        next(row for row in rows if row["name"] == "student_records")["result"] = "student_records/verified.json"
    (folder / "summary.json").write_text(json.dumps({"checks": rows}))
    with pytest.raises(checkout.Failed):
        checkout.browser_results(folder)


@pytest.mark.parametrize(
    "issue",
    [
        "duplicate",
        "absent",
        "old_key",
        "failed",
        "skipped",
        "unset",
        "missing",
        "empty",
        "empty_object",
        "bad_json",
        "absolute",
        "crossed",
        "nested",
        "extension",
        "symlink",
        "linked_summary",
    ],
)
def test_browser_rejects_incomplete_or_untrusted_artifacts(tmp_path, issue):
    folder = tmp_path.resolve()
    rows = screens(folder)
    row = rows[0]
    report = folder / row["result"]
    summary = folder / "summary.json"
    if issue == "duplicate":
        rows[-1] = row.copy()
    elif issue == "absent":
        rows.pop()
    elif issue == "old_key":
        next(r for r in rows if r["name"] == "portal_navigation_archived")["name"] = (
            "archived"
        )
    elif issue in ("skipped", "failed"):
        row["status"] = issue
    elif issue == "unset":
        row["result"] = None
    elif issue == "missing":
        report.unlink()
    elif issue in ("empty", "empty_object", "bad_json"):
        report.write_text(
            {"empty": "", "empty_object": "{}", "bad_json": "not json"}[issue]
        )
    elif issue == "absolute":
        row["result"] = str(report)
    elif issue == "crossed":
        row["result"] = rows[-1]["result"]
    elif issue in ("nested", "extension"):
        new = report.parent / ("nested/a.json" if issue == "nested" else "a.txt")
        new.parent.mkdir(exist_ok=True)
        report.rename(new)
        row["result"] = new.relative_to(folder).as_posix()
    elif issue == "symlink":
        report.unlink()
        report.symlink_to(folder / rows[-1]["result"])
    summary.write_text(json.dumps({"checks": rows}))
    if issue == "linked_summary":
        original = folder / "linked.json"
        summary.rename(original)
        summary.symlink_to(original)
    with pytest.raises((checkout.Failed, FileNotFoundError, json.JSONDecodeError)):
        checkout.browser_results(folder)


def test_interruption_records_incomplete_stage_without_success_or_secrets(
    tmp_path, monkeypatch, capsys
):
    root = tmp_path.resolve()
    out = root / "new"
    calls = []
    handlers = {}

    def interrupted(source, work, folder, report, include_changes):
        assert source == root and include_changes
        calls.append(work)
        with checkout.stage(report, folder, "source"):
            pass
        with checkout.stage(report, folder, "web"):
            handlers[signal.SIGTERM](signal.SIGTERM, None)

    monkeypatch.setattr(checkout, "ROOT", root)
    monkeypatch.setattr(checkout, "check", interrupted)
    monkeypatch.setattr(
        signal, "signal", lambda n, handler: handlers.update({n: handler})
    )
    monkeypatch.setattr(os, "umask", lambda _: 0o022)
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(
        sys, "argv", ["check_portal_checkout.py", "--worktree", "--output", str(out)]
    )
    monkeypatch.setattr(sys, "version_info", (3, 12, 0))
    assert checkout.main() == 1
    assert "KeyboardInterrupt" in capsys.readouterr().err
    assert calls and not calls[0].exists()
    report = json.loads((out / "summary.json").read_text())
    assert report["passed"] is False
    assert [(row["name"], row["passed"]) for row in report["steps"]] == [
        ("source", True),
        ("web", False),
    ]
    assert not (out / ".summary.tmp").exists()
    assert str(root) not in json.dumps(report)
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "검사 미완료" in page and "typecheck.log" in page
    assert "전체 단계 통과" not in page and "<img " not in page


def test_review_shows_only_local_screen_pairs_and_escapes_metadata(tmp_path):
    folder = tmp_path.resolve()
    student = folder / "screens/student_navigation_return"
    student.mkdir(parents=True)
    (student / "assignment-1280.png").write_bytes(b"screen")
    outside = folder.parent / "outside.png"
    (student / "assignment-375.png").symlink_to(outside)
    assignment = folder / "screens/assignment_navigation"
    assignment.mkdir()
    for name in ("student-390.png", "instructor-1440.png", "student-375.png"):
        (assignment / name).write_bytes(b"screen")
    records = folder / "screens/student_records"
    records.mkdir()
    for name in RECORD_SHOTS:
        (records / name).write_bytes(b"screen")
    report = {
        "passed": True,
        "steps": [],
        "screens": sorted(checkout.SCREENS),
        "worktree_changes": True,
        "chrome": "1.2.3.4<script>",
        "python_collected": 9900,
        "python_passed": 31,
        "web_passed": 41,
    }
    checkout.review_page(folder, report)
    page = (folder / "index.html").read_text(encoding="utf-8")
    assert "전체 단계 통과" in page and "수정 사항을 포함" in page
    assert "31건" in page and "41건" in page and "11개 묶음" in page
    for name in ("student-390.png", "instructor-1440.png"):
        assert page.count(f'href="screens/assignment_navigation/{name}"') == 1
        assert page.count(f'src="screens/assignment_navigation/{name}"') == 1
    assert "student-375.png" not in page
    for name in RECORD_SHOTS:
        assert page.count(f'href="screens/student_records/{name}"') == 1
        assert page.count(f'src="screens/student_records/{name}"') == 1
    assert "9900" not in page and "<script>" not in page
    assert 'src="screens/student_navigation_return/assignment-1280.png"' in page
    assert "assignment-375.png" not in page and "outside.png" not in page
    assert str(folder) not in page


@pytest.mark.parametrize("outcome", ["passed", "failed", "stopped", "source_changed", "incomplete"])
def test_synthetic_server_files_retired_only_after_portal_review(tmp_path, outcome):
    root = tmp_path.resolve()
    folder, app = root / "새 보고서", root / "source"
    folder.mkdir()
    app.mkdir()
    earlier = root / "pytest-previous"
    earlier.mkdir()
    marker = earlier / "preserve.db"
    marker.write_bytes(b"original")
    report = dict(
        python_passed=1, web_passed=1, screens=sorted(checkout.SCREENS),
        checks_unchanged=True, portal_unchanged=True, checks_sha256="a" * 64,
        portal_sha256="b" * 64,
    )
    trial = folder / "server-fixtures"
    with pytest.raises((checkout.Failed, KeyboardInterrupt)) if outcome != "passed" else nullcontext():
        with checkout.server_fixtures(folder, app, report) as scratch:
            collect, run = (checkout.pytest_command("python", scratch, name)
                            for name in ("collect", "pytest"))
            assert collect[-1] == scratch / "collect"
            assert run[-2:] == ["--basetemp", scratch / "pytest"]
            run[-1].mkdir()
            db = run[-1] / "synthetic.db"
            db.write_bytes(b"synthetic")
            (run[-1] / "alias").symlink_to(earlier, target_is_directory=True)
            if outcome == "failed":
                raise checkout.Failed("web")
            if outcome == "stopped":
                raise KeyboardInterrupt
            if outcome == "source_changed":
                report["checks_unchanged"] = False
            if outcome == "incomplete":
                report.pop("screens")
    assert marker.read_bytes() == b"original"
    if outcome == "passed":
        assert not scratch.exists()
        proof = json.loads((trial / "verified.json").read_bytes())
        assert proof["temporary_file_bytes"] == len(b"synthetic")
        assert dict(proof, scratch_removed=True) == report["server_fixtures"]
        assert json.loads((trial / "summary.json").read_bytes()) == report["server_fixtures"]
    else:
        assert db.read_bytes() == b"synthetic"
        assert not (trial / "summary.json").exists() and "server_fixtures" not in report


def test_report_keeps_synthetic_data_out_of_git_and_source_comparison(repo):
    index = (repo / ".git/index").read_bytes()
    previous = checkout.candidate(repo, False)
    ignore = (repo / ".gitignore").read_bytes()
    folder = repo / "새 결과"
    folder.mkdir()
    checkout.isolate_output(repo, folder)
    (folder / "summary.json").write_text("{}")
    with checkout.qa_run.attempt(folder / "server-fixtures", repo / "app") as (work, proof):
        (work / "synthetic.db").write_bytes(b"private")
        (work / "link").symlink_to(repo / "README.md")
        assert checkout.candidate(repo, False) == previous
        proof.update(passed=True, production_approved=False)
    assert checkout.candidate(repo, False) == previous
    assert (repo / ".gitignore").read_bytes() == ignore
    assert (repo / ".git/index").read_bytes() == index
    with pytest.raises(FileExistsError):
        checkout.isolate_output(repo, folder)
    (repo / "new-file.txt").write_text("other change")
    assert "new-file.txt" in checkout.candidate(repo, True)[2]


@pytest.mark.parametrize("mode", ["success", "error", "changed", "missing", "wrong", "stopped"])
def test_server_batch_cleanup(tmp_path, monkeypatch, mode):
    folder, app = (tmp_path.resolve() / p for p in ("results", "app"))
    (folder / "server-fixtures").mkdir(parents=True)
    app.mkdir()
    files = [f"tests/unit/test_{i:02d}.py" for i in range(9)]
    monkeypatch.setattr(checkout, "TESTS", files)
    expected = dict.fromkeys(files, 1)
    expected[files[-1]] = 2
    report = dict(portal_sha256="1"*64, checks_sha256="2"*64, steps=[], passed=False)
    roots = []

    def run(name, argv, timeout=1200):
        args = list(map(str, argv))
        batch = [arg for arg in args if arg in expected]
        assert batch == (files[:8] if not roots else files[8:])
        assert not any(p.exists() for p in roots)
        base = Path(args[args.index("--basetemp") + 1])
        base.mkdir()
        roots.append(base.parent)
        (base / "fixture").write_bytes(b"x" * 4096)
        if len(roots) == 2 and mode == "error":
            raise checkout.Failed("pytest failed")
        if len(roots) == 2 and mode == "stopped":
            raise KeyboardInterrupt
        xml = Path(next(a.split("=", 1)[1] for a in args if a.startswith("--junitxml=")))
        suite = ET.Element("testsuite")
        for path in batch:
            prefix = "tests.integration." if mode == "wrong" and path == files[-1] else "tests.unit."
            for i in range(expected[path] - int(mode == "missing" and path == files[-1])):
                ET.SubElement(suite, "testcase", classname=prefix + Path(path).stem, name=f"test_{i}")
        ET.ElementTree(suite).write(xml)
        return ""

    def verify():
        if len(roots) == 2 and mode == "changed":
            raise checkout.Failed("source changed")

    failure = KeyboardInterrupt if mode == "stopped" else checkout.Failed
    with nullcontext() if mode == "success" else pytest.raises(failure):
        assert checkout.run_server_batches(folder, app, Path(sys.executable), report, expected, run, verify) == 10
    assert len(roots) == 2 and not roots[0].exists()
    assert roots[1].exists() == (mode != "success")
    stats = report["server_batches"]
    assert stats["planned"] == 2 and stats["completed"] == (2 if mode == "success" else 1)
    assert 4096 <= stats["peak_batch_bytes"] <= stats["temporary_file_bytes"]
    assert not report["passed"] and "server_fixtures" not in report
    if mode == "success":
        assert stats["peak_batch_bytes"] < stats["temporary_file_bytes"]
    else:
        assert (roots[1]/"pytest/fixture").read_bytes() == b"x" * 4096
        assert not (roots[1].parent/"summary.json").exists()


@pytest.mark.parametrize("done,passed", [(0, False), (1, False), (2, False), (2, True)])
def test_review_reports_batch_cleanup_without_claiming_early_success(tmp_path, done, passed):
    folder = tmp_path.resolve()
    fixtures = folder / "server-fixtures"
    fixtures.mkdir()
    for index in range(1, done + 1):
        batch = fixtures / f"batch-{index:02d}"
        batch.mkdir()
        (batch / "summary.json").write_text('{"scratch_removed":true}')
    sizes = [1024, 4096][:done]
    report = dict(passed=passed, steps=[], server_batches=dict(
        completed=done, planned=2, temporary_file_bytes=sum(sizes),
        peak_batch_bytes=max(sizes, default=0)))
    if passed:
        report["server_fixtures"] = dict(scratch_removed=True, temporary_file_bytes=sum(sizes))
        (fixtures / "summary.json").write_text(json.dumps(report["server_fixtures"]))
    checkout.review_page(folder, report)
    page = (folder / "index.html").read_text(encoding="utf-8")
    assert f"정리한 묶음 {done} / 2개" in page
    assert f"누적 파일 크기 {sum(sizes):,}바이트" in page
    assert f"한 묶음의 최대 파일 크기 {max(sizes, default=0):,}바이트" in page
    for index in (1, 2):
        assert (f'href="server-fixtures/batch-{index:02d}/summary.json"' in page) == (index <= done)
    assert ('href="server-fixtures/summary.json"' in page) == passed
    assert ("서버 시험 임시 파일 정리 완료" in page) == passed


def test_review_distinguishes_confirmed_cleanup_from_interruption(tmp_path):
    folder = tmp_path.resolve()
    (folder / "server-fixtures").mkdir()
    report = dict(passed=False, steps=[])
    checkout.review_page(folder, report)
    page = (folder / "index.html").read_text(encoding="utf-8")
    assert "정리가 확인되지 않았습니다" in page and "정리 완료" not in page
    report.update(passed=True, server_fixtures=dict(scratch_removed=True, temporary_file_bytes=1024))
    checkout.review_page(folder, report)
    page = (folder / "index.html").read_text(encoding="utf-8")
    assert "정리 완료" in page and "1,024바이트" in page
    assert 'href="server-fixtures/summary.json"' in page


def test_basetemp_never_reuses_existing_or_linked_folders(tmp_path):
    root = tmp_path.resolve()
    (root / "pytest").mkdir()
    (root / "collect").symlink_to(root / "missing")
    for name in ("pytest", "collect", "../external"):
        with pytest.raises(checkout.Failed):
            checkout.pytest_command("python", root, name)


def test_process_timeout_terminates_its_own_session_only(tmp_path, monkeypatch):
    proc = MagicMock(pid=938271)
    timeout = subprocess.TimeoutExpired("mock", 1)
    proc.wait.side_effect = [timeout, timeout, -9]
    proc.poll.return_value = None
    launch = MagicMock(return_value=proc)
    sent = []
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(os, "killpg", lambda group, sig: sent.append((group, sig)))
    with pytest.raises(subprocess.TimeoutExpired):
        checkout.run_process(["mock"], tmp_path, {}, tmp_path / "mock.log", 1)
    assert launch.call_args.kwargs["start_new_session"] is True
    assert sent == [(proc.pid, signal.SIGTERM), (proc.pid, signal.SIGKILL)]
