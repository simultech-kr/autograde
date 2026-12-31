"""Storage boundaries for disposable Ubuntu images. No virtual machine or network is used here."""
import json
import os
from pathlib import Path
import sys

import pytest


if os.name != "posix":
    pytest.skip("Private VM stages use POSIX directories", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import ide_rehearsal as suite
    from practice import station61 as station
finally:
    sys.path[:] = original


@pytest.fixture
def trial(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    media = home / "media"
    media.mkdir()
    node = media / "node.tar.gz"
    node.write_bytes(b"original")
    output = home / "trial"
    calls = []

    def command(script, *args):
        calls.append((script, args))
        if script == "practice/prepare.py":
            base = args[1]
            vm = base / "autograde-classroom.Xy45Af"
            vm.mkdir(parents=True)
            for name in suite.BASE_FILES:
                child = base / name
                child.parent.mkdir(exist_ok=True)
                child.write_bytes(b"source" if name != "path" else str(vm).encode())
            for asset in suite.arm.run.ASSETS:
                (vm / asset).write_bytes(b"disk")
        elif script == "practice/station61.py":
            report, *flags = args
            assert report == output / "guest" and flags == [
                "--media", media, "--checker", media / "arm64", "--base", calls[0][1][1]]
            report.mkdir()
            (report / "report.raw").write_bytes(b"preserve")
        elif script == "first_class.py":
            mode, base, report, *flags = args
            assert base.is_dir() and flags in (["--release", "61", "--media", media],
                                                ["--release", "62", "--media", media])
            assert report == output / mode and not report.exists()
            report.mkdir()
            (report / "report.raw").write_bytes(b"preserve")
        else:
            assert script == "first_class_negative.py" and args[-1] == output / (args[0] + "-negative.json")

    monkeypatch.setattr(suite, "_command", command)
    monkeypatch.setattr(suite.arm, "manifest", lambda *a, **kw: b"fixture")
    return media, output, node, calls


@pytest.mark.parametrize("fault", ["none", "check", "media", "clone", "changed"])
def test_station_drops_only_its_successfully_verified_base(trial, monkeypatch, fault):
    media, output, node, calls = trial
    signature = "a" * 64

    def stage(*_args):
        pin = "b" * 64 if calls and fault == "media" else signature
        return dict(release="R10.49.61"), pin, b"list"

    def check(guest, spec, pin, sums, publish):
        assert (guest, pin, sums, publish) == (output / "guest", signature, b"list", False)
        if fault == "check":
            raise ValueError("Invalid receipt")
        if fault == "clone":
            (guest / "root.img").touch()
        if fault == "changed":
            (calls[0][1][1] / "unrelated").touch()

    monkeypatch.setattr(station, "stage", stage)
    monkeypatch.setattr(station, "verify", check)
    args = output, media, media / "arm64", node
    if fault == "none":
        station.fresh(*args)
        assert json.loads((output / "summary.json").read_bytes())["scratch_removed"] is True
        assert not list(output.glob("work-*"))
        with pytest.raises(FileExistsError):
            station.fresh(*args)
    else:
        with pytest.raises(ValueError):
            station.fresh(*args)
        assert len(list(output.glob("work-*/base/*/root.img"))) == 1
        assert not (output / "summary.json").exists()
    assert node.read_bytes() == b"original" and len(calls) == 2
    assert (output / "guest/report.raw").read_bytes() == b"preserve"


@pytest.mark.parametrize("version,final", [(61, False), (61, True), (62, False)])
def test_single_base_is_removed_only_after_all_trials_recheck(trial, monkeypatch, version, final, capsys):
    media, output, node, calls = trial
    modes = ["update", "capacity40"] if version == 62 else (["final"] if final else list(suite.MODES))

    def verify(source, home, *, final_only, release):
        assert final_only is final and release == version
        assert all(args[args.index("--release") + 1] == str(version)
                   for script, args in calls if script != "practice/prepare.py")
        assert (source, home) == (media, output)
        assert not (home / "verified.json").exists()
        assert len(list(home.glob("work-*/base/*/root.img"))) == 1
        assert [args[0] for script, args in calls if script == "first_class.py"] == modes
        assert [args[0] for script, args in calls if script == "first_class_negative.py"] == modes
        return {"checked": True}

    monkeypatch.setattr(suite, "verify", verify)
    suite.rehearse(media, output, node, final_only=final, release=version)
    assert not list(output.glob("work-*"))
    summary = json.loads((output / "summary.json").read_bytes())
    assert summary.pop("scratch_removed") is True and summary["temporary_file_bytes"] > 0
    assert summary["release"] == f"R10.49.{version}"
    assert "디스크 여유 변화" in capsys.readouterr().out
    assert summary == json.loads((output / "verified.json").read_bytes())
    assert all((output / mode / "report.raw").read_bytes() == b"preserve" for mode in modes)
    assert node.read_bytes() == b"original" and len(calls) == 1 + 2 * len(modes)
    with pytest.raises(FileExistsError):
        suite.rehearse(media, output, node, final_only=final)
    assert len(calls) == 1 + 2 * len(modes)


@pytest.mark.parametrize("issue", ["interrupt", "new-file", "symlink", "hardlink", "changed", "replaced"])
def test_failed_or_contaminated_vm_is_never_erased(trial, monkeypatch, issue):
    media, output, node, calls = trial

    def defect(*_, final_only, release):
        assert not final_only and release == 61
        if issue == "interrupt":
            raise InterruptedError
        disk, = output.glob("work-*/base/*/root.img")
        if issue == "new-file":
            (disk.parent / "keep.txt").write_text("save")
        elif issue == "symlink":
            disk.unlink()
            disk.symlink_to(node)
        elif issue == "hardlink":
            disk.unlink()
            disk.hardlink_to(node)
        elif issue == "replaced":
            path = disk.with_suffix(".part")
            path.write_bytes(b"disk")
            path.replace(disk)
        else:
            disk.write_bytes(b"different")
        return {}

    monkeypatch.setattr(suite, "verify", defect)
    with pytest.raises((InterruptedError, ValueError)):
        suite.rehearse(media, output, node)
    assert len(list(output.glob("work-*/base/*/root.img"))) == 1
    assert node.read_bytes() == b"original"
    assert not (output / "verified.json").exists() and not (output / "summary.json").exists()


@pytest.mark.parametrize("issue", ["missing-input", "output-in-input", "reused-parent"])
def test_invalid_media_and_output_fail_before_image_creation(trial, issue):
    media, output, node, calls = trial
    if issue == "missing-input":
        node = media / "missing"
    elif issue == "output-in-input":
        output = media / "trial"
    else:
        output = output.parent
    with pytest.raises((FileExistsError, ValueError)):
        suite.rehearse(media, output, node)
    assert not calls and (media / "node.tar.gz").read_bytes() == b"original"


@pytest.mark.parametrize("event", ["stable", "changed", "missing", "invalid-report"])
def test_retirement_rechecks_inputs_after_guest_without_copying_again(tmp_path, monkeypatch, event):
    arm = suite.arm
    calls = []
    media = tmp_path / "originals"
    listing = b"issued"

    def verify(home, mode, data, recheck, *, release):
        assert (home, mode, data, release) == (tmp_path, "update", listing, 63)
        calls.append("review" if recheck else "collect")
        if event == "invalid-report" and recheck:
            raise ValueError("Report changed")

    def inventory(source, mode, *, release):
        assert (source, mode, release) == (media, "update", 63)
        calls.append("rehash")
        if event == "missing":
            raise FileNotFoundError
        return b"replaced" if event == "changed" else listing

    monkeypatch.setattr(arm, "manifest", inventory)
    monkeypatch.setattr(arm, "verify", verify)
    monkeypatch.setattr(arm, "_release_clone", lambda *args: calls.append("retire"))
    args = tmp_path, 77, {}, listing, media, "update", 63
    if event == "stable":
        arm._finish_trial(*args)
        assert calls == ["collect", "rehash", "review", "retire"]
    else:
        with pytest.raises(FileNotFoundError if event == "missing" else ValueError):
            arm._finish_trial(*args)
        assert calls == ["collect", "rehash"] + (["review"] if event == "invalid-report" else [])


@pytest.mark.parametrize("issue", ["none", "symlink", "hardlink", "new-tar", "root-replaced", "folder-replaced"])
def test_guest_image_cleanup_is_bound_to_this_launch(tmp_path, issue, capsys):
    arm = suite.arm
    home = tmp_path.resolve() / "guest"
    home.mkdir(mode=0o700)
    keep = tmp_path / "other"
    keep.write_bytes(b"keep")
    for name in (*arm.run.ASSETS, "input.tar"):
        (home / name).write_bytes(b"test")
    (home / "report.raw").write_bytes(b"evidence")
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY)
    try:
        staged = {p: arm._image_identity(fd, p) for p in (*arm.run.ASSETS, "input.tar")}
        disk = home / "root.img"
        disk.write_bytes(b"data")
        target = home / "input.tar"
        if issue in ("symlink", "hardlink"):
            target.unlink()
            if issue == "symlink":
                target.symlink_to(keep)
            else:
                target.hardlink_to(keep)
        elif issue == "new-tar":
            target.write_bytes(b"updated")
        elif issue == "root-replaced":
            (home / "other").write_bytes(b"copy")
            (home / "other").replace(disk)
        elif issue == "folder-replaced":
            home.rename(tmp_path / "first")
            home.mkdir(mode=0o700)
        if issue == "none":
            arm._release_clone(home, fd, staged)
            assert os.listdir(fd) == ["report.raw"]
            assert f"파일 크기 {4 * len(staged)}바이트" in capsys.readouterr().out
        else:
            with pytest.raises(ValueError):
                arm._release_clone(home, fd, staged)
            assert set(os.listdir(fd)) == {*staged, "report.raw"}
            assert "정리 완료" not in capsys.readouterr().out
        assert keep.read_bytes() == b"keep"
    finally:
        os.close(fd)
