"""Observe the full five-minute Chrome recovery limit and the real temporary server teardown."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import queue
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from playwright.sync_api import Error as BrowserError


def check(root, evidence):
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources
    trial.verify_source(source)
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / name) for name in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    commands = queue.SimpleQueue()
    events = []
    remaining = []
    windows = trial.windows
    opened = []

    @contextmanager
    def once(*args, **kwargs):
        if opened:
            # The second window fails while reopening. No new server or fresh countdown.
            raise BrowserError("synthetic launch error")
        with windows(*args, **kwargs) as ui:
            opened.append(ui)
            yield ui

    def report(line):
        key, _, value = line.partition(" ")
        assert key in {"READY", "PAUSED", "REOPENING", "RESUME_FAILED"}
        events.append(key)
        if key == "READY":
            opened[0].guide.close()
            return
        if key == "REOPENING":
            return
        assert all(path.exists() for path in room["temporary"])
        if not remaining:
            assert key == "PAUSED"
            # A Dock activation, disconnected web actions and a stale native
            # review request must neither reopen Chrome nor discard the class.
            commands.put("show-guide")
            commands.put("review-exit")
            commands.put(("finish-guide", ()))
            start.append(time.monotonic())
        elif len(remaining) == 1:
            assert key == "PAUSED"
            commands.put("show")
        else:
            assert key == "RESUME_FAILED"
        remaining.append(int(value))
        print(line, flush=True)

    start = []
    with TemporaryDirectory() as tmp:
        downloads = Path(tmp).resolve() / "trial"
        with trial.running_class(source) as room:
            with patch.object(trial, "windows", once), patch.object(trial, "report", report):
                trial.run_portals(room, commands, downloads, headless=True)
            elapsed = time.monotonic() - start[0]
            assert not downloads.exists()
        assert all(not path.exists() for path in room["temporary"])
    assert len(opened) == 1 and events.count("REOPENING") == 1 and events.count("RESUME_FAILED") >= 2
    assert 299 <= elapsed < 310 and remaining[0] == 300 and remaining[-1] <= 16, (elapsed, remaining)
    assert all(a >= b > 0 for a, b in zip(remaining, remaining[1:]))
    result = dict(passed=True, synthetic=True, production_approved=False,
                  application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                  pause_seconds=round(elapsed, 3), countdown=remaining,
                  reopening_failed_without_extension=True, stale_events_ignored=True,
                  files_exported=0, temporary_directories_removed=True)
    (evidence / "timeout.json").write_text(json.dumps(result, indent=2) + "\n")
    print("Recovery grace period elapsed. Checked clock, private class cleanup and no automatic export.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve())
