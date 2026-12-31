"""Build the identical web inputs from both reviewed installers once, using a private offline cache."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import portal_freshness as review, qa_run
from scripts.qa_files import _cli_path, _read, _require
from tests.isolated import check_portal_packages as packages

ASSETS = ROOT / "docs/testing/assets/grade225"
PACKAGE = "2cfcb9ab3f399ea8a1a1815ca0b1d76a863bb17b644222b49edabd679fccd0bd"
TRANSFER = "f13bc2c2fe8b1a17350e3612d2a1a1d45f12ace070efb934190fd75ad67d61ed"
ERROR = "시험 기록, 설치 ZIP 두 개와 오프라인 웹 빌드 결과를 확인하세요."


def _saved(name, pin):
    raw = _read(ASSETS / name, 8192)
    _require(sha256(raw).hexdigest() == pin, ERROR)
    return json.loads(raw, object_pairs_hook=review._unique)


def inputs(media):
    record = _saved("final/package.json", PACKAGE)
    transfer = _saved("transfer.json", TRANSFER)
    pins = review._load(media, record)["inputs"]["installation"]
    base = media / ("Autograde-Portal-Review-" + record["source_commit"][:12]) / "candidate/portal"
    release = json.loads(_read(base / "release.json", 8192), object_pairs_hook=review._unique)
    common = None
    for edition in ("standard", "google"):
        archive = _read(base / f"Autograde-Portal-{edition}.zip", 34 << 20)
        _require(sha256(archive).hexdigest() == record["installers"][edition], ERROR)
        files = packages.verified_server(BytesIO(archive), edition, release["editions"][edition]["server_sha256"])
        packages.compare(files, pins)
        web = {key: files["source/" + key] for key in pins if key != "web/README.md"
               and (key.startswith("web/") or
                    (key.startswith("src/autograde/") and key.endswith((".css", ".js"))))}
        _require(common is None or web == common, ERROR)
        common = web
    for name, pin in transfer["source_sha256"].items():
        _require(sha256(common["web/src/" + name]).hexdigest() == pin, ERROR)
    return common, dict(candidate_sha256=record["candidate_sha256"], editions=["standard", "google"],
                        files=len(common), chrome_sources=len(transfer["source_sha256"]), transfer_sha256=TRANSFER)


def results(tap, expected=666):
    fields = re.findall(r"^# (tests|pass|fail|skipped|cancelled|todo) (\d+)$", tap, re.M)
    counts = {k: int(n) for k, n in fields}
    _require(len(fields) == 6 and
             counts == {"tests": expected, "pass": expected, "fail": 0, "skipped": 0, "cancelled": 0, "todo": 0}, ERROR)
    return counts


def run(root, source, cache):
    for name, body in source.items():
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as target:
            target.write(body)
    cwd = root / "web"
    offline = cache / "_cacache"
    _require(offline.resolve(strict=True) == offline and offline.is_dir()
             and not any(p.is_symlink() for p in offline.rglob("*")), ERROR)
    shutil.copytree(offline, root / "npm/_cacache")
    env = dict(PATH=os.environ["PATH"], HOME=str(root), TMPDIR=str(root), LC_ALL="C", TZ="UTC",
               NEXT_TELEMETRY_DISABLED="1", npm_config_cache=str(root / "npm"), npm_config_offline="true",
               npm_config_userconfig=os.devnull, npm_config_fund="false", npm_config_audit="false")

    def command(*args):
        proc = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=360)
        with (root / "trial.log").open("ab") as log:
            log.write(proc.stdout)
        proc.check_returncode()
        return proc.stdout.decode().strip()

    node, npm = command("node", "-v"), command("npm", "-v")
    command("npm", "ci", "--ignore-scripts", "--offline")
    tests = sorted(str(p.relative_to(cwd)) for p in (cwd / "tests").glob("*.test.ts"))
    _require("tests/student-continuity.test.ts" in tests, ERROR)
    counts = results(command("node", "--test", "--test-reporter=tap", *tests), expected=668)
    command("npm", "run", "typecheck", "--", "--incremental", "false")
    command("npm", "run", "build")
    _read(cwd / ".next/BUILD_ID", 1024)
    _require(all((root / name).read_bytes() == data for name, data in source.items()
                 if name != "web/next-env.d.ts"), ERROR)
    return dict(node=node, npm=npm, test_files=len(tests), counts=counts, offline=True,
                next_build=True, typecheck=True, passed=True, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--npm-cache", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    os.umask(0o077)
    source, details = inputs(args.media)
    with qa_run.attempt(args.output, args.media) as (scratch, record):
        record.update(details, **run(scratch, source, args.npm_cache))
        _require(inputs(args.media) == (source, details), ERROR)
    print(json.dumps(record, sort_keys=True))
