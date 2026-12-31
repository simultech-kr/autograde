"""The archived offline rehearsal checker must never run an installation or a build command."""
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional build evidence requires macOS or Linux", allow_module_level=True)

from tests.isolated import check_build_rehearsal as checker


@pytest.fixture(scope="module")
def media():
    location = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    source = Path(location or checker.ROOT.parent / "output").resolve()
    if not location and not (source / checker.kit.NAME).is_file():
        pytest.skip("Supply the reviewed rehearsal command and portal archive directory")
    return source


@pytest.fixture(scope="module")
def originals(media):
    return checker.kit.build(media, media / checker.kit.NAME, check=True), checker.kit.profiles(media)


def test_saved_evidence_only_rebuilds_the_checker_in_memory(media, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Verification must not run a rehearsal, load kit code, extract or write files")

    seen = []
    build = checker.kit.build

    def check(src, output, *, check):
        assert src == media and output == media / checker.kit.NAME and check is True
        seen.append(output)
        return build(src, output, check=True)

    monkeypatch.setattr(checker.kit, "build", check)
    monkeypatch.setattr(checker.kit, "_write", forbidden)
    monkeypatch.setattr(checker.school, "build", forbidden)
    monkeypatch.setattr(checker.rehearsal, "_target", forbidden)
    monkeypatch.setattr(checker.rehearsal, "_extract", forbidden)
    monkeypatch.setattr(checker, "run", forbidden)
    monkeypatch.setattr(checker, "TemporaryDirectory", forbidden)
    monkeypatch.setattr(checker.subprocess, "Popen", forbidden)
    answer = checker.verify(media)
    assert seen == [media / checker.kit.NAME]
    assert answer["verified"] and answer["recorded_target"] == "macos-arm64"
    assert not any(answer[k] for k in ("production_approved", "services_started", "installed", "built_now"))
    assert answer["recorded_builds"] == 4 and answer["regression_cases"] == 53
    assert answer["inputs_only"] == ["google-ubuntu-amd64", "google-ubuntu-arm64",
                                     "standard-ubuntu-amd64", "standard-ubuntu-arm64"]


@pytest.fixture
def evidence(monkeypatch, tmp_path, originals):
    records = tmp_path.resolve()
    for name in ("build-tests", "build-tool", "probe-tests"):
        filename = name + ".json"
        (records / filename).write_bytes((checker.ASSETS / filename).read_bytes())
    monkeypatch.setattr(checker, "ASSETS", records)
    program, catalog = originals
    monkeypatch.setattr(checker.kit, "build", lambda src, dest, *, check: program if check else None)
    monkeypatch.setattr(checker.kit, "profiles", lambda src: catalog)
    return records


MAC = "profiles.google-macos-arm64."
NEW = MAC + "new."
TIMING = NEW + "timings."


@pytest.mark.parametrize("file, field, value", [
    ("build-tool", "tool", "other.pyz"), ("build-tool", "sha256", "altered"),
    ("build-tool", "bytes", -1), ("build-tool", "production_approved", 0),
    ("probe-tests", "tests", 52), ("probe-tests", "skipped", False),
    ("probe-tests", "scratch_removed", False), ("probe-tests", "modules", ["rehearsal_inputs"]),
    ("build-tests", "target", "ubuntu-amd64"), ("build-tests", "passed", 1),
    ("build-tests", "scratch_removed", False), ("build-tests", "services_started", True),
    ("build-tests", "profiles.standard-ubuntu-arm64.live", True),
    ("build-tests", "profiles.standard-ubuntu-amd64.previous", {}),
    ("build-tests", "profiles.google-ubuntu-arm64.kit_sha256", "changed"),
    ("build-tests", "profiles.standard-ubuntu-amd64.packages", 88),
    ("build-tests", "profiles.standard-macos-arm64.previous.cache_created", True),
    ("build-tests", "profiles.standard-macos-arm64.new.release", "3d1ca87cd4ba"),
    ("build-tests", MAC + "live", False), ("build-tests", MAC + "existing_directory_rejected", False),
    ("build-tests", MAC + "cross_edition_rejected", 1),
    ("build-tests", MAC + "previous.installer_sha256", "swapped"),
    ("build-tests", NEW + "cache_created", False), ("build-tests", NEW + "temporary_removed", False),
    ("build-tests", NEW + "ok", False), ("build-tests", NEW + "timed_out", True),
    ("build-tests", NEW + "web_verified", 1), ("build-tests", NEW + "verified_packages", 80),
    ("build-tests", NEW + "command_timeout_seconds", 3600), ("build-tests", NEW + "argv", ["private"]),
    ("build-tests", TIMING + "pip.calls", 1), ("build-tests", TIMING + "python_check.calls", 12),
    ("build-tests", TIMING + "venv.calls", True), ("build-tests", TIMING + "next_build.total_ms", 0),
    ("build-tests", TIMING + "npm_ci.longest_ms", 1.0),
    ("build-tests", TIMING + "next_build", dict(total_ms=900001, longest_ms=900001, calls=1)),
    ("build-tests", TIMING + "pip", dict(total_ms=101, longest_ms=50, calls=2)),
    ("build-tests", TIMING + "pip", dict(total_ms=1, longest_ms=2, calls=2)),
    ("build-tests", TIMING + "extra", {"log": "private"}),
])
def test_rejects_invalid_counts_unverified_builds_and_private_fields(media, evidence, file, field, value):
    path = evidence / (file + ".json")
    data = cursor = json.loads(path.read_bytes())
    *keys, last = field.split(".")
    for key in keys:
        cursor = cursor[key]
    cursor[last] = value
    raw = json.dumps(data).encode()
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        checker.verify(media)
    assert path.read_bytes() == raw


def test_duplicate_keys_in_an_otherwise_valid_record_are_rejected(media, evidence):
    path = evidence / "probe-tests.json"
    path.write_bytes(b'{"tests":53,' + path.read_bytes().lstrip()[1:])
    with pytest.raises(ValueError):
        checker.verify(media)


@pytest.mark.parametrize("extra", [[], ["--verify", "--output", "/tmp/unused"]])
def test_choose_only_one_mode(extra):
    with pytest.raises(SystemExit) as error:
        checker._parse(["--media", "/tmp/unused", *extra])
    assert error.value.code == 2
    _, args = checker._parse(["--media", "/tmp/unused", "--verify"])
    assert args.verify and args.output is None
    _, args = checker._parse(["--media", "/tmp/unused", "--output", "/tmp/unused"])
    assert not args.verify and args.output == Path("/tmp/unused")
