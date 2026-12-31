"""Recover a synthetic .61 installation from a final backup and a detached record.

Run on Apple Silicon using python3.12 -IB. The test supplies only the pristine
replacement, the final archive and separately saved evidence to the recovery
tool. It cannot be pointed at an existing classroom or an existing backup.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_mac_ide_recovery as mac
from check_setup_first_class import qa_timeout
from scripts.maintenance.qa_run import attempt
from scripts.portal_setup import ide_recovery, operations
from scripts.qa_files import _cli_path, _read

DENIALS = {
    "bad_archive_digest": "digest", "later_file": "final_source",
    "record_reuse": "destination", "bad_record_digest": "record",
    "changed_closures": "record", "wrong_confirmation": "confirmation", "second_restore": "fresh",
}


def _different(text):
    return text[:-1] + ("b" if text[-1] == "a" else "a")


def _active(data):
    # Only on the two stopped synthetic installations, before seal and after restore.
    uri = (data / "state.sqlite3").as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return db.execute("SELECT COUNT(*) FROM platform_sessions WHERE revoked_at IS NULL").fetchone()[0]


@contextmanager
def _isolate(stage, reference):
    # Never discard the diagnostic copy on failure. Block traversal while the
    # separate process rehearses and restores, including its failing attempts.
    assert reference == stage / "offline/data" and reference.resolve(strict=True) == reference
    old = reference.parent
    fd = os.open(old, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        assert before.st_uid == os.getuid() != 0 and os.path.samestat(old.lstat(), before)
        try:
            os.fchmod(fd, 0)
            assert not os.access(reference, os.R_OK)
            yield
            assert not os.access(reference, os.R_OK) and os.path.samestat(old.lstat(), before)
        finally:
            os.fchmod(fd, stat.S_IMODE(before.st_mode))
    finally:
        os.close(fd)


class FinalBackup:
    def __init__(self, tool):
        self.binary = _read(tool, 16 << 20)
        self.rejected = []
        self.failure = ""

    def _run(self, op, action, *options, expected, record=None, archive=None):
        command = [sys.executable, "-ISB", self.tool, action, "--profile", op.stage / "classroom.json",
                   "--kits", op.kits, "--archive", archive or self.archive, "--record", record or self.record,
                   "--json", *options]
        child = subprocess.run(command, cwd=op.stage, env=op.env, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=qa_timeout(750))
        reply = json.loads(child.stdout)
        assert type(reply) is dict
        assert reply["release"] == "R10.49.61" and reply["action"] == action
        assert reply["production_approved"] is False and reply["signed"] is False
        code = reply.get("code")
        assert isinstance(code, str) and re.fullmatch("[a-z_]{1,64}", code)
        success = expected not in DENIALS
        if (child.returncode != (0 if success else 1) or reply["ok"] is not success
                or code != DENIALS.get(expected, expected)):
            # Surface only a known error code, never a message, path, SID or raw JSON.
            known = code in operations.HINTS or code in ide_recovery.HINTS or code in {"final_source", "record"}
            self.failure = action + "/" + (code if known else "unknown")
            raise RuntimeError("Unexpected final backup result")
        if success:
            assert reply["snapshot_id"] == self.sid
            for key, counts in self.counts.items():
                assert reply[key] == counts and all(type(value) is int for value in reply[key].values())
            if action == "seal":
                assert reply["latest_data_compared"] is True
            else:
                assert reply["started"] is False and reply["restored"] is (action == "restore")
                assert reply["latest_data_compared"] is False and reply["access_review_required"] is True
                assert reply["access_review_confirmed"] is (action == "restore")
        else:
            self.rejected.append(expected)
        return reply

    def seal(self, op, reference, snapshot, comparison):
        assert reference == op.stage / "s/data" and _active(reference) > 0
        self.tool = op.stage / "Autograde-Continuity.pyz"
        with self.tool.open("xb") as program:
            program.write(self.binary)
        self.archive, self.pin, self.sid = snapshot
        self.record = op.stage / "detached"
        self.counts = {key: comparison[key] for key in ("official", "roster_counts", "history_counts")}
        self.counts["ide_history"] = {k: v for k, v in mac.IDE_HISTORY.items() if type(v) is int}
        self._run(op, "seal", "--sha256", _different(self.pin), expected="bad_archive_digest")
        assert not self.record.exists()
        later = reference / "synthetic-unpublished.txt"
        with later.open("xb") as output:
            output.write(b"new synthetic file, not yet included in the backup")
        self._run(op, "seal", "--sha256", self.pin, expected="later_file")
        assert not self.record.exists() and later.read_bytes().startswith(b"new synthetic")
        later.unlink()
        receipt = self._run(op, "seal", "--sha256", self.pin, expected="sealed")
        self.record_pin = receipt["record_sha256"]
        assert re.fullmatch("[0-9a-f]{64}", self.record_pin)
        assert {p.name for p in self.record.iterdir()} == {"proof.json", "closures.json"}
        self.fingerprints = self._fingerprints()
        assert self.fingerprints["proof.json"].hex() == self.record_pin
        proof = json.loads(_read(self.record / "proof.json", 8192))
        assert proof["schema"] == "autograde.final-backup.v1"
        assert proof["snapshot_id"] == self.sid and proof["archive_sha256"] == self.pin
        assert proof["closure_sha256"] == self.fingerprints["closures.json"].hex()
        assert all(proof[k] == counts for k, counts in self.counts.items())
        self._run(op, "seal", "--sha256", self.pin, expected="record_reuse")
        assert self._fingerprints() == self.fingerprints

    def _fingerprints(self):
        return {name: sha256(_read(self.record / name, 16 << 20)).digest()
                for name in ("proof.json", "closures.json")}

    def restore(self, op, root, reference, snapshot):
        assert snapshot == (self.archive, self.pin, self.sid)
        assert root == op.stage / "s" and root.resolve(strict=True) == root
        pilot = (root / "pilot.csv").read_bytes()

        def empty():
            assert not any((root / "data").iterdir()) and (root / "pilot.csv").read_bytes() == pilot
            assert not any(os.path.lexists(root / "run" / name) for name in ("supervisor.lock", "control.sock"))

        with _isolate(op.stage, reference):
            empty()
            evidence = ("--record-sha256", self.record_pin)
            self._run(op, "rehearse", "--record-sha256", _different(self.record_pin), expected="bad_record_digest")
            empty()
            altered = op.stage / "altered"
            shutil.copytree(self.record, altered)
            with (altered / "closures.json").open("ab") as stream:
                stream.write(b" ")
            self._run(op, "rehearse", *evidence, record=altered, expected="changed_closures")
            empty()
            self._run(op, "rehearse", *evidence, expected="rehearsed")
            empty()
            # Only a synthetic, frozen class can make this attestation automatically.
            # A real operator must independently verify the latest external records.
            def activate(sid, expected):
                return self._run(op, "restore", *evidence, "--confirm-access-review", sid, expected=expected)

            activate(_different(self.sid), "wrong_confirmation")
            empty()
            activate(self.sid, "restored")
            assert _active(root / "data") == 0
            activate(self.sid, "second_restore")
            assert self._fingerprints() == self.fingerprints and sha256(self.archive.read_bytes()).hexdigest() == self.pin
            assert (self.tool.read_bytes() == self.binary and not os.path.lexists(root / "run/supervisor.lock"))

    def receipt(self):
        assert self.rejected == list(DENIALS)
        return dict(original_unreadable_during_recovery=True, latest_data_compared=False,
                    proof_and_closure_hashes_checked=True, access_review_required=True,
                    synthetic_confirmation=True, rehearse_passed=True,
                    seal_counts=self.counts, rejected=self.rejected, tool_sha256=sha256(self.binary).hexdigest())


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("tool", "media", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    adapter = FinalBackup(args.tool)
    with attempt(args.output, args.media) as (work, summary):
        report = mac.trial(args.media, work, args.edition, detached=adapter)
        assert report["restore_history_verified"] is False and report["detached"] == adapter.receipt()
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        summary.update(passed=True, production_approved=False, result=report, temporary_file_bytes=size)
    print("Offline synthetic final backup and replacement verified.")


if __name__ == "__main__":
    main()
