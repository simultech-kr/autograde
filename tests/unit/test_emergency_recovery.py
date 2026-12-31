"""Run the real recovery CLI against private synthetic receipts and simulated host commands."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("fcntl", reason="Ubuntu recovery uses POSIX private files and directory locks")
from scripts.portal_installer import emergency as tool


SNAPSHOT = "20240102T030405Z-012345abcdef"
CREATED = "2024-01-02T03:04:05Z"
ORIGIN, TARGET = "1"*64, "2"*64
RELEASE = "test-1234567890abcdef"
TOTALS = dict(receipts=4, results=3, published=2)
PRIVATE = "synthetic-private"
CHECKS = dict(closure_history_source="record", closure_history_compared=True, external_digest_checked=True,
              submission_history_compared=False, identity_history_compared=False, seat_history_compared=False,
              assignment_history_compared=False)


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def write(path, data):
    path.write_bytes(data)
    path.chmod(0o600)
    return sha256(data).hexdigest()


class Trial:
    """The external ledger is independent of the files used by the tool."""

    def __init__(self, tmp, capsys):
        self.capture = capsys
        self.root, self.vault = tmp / "server", tmp / PRIVATE
        self.data = self.root / "data"
        self.data.mkdir(parents=True)
        self.vault.mkdir(mode=0o700)
        self.archive = self.vault / "archive.tar.gz"
        self.pins = {"sha256": write(self.archive, b"synthetic backup")}
        self.host = ORIGIN
        self.calls = []
        self.rehearsal_hook = lambda: None
        self.trial_checks = dict(CHECKS)
        self.config = dict(release=tool.RELEASE, edition="standard", cpu="arm64",
                           configuration="3"*64, rubrics=False)
        self.info = dict(snapshot_id=SNAPSHOT, created_at=CREATED, source_root=str(self.data),
                         release_id=RELEASE, checks={})
        write(self.data / "state.sqlite3", b"synthetic")
        inventory, _ = tool.base.inventory(self.data, self.data, RELEASE, False, self.pins["sha256"])
        self.publications = {name: sha256(name.encode()).hexdigest() for name in tool.review.GROUPS}
        self.doc = dict(version=2, publications=self.publications.copy(), transfer=dict(
            schema=1, phase="source", installation=self.config.copy(), archive=self.pins["sha256"],
            source_check=inventory, content="4"*64, machine=ORIGIN, origin=ORIGIN, counts=TOTALS,
            production_approved=False))
        self.pins["source-sha256"] = write(self.vault / "source.json", encode(self.doc))

    def command(self, root, name, *args):
        assert root == self.root and args[:3] == (self.archive, "--sha256", self.pins["sha256"])
        if name == "verify-backup":
            return self.info
        assert name == "rehearse-restore"
        if args[3] == "--compare-data-root":
            assert args[4] == self.data and self.host == TARGET
            self.calls.append("compare")
            counts = {k: dict(backup=n, reference=n, missing=0, extra=0, changed=0) for k, n in TOTALS.items()}
            checks = dict(submission_history_compared=True, identity_history_compared=True,
                          closure_history_compared=True)
            return dict(snapshot_id=SNAPSHOT, restored=False, services_started=False, offline_checks_passed=True,
                        access_review_required=False, submission_comparison=counts, checks=checks)
        assert args[3:] == ("--closure-history", self.vault / "closure.json", "--closure-sha256",
                            sha256(b"ledger").hexdigest())
        self.calls.append("review")
        self.rehearsal_hook()
        return dict(snapshot_id=SNAPSHOT, restored=False, services_started=False, offline_checks_passed=True,
                    access_review_required=True, access_review_confirmed=False, submission_comparison=None,
                    checks=self.trial_checks)

    def child(self, words, **kwargs):
        assert kwargs["cwd"] == self.root and kwargs["capture_output"]
        if "export-closure-history" in words:
            assert self.host == ORIGIN and words[-2:] == ["--output", self.vault / "closure.json"]
            self.calls.append("export")
            result = dict(sha256=write(words[-1], b"ledger"))
        else:
            self.calls.append("apply")
            assert self.host == TARGET and not any(self.data.iterdir())
            assert words == [sys.executable, "-ESB", self.root / "source/scripts/deploy/deploy.py", "restore",
                             "--profile", self.root / "deployment.json", "--archive", self.archive, "--sha256",
                             self.pins["sha256"], "--closure-history", self.vault / "closure.json",
                             "--closure-sha256", self.pins["closure-sha256"], "--confirm-access-review", SNAPSHOT]
            write(self.data / "state.sqlite3", b"restored")
            marker = self.data / ".operations/backup-status.json"
            marker.parent.mkdir()
            write(marker, encode(dict(status="restored", snapshot_id=SNAPSHOT, last_success_at=CREATED)))
            result = dict(snapshot_id=SNAPSHOT, started=False, data_root=str(self.data), release_id=RELEASE,
                          restored=True, access_review_required=True, access_review_confirmed=True, checks=CHECKS)
        return SimpleNamespace(returncode=0, stdout=encode(dict(ok=True, result=result)), stderr=PRIVATE.encode())

    def argv(self, phase):
        args = [phase, "--root", str(self.root), "--vault", str(self.vault), "--archive", str(self.archive)]
        for name, value in self.pins.items():
            args.extend(("--" + name, value))
        if phase == "restore":
            args.extend(("--confirm-changes-reviewed", "--confirm-access-review", SNAPSHOT))
        return args

    def cli(self, phase, *, argv=None, error=None):
        mask = os.umask(0o077)
        try:
            code = tool.main(self.argv(phase) if argv is None else argv)
        finally:
            os.umask(mask)
        captured = self.capture.readouterr()
        assert not captured.err and PRIVATE not in captured.out and str(self.root) not in captured.out
        result = json.loads(captured.out)
        assert result["production_approved"] is False
        if error:
            assert code == 1 and result["ok"] is False and result["error"] == error
            if phase == "restore" and error != "input":
                assert result["next"] == "stop_and_inspect"
            return result
        assert code == 0 and result["ok"] is True and result["phase"] == phase
        assert result["snapshot_id"] == SNAPSHOT and result["running"] is False
        assert result["access_review_confirmed"] is (phase in ("restore", "verify"))
        return result

    def step(self, phase, label, previous):
        result = self.cli(phase)
        path = self.vault / (label + ".json")
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        raw = path.read_bytes()
        assert result["report_sha256"] == sha256(raw).hexdigest()
        assert result["access_review_required"] is (phase != "reserve")
        if phase == "reserve":
            self.pins["closure-sha256"] = sha256((self.vault / "closure.json").read_bytes()).hexdigest()
        assert raw == encode(dict(schema="autograde.emergency.v1", phase=phase, release=tool.RELEASE,
                                  edition=self.config["edition"], cpu=self.config["cpu"], snapshot_id=SNAPSHOT,
                                  created_at=CREATED, archive_sha256=self.pins["sha256"], origin=ORIGIN,
                                  source_sha256=self.pins["source-sha256"], machine=self.host, counts=TOTALS,
                                  closure_sha256=self.pins["closure-sha256"], previous_sha256=self.pins[previous],
                                  production_approved=False, access_review_confirmed=phase == "restore"))
        self.pins[label + "-sha256"] = result["report_sha256"]

    def prepare_target(self):
        self.step("reserve", "reserve", "source-sha256")
        self.host = TARGET
        (self.data / "state.sqlite3").unlink()

    def ready(self):
        self.prepare_target()
        self.step("rehearse", "rehearsal", "reserve-sha256")


@pytest.fixture
def trial(tmp_path, monkeypatch, capsys):
    case = Trial(tmp_path.resolve(), capsys)
    monkeypatch.setattr(tool.boot, "owner", lambda: (None, "test.service"))
    monkeypatch.setattr(tool.check, "site", lambda root, pending, unit: (case.config, RELEASE))
    monkeypatch.setattr(tool.check, "machine", lambda pin: case.host)
    monkeypatch.setattr(tool.review, "review", lambda *args: case.doc)
    monkeypatch.setattr(tool.review, "audit", lambda path: case.publications)
    monkeypatch.setattr(tool.check.transfer_content, "audit", lambda *args: "4"*64)
    monkeypatch.setattr(tool.base, "command", case.command)
    monkeypatch.setattr(tool, "subprocess", SimpleNamespace(run=case.child, DEVNULL=None,
                                                           SubprocessError=RuntimeError))
    return case


@pytest.mark.parametrize("edition", ["google", "standard"])
@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
def test_offline_recovery_and_read_only_reverification(trial, edition, cpu):
    trial.config.update(edition=edition, cpu=cpu)
    trial.doc["transfer"]["installation"] = trial.config.copy()
    trial.pins["source-sha256"] = write(trial.vault / "source.json", encode(trial.doc))
    trial.ready()
    trial.step("restore", "restored", "rehearsal-sha256")
    before = tool.base.index(trial.data)
    reports = {p.name: tool.base.stamp(p.stat()) for p in trial.vault.iterdir()}
    for _ in range(2):
        assert trial.cli("verify")["report_sha256"] == trial.pins["restored-sha256"]
        assert before == tool.base.index(trial.data)
        assert reports == {p.name: tool.base.stamp(p.stat()) for p in trial.vault.iterdir()}
    assert trial.calls == ["export", "review", "review", "review", "apply", "compare", "compare", "compare"]


@pytest.mark.parametrize(("key", "replacement"), [
    ("version", True), ("version", 1), ("version", 2.0), ("other", True), ("transfer.schema", True),
    ("transfer.phase", "restored"), ("transfer.archive", "f"*64), ("transfer.origin", TARGET),
    ("transfer.production_approved", 0), ("transfer.production_approved", True), ("transfer.content", "f"*63),
    ("transfer.counts.published", False), ("transfer.counts.receipts", -1), ("transfer.counts.results", 2**53),
    ("transfer.counts.extra", 1), ("transfer.installation.edition", "legacy"), ("transfer.installation.rubrics", 0),
    ("transfer.installation.configuration", "F"*64), ("transfer.installation.cpu", "x86"),
    ("transfer.installation.release", "old"), ("publications.extra", "0"*64), ("publications.grades", False),
])
def test_malformed_source_rejected_even_with_matching_hash(trial, key, replacement):
    doc = deepcopy(trial.doc)
    parts = key.split(".")
    row = doc
    for name in parts[:-1]:
        row = row[name]
    row[parts[-1]] = replacement
    trial.pins["source-sha256"] = write(trial.vault / "source.json", encode(doc))
    trial.cli("reserve", error="edition" if key.startswith("publications.") else "source")
    assert not trial.calls


@pytest.mark.parametrize("change", ["empty", "truncated", "duplicate", "indented", "oversized", "hardlink",
                                    "symlink", "permissions", "directory"])
def test_private_canonical_receipt_required(trial, change):
    path = trial.vault / "source.json"
    raw = path.read_bytes()
    if change == "hardlink":
        os.link(path, trial.vault / "alias")
    elif change == "symlink":
        path.symlink_to(path.rename(trial.vault / "alias"))
    elif change == "permissions":
        path.chmod(0o640)
    elif change == "directory":
        path.unlink()
        path.mkdir()
    else:
        raw = {"empty": b"", "truncated": raw[:5], "duplicate": b'{"version":2,' + raw[1:],
               "indented": json.dumps(trial.doc, indent=2).encode(), "oversized": b"x"*8193}[change]
        trial.pins["source-sha256"] = write(path, raw)
    trial.cli("reserve", error="source")
    assert not trial.calls


@pytest.mark.parametrize("field", ["machine", "previous_sha256", "source_sha256", "closure_sha256", "snapshot_id",
                                   "access_review_confirmed", "production_approved", "phase", "counts", "extra"])
@pytest.mark.parametrize("name", ["reserve", "rehearsal", "restored"])
def test_matching_digest_cannot_substitute_different_receipt(trial, field, name):
    trial.ready()
    if name == "restored":
        trial.step("restore", "restored", "rehearsal-sha256")
    path = trial.vault / (name + ".json")
    doc = json.loads(path.read_bytes())
    doc[field] = 0 if field in ("production_approved", "access_review_confirmed") else "e"*64
    trial.pins[name + "-sha256"] = write(path, encode(doc))
    trial.cli("verify" if name == "restored" else "restore", error=name)
    assert trial.calls.count("apply") == int(name == "restored")


@pytest.mark.parametrize("change", ["snapshot", "without-snapshot", "without-consent", "neither", "archive",
                                    "source", "closure", "reserve", "rehearsal", "wrong-machine", "same-machine"])
def test_manual_approval_bound_to_rehearsal_on_same_replacement(trial, change):
    trial.ready()
    argv = trial.argv("restore")
    error = "review"
    if change == "snapshot":
        argv[-1] = SNAPSHOT[:-1] + "0"
    elif change == "without-snapshot":
        del argv[-2:]
    elif change == "without-consent":
        argv.remove("--confirm-changes-reviewed")
    elif change == "neither":
        del argv[-3:]
    elif change in ("same-machine", "wrong-machine"):
        trial.host = ORIGIN if change == "same-machine" else "9"*64
        error = "machine" if change == "same-machine" else "rehearsal"
    else:
        option = "--sha256" if change == "archive" else "--" + change + "-sha256"
        argv[argv.index(option) + 1] = "b"*64
        error = "source" if change == "archive" else change
    trial.cli("restore", argv=argv, error=error)
    assert "apply" not in trial.calls and not any(trial.data.iterdir())
    assert not (trial.vault / "restored.json").exists()


@pytest.mark.parametrize("name", ["closure", "source", "reserve", "rehearsal", "archive", "restored"])
def test_inputs_checked_again_after_rehearsal_before_apply(trial, name):
    trial.ready()
    path = trial.archive if name == "archive" else trial.vault / (name + ".json")
    trial.rehearsal_hook = lambda: write(path, b"concurrent update")
    trial.cli("restore", error={"archive": "changed", "restored": "report"}.get(name, name))
    assert path.read_bytes() == b"concurrent update"
    assert "apply" not in trial.calls and not any(trial.data.iterdir())


@pytest.mark.parametrize("key", list(CHECKS))
def test_rehearsal_must_prove_ledger_and_not_claim_unavailable_comparisons(trial, key):
    trial.ready()
    trial.trial_checks[key] = not CHECKS[key]
    trial.cli("restore", error="history")
    assert "apply" not in trial.calls


@pytest.mark.parametrize("name", ["grades", "materials", "exams", "results", "content"])
def test_inconsistent_restoration_never_writes_approved_report(trial, name):
    trial.ready()
    trial.publications[name] = "f"*64
    trial.cli("restore", error="restored")
    assert trial.calls.count("apply") == 1 and (trial.data / "state.sqlite3").is_file()
    assert not (trial.vault / "restored.json").exists()


@pytest.mark.parametrize("suffix", [
    ["--archive", PRIVATE], ["--root", PRIVATE], ["--vault", PRIVATE], ["--sour", PRIVATE],
    ["--confirm-access-review", PRIVATE], ["--confirm-changes-reviewed"], ["--unexpected", PRIVATE],
])
def test_cli_does_not_echo_invalid_input(trial, suffix):
    trial.cli("reserve", argv=trial.argv("reserve") + suffix, error="input")
    assert not trial.calls


def test_busy_vault_and_existing_records_are_preserved(trial):
    with tool.exclusive(trial.vault):
        trial.cli("reserve", error="busy")
    path = trial.vault / "reserve.json"
    write(path, b"earlier attempt")
    trial.cli("reserve", error="report")
    assert not trial.calls and path.read_bytes() == b"earlier attempt"
