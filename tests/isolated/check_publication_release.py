"""Check the publication panel from both reviewed wheels in a disposable directory."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_first_release as release
from scripts import build_portal_candidate as candidate
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

# The QA harness can load framework dependencies from the QA environment. Import
# autograde from the wheel first and require *every* server module to stay there.
PROBE = """
from pathlib import Path
import sys
root = Path.cwd() / "src"
sys.path.insert(0, str(root))
import autograde
sys.path.insert(0, sys.argv[1])
import check_publication_backup_ui as ui
fixtures = ui.reports()
assert list(fixtures) == ["changed", "unknown", "same"]
loaded = {k: v for k, v in sys.modules.items() if k == "autograde" or k.startswith("autograde.")}
for name in ("backup_publication_health", "deployment_backup", "operations_readiness", "operations_live_view"):
    assert "autograde." + name in loaded
assert all(Path(v.__file__).resolve().is_relative_to(root) for v in loaded.values())
print("verified")
"""


def examine(path, pin, scratch):
    candidate.verify(path, pin)
    info = json.loads(_read(path / "portal/release.json", 8192))
    _require(info["trial"] is True and info["production_approved"] is False
             and set(info["editions"]) == set(candidate.EDITIONS), "Check trial editions")
    checked = {}
    for edition in candidate.EDITIONS:
        archive = path / "portal" / f"Autograde-Portal-{edition}.zip"
        files, receipt = release.read_archive(archive, info["editions"][edition]["zip_sha256"])
        package, count = release.packaged_files(files, receipt["wheel_sha256"])
        _require(receipt["source_commit"] == info["source_commit"], "Source revision mismatch")
        if scratch is not None:
            work = scratch / edition
            work.mkdir(mode=0o700)
            release._stage(work, {k: v for k, v in package.items() if k.startswith("src/autograde/")})
            with (scratch / (edition + ".log")).open("xb") as log:
                result = subprocess.run([sys.executable, "-IB", "-c", PROBE, HERE], cwd=work,
                                        stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL, timeout=90,
                                        env=dict(PATH=os.defpath, HOME=str(work), TMPDIR=str(work), LC_ALL="C"))
            _require(result.returncode == 0 and result.stdout == b"verified\n", "Check the isolated " + edition + " log")
        checked[edition] = dict(receipt, wheel_files=count, publication_states_verified=True)
    candidate.verify(path, pin)
    return checked


def replay(path, pin, home):
    # A receipt comparison must never stage or import the installer.
    summary = json.loads(_read(home / "summary.json", 8192))
    verified = json.loads(_read(home / "verified.json", 8192))
    amount = verified.get("temporary_file_bytes")
    expected = dict(passed=True, synthetic=True, production_approved=False, actual_google_signin=False,
                    candidate_sha256=pin, editions=examine(path, pin, None), temporary_file_bytes=amount)
    def canonical(item):
        return json.dumps(item, sort_keys=True, allow_nan=False)

    _require(type(amount) is int and amount > 0 and canonical(verified) == canonical(expected)
             and canonical(summary) == canonical(dict(expected, scratch_removed=True)),
             "Check the package trial receipt and cleanup state")


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", type=_cli_path, required=True)
    parser.add_argument("--candidate-sha256", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("Run the QA Python interpreter in isolated mode with assertions enabled")
    os.umask(0o077)
    if args.verify:
        replay(args.candidate, args.candidate_sha256, args.verify)
        print("Both original installers and package trial receipts match. No extraction.")
        return
    candidate.verify(args.candidate, args.candidate_sha256)
    with qa_run.attempt(args.output, args.candidate, preserve_busy=True) as (scratch, report):
        editions = examine(args.candidate, args.candidate_sha256, scratch)
        report.update(passed=True, synthetic=True, production_approved=False, actual_google_signin=False,
                      candidate_sha256=args.candidate_sha256, editions=editions,
                      temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()))
    replay(args.candidate, args.candidate_sha256, args.output)
    print("Both packaged publication panels passed. Disposable wheel copies removed.")


if __name__ == "__main__":
    main()
