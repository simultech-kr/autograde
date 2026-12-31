"""Only a successfully verified run may discard its own disposable files."""
import json
import os
import shutil
import stat

import pytest

from scripts.maintenance import qa_run


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX offline verification host")
PASS = {"passed": True, "production_approved": False, "name": "합성 수업"}


@pytest.mark.parametrize("platform, folder", [("darwin", "pytest.noindex"), ("linux", "pytest")])
def test_disposable_checkout_does_not_reuse_existing_test_roots(tmp_path, monkeypatch, platform, folder):
    tmp_path = tmp_path.resolve()
    monkeypatch.setattr(qa_run.sys, "platform", platform)
    for name in ("pytest", "pytest.noindex"):
        (tmp_path / name).mkdir()
        with pytest.raises(ValueError):
            qa_run.run_tests(tmp_path, tmp_path / "media", tmp_path, ["smoke"])
        (tmp_path / name).rmdir()

    def simulate(command, **kwargs):
        assert command[command.index("--basetemp") + 1] == tmp_path / folder
        (tmp_path / "results.xml").write_text('<testsuite><testcase classname="test_smoke"/></testsuite>')

    monkeypatch.setattr(qa_run.subprocess, "run", simulate)
    assert qa_run.run_tests(tmp_path, tmp_path / "media", tmp_path, ["smoke"]) == 1


@pytest.mark.parametrize("busy", [True, False])
def test_preserve_busy_mode_keeps_open_preparation_assets(tmp_path, monkeypatch, busy):
    from scripts.maintenance import verified_builds

    output = tmp_path.resolve() / "result"
    def idle(directory):
        assert (directory / "script").is_file()
        if busy:
            raise verified_builds.StillOpen("held")

    monkeypatch.setattr(verified_builds, "idle", idle)
    with qa_run.attempt(output, tmp_path / "media", preserve_busy=True) as (work, report):
        (work / "script").write_text("diagnostic")
        report.update(PASS)
    result = json.loads((output / "summary.json").read_text())
    assert result["scratch_removed"] is not busy
    assert result.get("busy_scratch", False) is busy
    assert (work / "script").exists() is busy


@pytest.mark.parametrize("case", ["empty", "closed", "file", "alias", "elsewhere", "unknown", "real", "other"])
def test_mac_grading_only_defers_the_empty_mount(folders, monkeypatch, case):
    from contextlib import nullcontext
    from scripts.maintenance import verified_builds as builds
    output, media = folders
    monkeypatch.setattr(qa_run.sys, "platform", "darwin")
    monkeypatch.setattr(builds.time, "sleep", lambda _: None)

    def handles(path):
        # Never start deleting the profile before the run result is durable.
        assert json.loads((output / "verified.json").read_bytes())["passed"] is True
        if case == "unknown":
            raise ValueError("lsof")
        if case == "closed":
            return set()
        if case == "other":
            return {b"", b"/server", b"/server/data"}
        names = {b"", b"/server", b"/server/data", b"/server/data/workspaces",
                 b"/server/data/workspaces/removed/job"}
        if case == "elsewhere":
            names.add(b"/server/data/workspaces-2/log")
        return names

    monkeypatch.setattr(builds, "_open_names", handles)
    ok = case in {"closed", "empty"}
    with nullcontext() if ok else pytest.raises((ValueError, RuntimeError, OSError)):
        with qa_run.attempt(output, media, mac_grading=True) as (work, result):
            hold = work / "server/data/workspaces"
            hold.parent.mkdir(parents=True)
            if case == "alias":
                hold.symlink_to(media, target_is_directory=True)
            else:
                hold.mkdir()
            if case == "file":
                (hold / "running").write_text("keep")
            for directory in (work / "pc", work / "server/source", work / "server/data/tmp"):
                directory.mkdir()
                (directory / "private").write_text("generated")
                (directory / "link").symlink_to(media)
            (work / "server/data/db").write_text("test")
            result.update(PASS, synthetic=case != "real")
    if not ok:
        assert not (output / "summary.json").exists()
        assert (work / "pc/private").read_text() == "generated"
        return
    summary = json.loads((output / "summary.json").read_bytes())
    if case == "empty":
        assert summary == dict(result, scratch_removed=False, retained_empty_directories=4)
        assert set(work.rglob("*")) == {work / "server", hold.parent, hold}
    else:
        assert summary == dict(result, scratch_removed=True)
        assert not work.exists()


