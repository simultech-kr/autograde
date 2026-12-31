"""Install .61, update to .62, then recover its frozen class without reading the old server.

Apple Silicon, synthetic loopback only. --media is the directory containing
the issued server, portal update and replacement folders. Use one new short
--output directory per edition. Never takes a live installation or backup.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_final_backup as final
import check_mac_receipt_recovery as replacement
from scripts import build_receipt_continuity as build
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path

PINS = {
    build.TOOL: "16ba9357d8772f6f8c4da5cafab05aec7ac6d3389e04856fc83e9b7ac3040849",
    build.COPY: "472e19923f4ac6a56bf4159405e55c65ad32a6263200ee9c16bacd9ee846e8ac",
}


def proxy_ports(count):
    # Match the installer's all-interface bind test. A free ephemeral loopback
    # port on macOS can already be in use on a different interface. Never listen.
    with ExitStack() as stack:
        chosen = []
        for _ in range(64):
            sock = stack.enter_context(socket.socket(socket.AF_INET))
            try:
                sock.bind(("0.0.0.0", 22000 + secrets.randbelow(16000)))
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    continue
                raise
            chosen.append(sock.getsockname()[1])
            if len(chosen) == count:
                return chosen
        raise RuntimeError("No available test proxy ports")


class Detached(final.FinalBackup):
    """Reuse the pinned .61 seal/isolated restoration checks with actual .62 tools."""

    def __init__(self, tools, *, lookup=False):
        if lookup:
            from scripts import build_lookup_continuity as selected
            assert (selected.TOOL, selected.COPY) == (build.TOOL, build.COPY)
            pins = selected.PINS
        else:
            selected, pins = build, PINS
        assert {k: sha256(v).hexdigest() for k, v in tools.items()} == pins
        self.release, self.copy_pin = selected.release, pins[build.COPY]
        self.binary, self.checker = tools[build.TOOL], tools[build.COPY]
        self.rejected, self.copy_codes, self.failure = [], [], ""

    def _command(self, op, tool, action, expected, *options):
        self.failure = action + "/" + expected
        argv = [sys.executable, "-ISB", tool]
        if action != "check_copy":
            argv.extend([action, "--kits", op.kits])
        argv.extend(["--profile", op.stage / "classroom.json", "--json", *options])
        child = subprocess.run(argv, cwd=op.stage, env=op.env, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=final.qa_timeout(750))
        reply = json.loads(child.stdout)
        assert reply["release"] == op.version == self.release.VERSION and reply["action"] == action
        assert reply["production_approved"] is False and reply["signed"] is False
        allowed = {"matched", "rehearsed", "restored", "sealed"}
        ok = expected in allowed
        if reply["code"] != expected:
            known = allowed | set(final.DENIALS.values()) | set(final.operations.HINTS) | {"mismatch"}
            actual = reply["code"] if reply["code"] in known else "unknown"
            self.failure += "/" + actual
            raise RuntimeError("Unexpected continuity result")
        assert reply["ok"] is ok and child.returncode == (0 if ok else 1)
        self.failure = ""
        return reply

    def _run(self, op, action, *options, expected, record=None, archive=None):
        if action != "seal":
            assert not os.access(op.stage / "offline/data", os.R_OK)
        reply = self._command(op, self.tool, action, final.DENIALS.get(expected, expected),
                              "--archive", archive or self.archive, "--record", record or self.record, *options)
        if expected in final.DENIALS:
            self.rejected.append(expected)
        else:
            assert reply["snapshot_id"] == self.sid
            for group, counts in self.counts.items():
                assert reply[group] == counts and all(type(n) is int for n in reply[group].values())
            assert reply["latest_data_compared"] is (action == "seal")
            if action != "seal":
                assert reply["started"] is False and reply["restored"] is (action == "restore")
                assert reply["access_review_required"] is True
                assert reply["access_review_confirmed"] is (action == "restore")
        return reply

    def _copies(self, op):
        # Read independent expectations from seal() memory, never from the copied records.
        transfer = op.stage / "transfer"
        transfer.mkdir(mode=0o700)
        archive = transfer / self.archive.name
        record = transfer / "record"
        shutil.copyfile(self.archive, archive)
        shutil.copytree(self.record, record)
        assert not archive.samefile(self.archive)
        checker = op.stage / build.COPY
        receive._write(checker, self.checker)

        def check(code, *, source=archive, sid=self.sid, pin=self.record_pin):
            result = self._command(op, checker, "check_copy", code, "--archive", source, "--record", record,
                                   "--snapshot-id", sid, "--archive-sha256", self.pin, "--record-sha256", pin)
            assert result["restore_tested"] is False and result["latest_data_compared"] is False
            self.copy_codes.append(code)

        check("record", pin=final._different(self.record_pin))
        check("mismatch", sid=final._different(self.sid))
        previous, = (op.stage / "prepare").glob("*.tar.gz")
        check("archive", source=previous)
        check("matched")
        assert checker.read_bytes() == self.checker
        return archive, record

    def restore(self, op, root, reference, snapshot):
        assert snapshot == (self.archive, self.pin, self.sid)
        with final._isolate(op.stage, reference):
            self.archive, self.record = self._copies(op)
        assert self._fingerprints() == self.fingerprints
        # final.restore blocks traversal of the stopped source again throughout
        # every rehearsal, failed attempt and actual restore. Only copies are passed.
        super().restore(op, root, reference, (self.archive, self.pin, self.sid))

    def receipt(self):
        assert self.copy_codes == ["record", "mismatch", "archive", "matched"]
        return dict(super().receipt(), copy_checker_sha256=self.copy_pin, copied_archive_restored=True,
                    copy_verdicts=self.copy_codes, stopped_source_compared_at_seal=True)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--edition", choices=("standard", "google"), required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and os.uname().machine == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use a regular account on Apple Silicon with python3.12 -IB.")
    if not args.media.is_dir() or args.media.resolve() != args.media or args.output.is_relative_to(args.media):
        cli.error("Use original unlinked media and a separate new trial directory.")
    if len(os.fsencode(args.output / "work-00000000/trial/s/run/control.sock")) > 100:
        cli.error("Use a short output path under /private/tmp.")
    os.umask(0o077)
    adapter = Detached(build.tools(args.media))
    with qa_run.attempt(args.output, args.media) as (work, summary):
        with patch.object(final.mac.field.account.install, "_ports", proxy_ports):
            result = replacement.trial(args.media, work, args.edition, args.media / build.REPLACEMENT,
                                       from_helper=True, detached=adapter)
        assert result["restore_history_verified"] is result["reference_data_compared"] is False
        assert result["detached"] == adapter.receipt() and result["previous_backup_rejected"]
        assert result["ide_files_verified_after_reopening"] and result["student_pdf_and_download_history"]
        assert result["student_latest_and_previous_best"] == [60, 100] and result["content_commit_preserved"]
        assert result["google_local_check"] is (args.edition == "google")
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        summary.update(passed=True, production_approved=False, result=result, temporary_file_bytes=size,
                       release=build.release.VERSION, rebuilt_in_trial=True)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
