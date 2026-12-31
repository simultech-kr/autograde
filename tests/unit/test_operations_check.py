"""Run the standalone v2 checker against synthetic submissions and six reviewed source manifests."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import os
import sqlite3
import stat
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The installed diagnostic requires POSIX file operations.", allow_module_level=True)

from autograde.platform_grader import InfrastructureGradingError
from scripts import build_operations_check as kit
from scripts.operations_check import profile
from scripts.portal_installer.prepare import verified_server
from test_grading_check import COURSE, MEDIA, RUNNER_IMAGE, SECRET, SID, _put, fail_sandbox, invoke, room
from test_grading_recovery import retry_interrupted

SCHEMA = "autograde.grading-check.v2"
EDITIONS = [(edition, revision) for edition in ("standard", "google") for revision in (1, 2, 3)]


@pytest.fixture(scope="module")
def sources():
    if not MEDIA.exists() and not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply the archived portal review ZIPs")
    examples = {}
    for edition, revision in EDITIONS:
        version = profile.COMMITS[revision][:12]
        folder = MEDIA / ("Autograde-Portal-Review-" + version) / "candidate/portal"
        raw = (folder / f"Autograde-Portal-{edition}.zip").read_bytes()
        assert sha256(raw).hexdigest() == profile.INSTALLERS[edition, revision]
        with ZipFile(BytesIO(raw)) as archive:
            pin = sha256(archive.read(edition + ".tar.gz")).hexdigest()
        files = verified_server(BytesIO(raw), edition, pin)
        assert json.loads(files["RELEASE.json"])["source_commit"] == profile.COMMITS[revision]
        names = ["source/.autograde-source-manifest.json"]
        manifest = json.loads(files[names[0]])
        compact = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        assert profile.RELEASES[compact] == (edition, revision)
        names.extend(f"source/src/autograde/{module}.py" for module in profile.MODULES)
        examples[edition, revision] = {name: files[name] for name in names}
    return examples


@pytest.fixture
def installed(room):
    root, harness, original = room
    # Run the unmodified entry point in its own isolated interpreter. The legacy
    # fixture's executable and the updater's release table stay independent.
    program = original.parent / "v2" / kit.PROGRAM
    _put(program, kit.program())
    return root, harness, program


@pytest.mark.parametrize("room", [(e, n, platform) for e, n in EDITIONS for platform in ("macos", "ubuntu")],
                         indirect=True)
def test_verified_release_controls_which_worker_details_can_be_attributed(installed, capsys):
    root, _, _ = installed
    manifest = json.loads((root / "source/.autograde-source-manifest.json").read_bytes())
    compact = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    edition, revision = profile.RELEASES[compact]
    row = invoke(installed, "--json")
    assert (row["schema"], row["release"], row["edition"]) == (SCHEMA, profile.COMMITS[revision][:12], edition)
    assert row["platform"] == json.loads((root / "deployment.json").read_bytes())["platform"]
    assert row["status"] == "clear" and row["counts"]["waiting"] == 1 and row["production_approved"] is False

    # A rollback can leave a new worker's log lines beside the older installation.
    fail_sandbox(installed, capsys, "runner_image_missing")
    row = invoke(installed, "--json", "--course", COURSE, code=1)
    assert row["schema"] == SCHEMA and row["scope"] == "course" and row["status"] == "interrupted"
    assert row["counts"]["sandbox_execution_failed"] == row["counts"]["latest"] == 1
    expected = "runner_image_missing" if revision == 3 else "unknown"
    assert row["events"][expected] == sum(row["events"].values()) == 1
    text = invoke(installed, code=1)
    assert ("bundle_runner_image_missing" in text) == (revision == 3)
    assert ("단계 미확인" in text) == (revision != 3)


@pytest.mark.parametrize("room", [("standard", 3, "macos")], indirect=True)
class TestCurrent:
    @pytest.mark.parametrize("phase", sorted(profile.PHASES))
    def test_real_worker_event_and_operator_guidance(self, installed, capsys, phase):
        root, harness, _ = installed
        if phase.startswith("fixed_stdio_execution_"):
            error = InfrastructureGradingError("fixed_stdio_execution_failed", SECRET)
            error.operator_phase = phase
            harness.grader.error = error
            assert harness.processor.process(SID).state == "infra_failed"
            emitted = capsys.readouterr().err
            assert SID in emitted and SECRET not in emitted
            _put(root / "logs/portal.log", (SECRET + "\n" + emitted).encode())
        else:
            fail_sandbox(installed, capsys, phase)
        row = invoke(installed, "--json", "--receipt-stdin", stdin=SID + "\n", code=1)
        assert row["schema"] == SCHEMA and row["scope"] == "receipt" and row["log"] == "complete"
        assert row["counts"]["sandbox_execution_failed"] == 1
        assert row["events"][phase] == sum(row["events"].values()) == 1
        title, action = profile.PHASES[phase]
        html = invoke(installed, "--html", code=1)
        assert all(text in html for text in (title, action, "bundle_" + phase))

    def test_live_rechecks_do_not_reuse_details_or_modify_the_receipt(self, installed, capsys):
        _, harness, _ = installed
        receipt = harness.state.get_bundle_receipt(SID)
        with closing(sqlite3.connect(harness.state.database)) as reader:
            assert reader.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
            first = fail_sandbox(installed, capsys, "runner_image_inspect_timeout")
            assert invoke(installed, "--json", code=1)["events"]["runner_image_inspect_timeout"] == 1
            retry_interrupted(harness.state, course_key=COURSE, submission_id=SID,
                              failure_at=first.updated_at, actor_id="teacher")
            queued = invoke(installed, "--json")
            assert queued["status"] == "clear" and queued["counts"]["waiting"] == 1
            second = fail_sandbox(installed, capsys, "runner_image_missing")
            repeated = invoke(installed, "--json", code=1)
            assert repeated["counts"]["repeated"] == 1 and repeated["log"] == "not_needed"
            assert not any(repeated["events"].values())
            retry_interrupted(harness.state, course_key=COURSE, submission_id=SID,
                              failure_at=second.updated_at, actor_id="teacher")
            harness.grader.error = None
            assert harness.processor.process(SID).state == "published"
            clear = invoke(installed, "--json", "--receipt-stdin", stdin=SID)
            assert clear["status"] == "clear" and clear["counts"]["published"] == 1
            assert not any(clear["events"].values()) and harness.state.get_bundle_receipt(SID) == receipt

    def test_other_failures_do_not_trigger_sandbox_recovery(self, installed):
        _, harness, _ = installed
        harness.builder.error = FileNotFoundError(SECRET)
        harness.processor.process(SID)
        row = invoke(installed, "--json", code=1)
        assert row["schema"] == SCHEMA and row["status"] == "review"
        assert row["counts"]["other_failures"] == sum(row["counts"].values()) == 1
        assert not any(row["events"].values())
        assert "이 접수로 채점 복구" not in invoke(installed, "--html", code=1)

    @pytest.mark.parametrize("module", ["platform_grader", "platform_runner_image"])
    def test_rechecks_new_runtime_module_fingerprints(self, installed, module):
        root, _, _ = installed
        assert invoke(installed, "--json")["status"] == "clear"
        _put(root / f"source/src/autograde/{module}.py", SECRET.encode())
        assert invoke(installed, "--json", code=2) == dict(
            schema=SCHEMA, status="unavailable", error="release", production_approved=False)

    def test_matching_local_metadata_cannot_authorize_an_unreviewed_manifest(self, installed):
        root, _, _ = installed
        record = json.loads((root / "installation.json").read_bytes())
        manifest = record["source_manifest"]
        manifest["src/autograde/platform_grader.py"] = sha256(SECRET.encode()).hexdigest()
        _put(root / "source/src/autograde/platform_grader.py", SECRET.encode())
        _put(root / "source/.autograde-source-manifest.json", json.dumps(manifest).encode())
        stamp = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        record["release_id"] = "campus-" + stamp[:16]
        _put(root / "installation.json", json.dumps(record).encode())
        assert invoke(installed, "--json", code=2) == dict(
            schema=SCHEMA, status="unavailable", error="release", production_approved=False)

    def test_conflicting_log_hints_never_name_a_specific_cause(self, installed, capsys):
        root, _, _ = installed
        fail_sandbox(installed, capsys, "runner_image_missing")
        log = root / "logs/portal.log"
        raw = log.read_bytes()
        _put(log, raw + raw.replace(b"runner_image_missing", b"runner_image_inspect_timeout"))
        row = invoke(installed, "--json", "--receipt-stdin", stdin=SID, code=1)
        assert row["events"]["ambiguous"] == sum(row["events"].values()) == 1
        report = invoke(installed, "--html", code=1)
        assert "구분 불가" in report and "bundle_runner_image_" not in report

    def test_saved_report_is_private_and_never_replaced(self, installed, capsys):
        root, _, tool = installed
        fail_sandbox(installed, capsys, "runner_image_missing")
        output = tool.parent / "점검.html"
        assert "새 HTML" in invoke(installed, "--receipt-stdin", "--save", output, stdin=SID, code=1)
        report = output.read_text()
        assert stat.S_IMODE(output.stat().st_mode) == 0o600 and "default-src 'none'" in report
        assert all(part in report for part in ("채점 중단 1건", "지정 이미지 조회 실패", "Docker 연결"))
        private = (str(root), COURSE, SID, SECRET, RUNNER_IMAGE, "s001", "bundle_rcp_01")
        assert all(text not in report for text in private)
        for path in (output, root / "logs/report.html"):
            assert "폴더" in invoke(installed, "--save", path, code=2)
        assert output.read_text() == report and not (root / "logs/report.html").exists()


def test_package_fingerprints_and_non_overwrite(tmp_path):
    assert set(profile.INSTALLERS) == set(profile.RELEASES.values()) == set(EDITIONS)
    assert len(profile.RELEASES) == len(EDITIONS)
    assert profile.installation.releases is profile.prior and 3 not in profile.prior.COMMITS
    assert not set(profile.PHASES).intersection(profile.events._PHASES)
    path = tmp_path.resolve() / (kit.NAME + ".zip")
    record = kit.build(path)
    assert record == kit.build(path, check=True)
    assert record["archive_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert record["tool_sha256"] == sha256(kit.program()).hexdigest()
    assert record["production_approved"] is False and record["verified"] is True
    with ZipFile(path) as package:
        prefix = kit.NAME + "/"
        names = ("START.txt", kit.PROGRAM)
        assert sorted(package.namelist()) == sorted(prefix + name for name in (*names, "SHA256SUMS"))
        assert package.read(prefix + kit.PROGRAM) == kit.program() != kit.baseline.program()
        assert package.read(prefix + "SHA256SUMS") == "".join(
            f"{sha256(package.read(prefix + name)).hexdigest()}  {name}\n" for name in names).encode()
    path.write_bytes(b"preserve")
    for check in (False, True):
        with pytest.raises(ValueError):
            kit.build(path, check=check)
    assert path.read_bytes() == b"preserve"