@pytest.mark.parametrize("problem", ["both", "previous", "nonempty", "alias", "unrelated", "not-replaced"])
def test_replaced_mac_server_verifies_both_empty_mounts_before_cleanup(folders, monkeypatch, problem):
    from contextlib import nullcontext
    from scripts.maintenance import verified_builds as builds

    output, media = folders
    monkeypatch.setattr(qa_run.sys, "platform", "darwin")
    monkeypatch.setattr(builds.time, "sleep", lambda _: None)
    names = {b"", b"/previous", b"/previous/data", b"/previous/data/workspaces"}
    if problem != "previous":
        names.update({b"/server", b"/server/data", b"/server/data/workspaces"})
    if problem == "unrelated":
        names.add(b"/previous/data/workspaces-log")
    monkeypatch.setattr(builds, "_open_names", lambda _: names)
    ok = problem in ("both", "previous")
    with nullcontext() if ok else pytest.raises((ValueError, RuntimeError, OSError)):
        with qa_run.attempt(output, media, mac_grading=True) as (work, result):
            for name in ("server", "previous"):
                leaf = work / name / "data/workspaces"
                leaf.parent.mkdir(parents=True)
                if problem == "alias" and name == "previous":
                    leaf.symlink_to(media, target_is_directory=True)
                else:
                    leaf.mkdir()
                (leaf.parent / "db").write_bytes(b"synthetic")
            if problem == "nonempty":
                (leaf / "running").write_text("keep")
            result.update(PASS, synthetic=True, replacement_restore=problem != "not-replaced")
    if not ok:
        assert not (output / "summary.json").exists()
        assert all((work / name / "data/db").exists() for name in ("server", "previous"))
        return
    held = 7 if problem == "both" else 4
    assert len(list(work.rglob("*"))) == held - 1
    assert all(item.is_dir() and not item.is_symlink() for item in work.rglob("*"))
    assert json.loads((output / "summary.json").read_text()) == dict(
        result, scratch_removed=False, retained_empty_directories=held)


@pytest.fixture
def folders(tmp_path):
    base = tmp_path.resolve(strict=True)
    media = base / "media"
    media.mkdir()
    (media / "kit.zip").write_bytes(b"source")
    previous = base / "previous" / "work-interrupted"
    previous.mkdir(parents=True)
    (previous / "log").write_bytes(b"keep")
    yield base / "new", media
    assert (previous / "log").read_bytes() == b"keep"
    assert (media / "kit.zip").read_bytes() == b"source"


