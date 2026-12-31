"""Authenticated inner runner for the .55 single-file trial. No configuration or network input."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import check_portal_classroom as base, station55_receipts as receipts
from scripts.station55_diagnostics import GUIDANCE
from scripts.portal_update import account_release as release
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.qa_files import _read, _cli_path

TRIAL = ROOT / "scripts/station55_trial.py"
FOLDER = "Autograde-Server-" + release.VERSION


def installer(archive, edition):
    with base.step("media"):
        target, = [f"ubuntu-{cpu}" for cpu in base.IMAGES
                   if archive.name == f"{FOLDER}-{edition}-ubuntu-{cpu}.zip"]
        raw = _read(archive, 160 << 20)
        base.require(sha256(raw).hexdigest() == release.DELIVERIES[archive.name], "media")
        compact = f"Autograde-Compact-{edition}-{target}.zip"
        pins = {base.SETUP: release.SETUP_PIN, base.OPERATE: release.OPERATIONS_PIN,
                compact: receipts.base._compact(release)[compact]}
        with ZipFile(BytesIO(raw)) as z:
            base.require(all(sha256(z.read(name)).hexdigest() == pin for name, pin in pins.items()), "media")
        return target, raw


def validated(child, edition, target):
    if child.returncode and not child.stdout:
        raise base.Stop("trial")
    with base.step("receipt"):
        base.require(0 < len(child.stdout) <= 64 << 10, "receipt")
        message = json.loads(child.stdout, object_pairs_hook=_unique)
        if child.returncode:
            code = message.get("code")
            allowed = isinstance(code, str) and code in GUIDANCE
            raise base.Stop(code if allowed and message == {"ok": False, "code": code} else "trial")
        base.require(message.keys() == {"ok", "receipt"} and message["ok"] is True, "receipt")
        receipts.validate(message["receipt"], edition, target)
        return message["receipt"]


def rehearse(output, archive, raw, edition, target, env):
    with base.step("output"), receive.destination(output, archive.parent) as dest:
        with base.step("trial"), TemporaryDirectory(prefix="ag-station-", dir="/tmp") as temp:
            work = Path(temp).resolve(strict=True)
            (work / FOLDER).mkdir(mode=0o700)
            receive._write(work / FOLDER / archive.name, raw)
            child = subprocess.run([sys.executable, "-IB", TRIAL, edition], cwd=work,
                                   env=dict(env, HOME=str(work), TMPDIR=str(work)), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            verified = validated(child, edition, target)
        receive._write(dest / "rehearsal.json", receipts.encode(verified))
        receive._write(dest / "RESULT.html", receipts.render(verified))
    return verified


def execute(args):
    base.require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
                 and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "python")
    archive = args.archive.absolute()
    target, raw = installer(archive, args.edition)
    result = dict(ok=True, release=release.VERSION, edition=args.edition, target=target, action="verify",
                  archive_sha256=release.DELIVERIES[archive.name], synthetic=True, services_started=False,
                  rehearsal_passed=False, production_approved=False, external_google_account_tested=False)
    if not args.verify_only:
        output = args.rehearse.absolute() if args.rehearse else None
        paths = (ROOT, Path.cwd(), archive.parent) + ((output.parent,) if output else ())
        env = base.check_station(target, paths)
        result.update(action="preflight", grader=base.image_for(target[7:]))
        if output:
            data = rehearse(output, archive, raw, args.edition, target, env)
            result.update(action="rehearse", services_started=True, rehearsal_passed=True, restored=True,
                          scores=data["portal_and_api_history"], previous_best=data["previous_best"],
                          clean_stops=data["clean_stops"])
    return result


def main():
    parser = base.Parser(allow_abbrev=False)
    parser.add_argument("--edition", required=True, choices=("standard", "google"))
    parser.add_argument("--archive", required=True, type=_cli_path)
    parser.add_argument("--json", action="store_true", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true")
    mode.add_argument("--rehearse", type=_cli_path)
    args = parser.parse_args()
    try:
        result = execute(args)
    except base.Stop as error:
        result = dict(ok=False, code=error.args[0], production_approved=False)
    except Exception:
        result = dict(ok=False, code="internal", production_approved=False)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
