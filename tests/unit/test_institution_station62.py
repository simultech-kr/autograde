"""The optional Ubuntu tool check must not publish media or claim a classroom test."""
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Station checks require POSIX file descriptors", allow_module_level=True)

from scripts import build_readiness62
from scripts import build_station62 as kit
from scripts import build_station62_review as review
from scripts import check_institution_release as command
from scripts.receipt_source import institution


@pytest.mark.parametrize("option", [
    ["--release", "61"], ["--release", "62", "--internal-copy", "new"],
    ["--release", "62", "--check-station", "elsewhere"],
])
def test_complete_lab_check_is_exclusive_and_read_only(tmp_path, monkeypatch, option):
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(tmp_path), *option, "--check-lab"])
    monkeypatch.setattr(command, "verify", lambda *a, **kw: pytest.fail("invalid options reached media"))
    with pytest.raises(SystemExit) as exc:
        command.main()
    assert exc.value.code == 2 and not list(tmp_path.iterdir())


def test_approved_lab_toolset_and_copy_substitutions(tmp_path):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Use station and Windows/WSL2 media")
    base, dest = Path(media), tmp_path.resolve()
    actual = institution.check_lab_tools(base)
    assert actual["checked"] and not actual["signed"] and not actual["physical_seats_verified"]
    assert actual["timing_review"]["stations"] == institution.STATION_TOOLS
    assert actual["readiness"]["sha256"] == institution.READINESS_PIN
    folder = "Autograde-Windows-Field-R10.49.62"
    (dest / folder).mkdir()
    for name in (*actual["windows_files"], "SHA256SUMS"):
        (dest / folder / name).write_bytes((base / folder / name).read_bytes())
    for name in (*actual["windows_files"], "SHA256SUMS", "unrelated"):
        change = dest / folder / name
        change.write_bytes(b"changed")
        with pytest.raises(ValueError, match="Windows"):
            institution.check_lab_tools(dest)
        assert change.read_bytes() == b"changed"
        if name != "unrelated":
            change.write_bytes((base / folder / name).read_bytes())


@pytest.mark.parametrize("key,value", [
    ("release", "R10.49.61"), ("sha256", "0" * 64), ("checked", False),
    ("signed", True), ("production_approved", True), ("redistribution_approved", True),
])
def test_complete_check_rejects_wrong_server_tool(monkeypatch, key, value):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Use lab media")
    dest = Path(media)
    monkeypatch.setattr(review, "build", lambda *a, **kw: dict(
        checked=True, stations=institution.STATION_TOOLS, production_approved=False, sha256=institution.REVIEW_PIN))

    def check(source, output, *, check):
        assert check is True and source == dest and output == dest / build_readiness62.NAME
        result = dict(release="R10.49.62", sha256=institution.READINESS_PIN, checked=True,
                      signed=False, production_approved=False, redistribution_approved=False)
        result[key] = value
        return result

    monkeypatch.setattr(build_readiness62, "build", check)
    with pytest.raises(ValueError, match="서버 점검"):
        institution.check_lab_tools(dest)


@pytest.mark.parametrize("args", [
    ["--release", "61"], ["--release", "62", "--internal-copy", "new"],
])
def test_incompatible_options_exit_before_media_access(args, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(tmp_path), *args, "--check-station", "station"])
    monkeypatch.setattr(command, "verify", lambda *a, **kw: pytest.fail("invalid options reached media check"))
    with pytest.raises(SystemExit) as stopped:
        command.main()
    assert stopped.value.code == 2 and not list(tmp_path.iterdir())


def test_optional_check_is_read_only_and_does_not_claim_a_fresh_install(monkeypatch, tmp_path, capsys):
    root = tmp_path.resolve()
    args = ["check", "--release", "62", "--media", str(root)]
    original = dict(update_only=True, issued=institution.ISSUED, production_approved=False)
    monkeypatch.setattr(command, "verify", lambda *a, **kw: dict(original))
    monkeypatch.setattr(sys, "argv", args)
    calls = []

    def inspect(media, folder, cpu, *, check):
        calls.append((media, folder, cpu, check))
        raise ValueError("private material")

    monkeypatch.setattr(kit, "build", inspect)
    command.main()
    assert json.loads(capsys.readouterr().out) == original and not calls
    args.extend(["--check-station", str(root / "station")])
    with pytest.raises(SystemExit) as stopped:
        command.main()
    failed = capsys.readouterr()
    assert stopped.value.code == 1 and not failed.out and "Ubuntu" in failed.err
    assert "private material" not in failed.err and str(root) not in failed.err
    assert calls == [(root, root / "station", "both", True)] and not list(root.iterdir())


def report():
    flags = dict(**kit.package.FLAGS, release="R10.49.62", checked=True)
    pairs = {cpu: dict(**flags, cpu=cpu, sha256=pin, grader_source="classroom",
                       file=f"Autograde-Station-R10.49.62-ubuntu-{cpu}.pyz")
             for cpu, pin in institution.STATION_TOOLS.items()}
    return dict(**flags, kits=pairs, checksums_sha256=institution.STATION_SUMS)


@pytest.mark.parametrize("cpu, key, value", [
    ("arm64", "cpu", "amd64"), ("amd64", "sha256", "a" * 64), (None, "checksums_sha256", "0" * 64),
    ("arm64", "release", "R10.49.61"), ("amd64", "grader_source", "included"), (None, "signed", True),
    ("arm64", "production_approved", True), (None, "redistribution_approved", True),
    (None, "student_distribution_allowed", True), ("amd64", "publisher_verified", True),
])
def test_changed_issue_or_trust_claim_never_passes(monkeypatch, cpu, key, value):
    result = report()
    row = result if cpu is None else result["kits"][cpu]
    row[key] = value
    monkeypatch.setattr(kit, "build", lambda *a, **kw: result)
    with pytest.raises(ValueError):
        institution.check_station(Path("media"), Path("station"))


def test_one_tool_cannot_stand_in_for_both(monkeypatch):
    result = report()
    del result["kits"]["arm64"]
    monkeypatch.setattr(kit, "build", lambda *a, **kw: result)
    with pytest.raises(ValueError):
        institution.check_station(Path("media"), Path("station"))


def test_rechecks_original_bytes_without_touching_or_repairing_files(tmp_path, monkeypatch, capsys):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Original .62 station build inputs required")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    folder = tmp_path.resolve() / "station"
    built = kit.build(media, folder, "both")
    before = {p: p.stat().st_mtime_ns for p in folder.rglob("*")}
    monkeypatch.setattr(command, "verify", lambda *a, **kw: dict(update_only=True))
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(media), "--release", "62",
                                      "--check-station", str(folder)])
    command.main()
    result = json.loads(capsys.readouterr().out)
    assert result == dict(update_only=True, station_check=dict(
        built, checked=True, internal_only=True, student_distribution_allowed=False, publisher_verified=False))
    assert before == {p: p.stat().st_mtime_ns for p in folder.rglob("*")}
    changed = folder / "arm64" / built["kits"]["arm64"]["file"]
    changed.write_bytes(b"modified")
    with pytest.raises(ValueError):
        institution.check_station(media, folder)
    assert changed.read_bytes() == b"modified"