@pytest.mark.parametrize("case", [
    "empty", "closed", "web", "web-released", "unknown", "other", "source", "second-class",
    "nonempty", "alias", "no-https", "real",
])
def test_mac_first_class_preserves_only_the_empty_https_grading_branch(folders, monkeypatch, case):
    from contextlib import nullcontext
    from scripts.maintenance import verified_builds as builds
    output, media = folders
    monkeypatch.setattr(qa_run.sys, "platform", "darwin")
    pauses = []
    monkeypatch.setattr(builds.time, "sleep", pauses.append)
    session = b"/build/tls-class-7b236_mp"
    mount = session + b"/data/workspaces"

    def handles(path):
        assert json.loads((output / "verified.json").read_bytes())["local_https"]
        if case == "unknown":
            raise ValueError("lsof")
        opened = {b"", b"/build", session, session + b"/data", mount, mount + b"/bsub_123/eval"}
        if case == "closed":
            return set()
        if case == "web" or (case == "web-released" and len(pauses) < 5):
            assert (path / "web/app").read_text() == "compiled"
            opened.add(b"/web/node_modules/helper")
        if case == "other":
            opened.add(session + b"/data/db")
        if case == "source":
            opened.add(b"/src/app.py")
        if case == "second-class":
            opened.add(b"/build/tls-class-11111111")
        return opened

    monkeypatch.setattr(builds, "_open_names", handles)
    invalid = case in {"alias", "nonempty", "no-https", "real", "unknown"}
    with pytest.raises((ValueError, RuntimeError, OSError)) if invalid else nullcontext():
        with qa_run.attempt(output, media, mac_classroom=True, preserve_busy=True) as (work, log):
            hold = work / "build"
            if case == "alias":
                hold.symlink_to(media, target_is_directory=True)
            else:
                hold.mkdir()
            if case == "nonempty":
                (hold / "keep").write_text("other work")
            (work / "web").mkdir()
            (work / "web/app").write_text("compiled")
            (work / "web/link").symlink_to(media, target_is_directory=True)
            log.update(PASS, synthetic=case != "real", local_https=case != "no-https")
    if invalid:
        assert pauses == []
        assert not (output / "summary.json").exists()
        assert (work / "web/app").read_text() == "compiled"
        return
    summary = json.loads((output / "summary.json").read_bytes())
    if case in {"empty", "web-released"}:
        assert pauses == [1] * (5 if case == "web-released" else 0)
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=2)
        assert list(work.iterdir()) == [hold] and not list(hold.iterdir())
    elif case == "closed":
        assert not work.exists() and summary["scratch_removed"]
    else:
        assert pauses == [1] * 15
        assert summary["busy_scratch"] and (work / "web/app").read_text() == "compiled"


def test_success_discards_only_the_new_scratch_and_keeps_both_records(folders):
    output, media = folders
    with qa_run.attempt(output, media) as (work, result):
        assert work.parent == output and not work.is_symlink()
        assert all(stat.S_IMODE(p.stat().st_mode) == 0o700 for p in (output, work))
        (work / "generated").write_bytes(b"temporary")
        # The output directory itself is not a disposable tree.
        other = output / "work-unrelated"
        other.mkdir()
        (other / "keep").write_bytes(b"unrelated")
        result.update(PASS)
    assert not work.exists()
    assert (other / "keep").read_bytes() == b"unrelated"
    for report in ("verified.json", "summary.json"):
        assert stat.S_IMODE((output / report).stat().st_mode) == 0o600
    assert json.loads((output / "verified.json").read_bytes()) == PASS
    assert json.loads((output / "summary.json").read_bytes()) == dict(PASS, scratch_removed=True)


def test_read_only_bundle_does_not_change_external_links_or_their_modes(folders):
    output, media = folders
    source = media / "kit.zip"
    source.chmod(0o400)
    media.chmod(0o500)
    try:
        with qa_run.attempt(output, media) as (work, result):
            bundle = work / "bundle"
            child = bundle / "assets"
            child.mkdir(parents=True)
            local = child / "copy"
            local.write_bytes(b"read only")
            local.chmod(0o400)
            (child / "directory").symlink_to(media, target_is_directory=True)
            (child / "file").symlink_to(source)
            (child / "dangling").symlink_to(media / "missing")
            (child / "hardlink").hardlink_to(source)
            child.chmod(0o555)
            bundle.chmod(0o500)
            result.update(PASS)
        assert not work.exists()
        assert stat.S_IMODE(media.stat().st_mode) == 0o500
        assert stat.S_IMODE(source.stat().st_mode) == 0o400
        assert source.stat().st_nlink == 1
        assert list(media.iterdir()) == [source]
    finally:
        media.chmod(0o700)
        source.chmod(0o600)


@pytest.mark.parametrize("problem", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_exception_after_marking_passed_keeps_diagnostics(folders, problem):
    output, media = folders
    with pytest.raises(problem):
        with qa_run.attempt(output, media) as (work, result):
            (work / "log").write_bytes(b"interrupted")
            result.update(PASS)
            raise problem()
    assert (work / "log").read_bytes() == b"interrupted"
    assert list(output.iterdir()) == [work]


@pytest.mark.parametrize("invalid", [
    {}, {"passed": True}, dict(PASS, passed=False), dict(PASS, passed=1),
    dict(PASS, production_approved=True), dict(PASS, production_approved=0),
    dict(PASS, elapsed=float("nan")), dict(PASS, scratch_removed=True), dict(PASS, scratch_removed=False),
])
def test_incomplete_invalid_or_self_certified_cleanup_is_not_a_pass(folders, invalid):
    output, media = folders
    with pytest.raises(ValueError):
        with qa_run.attempt(output, media) as (work, result):
            result.update(invalid)
    assert work.is_dir() and not (output / "summary.json").exists()


def test_no_reuse_or_output_through_aliases(folders, monkeypatch):
    output, media = folders
    monkeypatch.chdir(output.parent)
    output.mkdir()
    marker = output / "summary.json"
    marker.write_bytes(b"previous")
    alias = output.parent / "alias"
    alias.symlink_to(output, target_is_directory=True)
    for path in (output, marker, alias, alias / "new", media / "new", output / ".." / "new-run",
                 output.relative_to(output.parent)):
        with pytest.raises((FileExistsError, ValueError)):
            with qa_run.attempt(path, media):
                pytest.fail("unexpected reuse or ambiguous output")
    assert marker.read_bytes() == b"previous"
    assert list(output.iterdir()) == [marker]
    assert not (media / "new").exists()


@pytest.mark.parametrize("name", ["verified.json", "summary.json"])
@pytest.mark.parametrize("kind", ["existing", "alias", "dangling"])
def test_existing_record_preserves_work_and_is_never_replaced(folders, name, kind):
    output, media = folders
    record = output / name
    with pytest.raises(FileExistsError):
        with qa_run.attempt(output, media) as (work, result):
            if kind == "existing":
                record.write_bytes(b"keep")
            else:
                record.symlink_to(media / ("kit.zip" if kind == "alias" else "missing"))
            (work / "log").write_bytes(b"keep")
            result.update(PASS)
    assert (work / "log").read_bytes() == b"keep"
    if kind == "existing":
        assert record.read_bytes() == b"keep"
    else:
        assert record.is_symlink() and not (media / "missing").exists()


def test_preexisting_record_respects_the_file_system_case_rules(folders):
    output, media = folders
    existing = output / "SUMMARY.JSON"
    target = output / "summary.json"
    aliases = False
    try:
        with qa_run.attempt(output, media) as (work, result):
            existing.write_bytes(b"another report")
            aliases = target.exists()
            result.update(PASS)
    except FileExistsError:
        assert aliases and work.is_dir()
    else:
        assert not aliases and not work.exists()
        assert json.loads(target.read_bytes())["scratch_removed"] is True
    assert existing.read_bytes() == b"another report"


@pytest.mark.parametrize("swap", ["output", "work"])
@pytest.mark.parametrize("link", [False, True])
def test_replaced_tree_is_not_followed_or_discarded(folders, swap, link):
    output, media = folders
    saved = output.parent / "preserved"
    with pytest.raises((RuntimeError, OSError)):
        with qa_run.attempt(output, media) as (work, result):
            (work / "log").write_bytes(b"diagnosis")
            path = work if swap == "work" else output
            path.rename(saved)
            if link:
                path.symlink_to(media, target_is_directory=True)
            else:
                path.mkdir()
                (path / "keep").write_bytes(b"unrelated")
            result.update(PASS)
    original = saved if swap == "work" else saved / work.name
    assert (original / "log").read_bytes() == b"diagnosis"
    assert not (output / "summary.json").exists()
    if link:
        assert path.is_symlink() and list(media.iterdir()) == [media / "kit.zip"]
    else:
        assert (path / "keep").read_bytes() == b"unrelated"
        assert list(path.iterdir()) == [path / "keep"]


def test_swap_between_lookup_and_walk_cannot_chmod_the_replacement(folders, monkeypatch):
    output, media = folders
    saved = output.parent / "preserved"
    walk = os.fwalk

    def swap(*args, **kwargs):
        work.rename(saved)
        work.mkdir(mode=0o500)
        yield from walk(*args, **kwargs)

    with pytest.raises(RuntimeError):
        with qa_run.attempt(output, media) as (work, result):
            (work / "log").write_bytes(b"diagnosis")
            monkeypatch.setattr(os, "fwalk", swap)
            result.update(PASS)
    assert stat.S_IMODE(work.stat().st_mode) == 0o500
    assert (saved / "log").read_bytes() == b"diagnosis"
    assert not (output / "summary.json").exists()


@pytest.mark.parametrize("directory", [False, True])
def test_failed_evidence_flush_does_not_start_cleanup(folders, monkeypatch, directory):
    output, media = folders
    flush = os.fsync

    def fail(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode) == directory:
            raise OSError("synthetic write failure")
        flush(fd)

    with pytest.raises(OSError, match="synthetic write failure"):
        with qa_run.attempt(output, media) as (work, result):
            monkeypatch.setattr(os, "fsync", fail)
            result.update(PASS)
    assert work.is_dir() and not (output / "summary.json").exists()


@pytest.mark.parametrize("directory", [False, True])
def test_failed_summary_is_never_published_as_success(folders, monkeypatch, directory):
    output, media = folders
    flush = os.fsync

    def fail(fd):
        flush(fd)
        if (output / ".summary.json.part").exists() and stat.S_ISDIR(os.fstat(fd).st_mode) == directory:
            raise OSError("summary write failure")

    with pytest.raises(OSError, match="summary write failure"):
        with qa_run.attempt(output, media) as (_, result):
            monkeypatch.setattr(os, "fsync", fail)
            result.update(PASS)
    assert json.loads((output / "verified.json").read_bytes()) == PASS
    assert not (output / "summary.json").exists()


def test_record_replaced_during_write_preserves_diagnostics(folders, monkeypatch):
    output, media = folders
    record = output / "verified.json"
    flush = os.fsync

    def replace(fd):
        flush(fd)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            record.rename(output / "original")
            record.symlink_to(media / "kit.zip")

    with pytest.raises(RuntimeError):
        with qa_run.attempt(output, media) as (work, result):
            monkeypatch.setattr(os, "fsync", replace)
            result.update(PASS)
    assert json.loads((output / "original").read_bytes()) == PASS
    assert record.is_symlink()
    assert work.is_dir() and not (output / "summary.json").exists()


@pytest.mark.parametrize("change", ["directory", "summary"])
def test_recheck_destination_after_verification_before_cleanup(folders, monkeypatch, change):
    output, media = folders
    saved = output.parent / "moved"
    record = qa_run._record

    def intervene(parent, name, data):
        record(parent, name, data)
        if name == "verified.json":
            if change == "directory":
                output.rename(saved)
                output.mkdir()
            else:
                (output / "summary.json").write_bytes(b"another result")

    with pytest.raises(RuntimeError if change == "directory" else FileExistsError):
        with qa_run.attempt(output, media) as (work, result):
            (work / "diagnostic").write_bytes(b"original")
            monkeypatch.setattr(qa_run, "_record", intervene)
            result.update(PASS)
    original = saved if change == "directory" else output
    assert (original / work.name / "diagnostic").read_bytes() == b"original"
    assert json.loads((original / "verified.json").read_bytes()) == PASS
    if change == "directory":
        assert not any(output.iterdir()) and not (saved / "summary.json").exists()
    else:
        assert (output / "summary.json").read_bytes() == b"another result"


def test_unsupported_cleanup_keeps_the_durable_check_and_scratch(folders, monkeypatch):
    output, media = folders
    with pytest.raises(RuntimeError):
        with qa_run.attempt(output, media) as (work, result):
            monkeypatch.setattr(shutil.rmtree, "avoids_symlink_attacks", False)
            result.update(PASS)
    assert work.is_dir()
    assert json.loads((output / "verified.json").read_bytes()) == PASS
    assert not (output / "summary.json").exists()
