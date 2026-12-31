"""Rehearse a packaged portal upgrade and program-only rollback on macOS or Ubuntu.

No live school, installation path, credentials or public ports are inputs.
The same report is produced for both the standard and Google editions.
"""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
from institution_guard import exclusive_rehearsal
from scripts import build_python_acceptance, maintenance_notices, prepare_offline_classroom as offline
from scripts.portal_update import ops_release, ux_release
from check_fast_classroom_upgrade import COMPACT_RELEASES, compact_release, host, local_docker, qa_timeout, reviewed_pair


def compact_name(args):
    target = host()
    if args.release < 54 and target != "macos-arm64":
        raise ValueError("Older operations rehearsals require an Apple Silicon Mac.")
    return f"Autograde-Compact-{args.edition}-{target}.zip"


def compact_source(root, release, name):
    from scripts.portal_setup import driver
    directory = root / f"Autograde-Compact-{release.VERSION}"
    checksums = offline.local(directory / "SHA256SUMS", 4096)
    if release is ops_release:
        # The original .51 setup driver carries the independent .51 pin.
        pins = driver.pins(checksums)
    else:
        assert sha256(checksums).hexdigest() == release.SUMS_PIN
        pins = {n: h for h, n in (line.split("  ") for line in checksums.decode("ascii").splitlines())}
    return directory / name, pins[name]


def compact_inputs(args, folder, cache):
    """Use exactly the issued server and production dependency cache, without QA wheels."""
    from scripts.portal_setup import driver
    previous, target = reviewed_pair(args.release)
    if args.release >= 53:
        assert args.cache_release in (args.release - 1, args.release)
        target = compact_release(args.cache_release)
    name = compact_name(args)
    original_path, pin = compact_source(args.media, previous, name)
    original = offline.local(original_path, 160 << 20)
    assert sha256(original).hexdigest() == pin
    with ZipFile(BytesIO(original)) as issued:
        old = issued.read("server.tar.gz")
        dependencies = json.loads(issued.read("manifest.json"))["files"]["packages.zip"]["sha256"]
    assert sha256(old).hexdigest() == previous.ARCHIVES[args.edition]
    del original
    source, cache_pin = compact_source(args.media, target, name)
    media = folder / "compact"
    driver.unpack(source, cache_pin, media)
    if args.release >= 53:
        assert sha256((media / "packages.zip").read_bytes()).hexdigest() == dependencies
    subprocess.run([sys.executable, "-ISB", "prepare.py", "--output", cache], check=True,
                   cwd=media, stdout=sys.stderr, timeout=qa_timeout(240))
    return old, cache_pin


def legacy_inputs(args, cache):
    ed = args.edition
    operator = args.media / ("Autograde-Portal-" + ux_release.VERSION) / f"Autograde-Portal-{ed}.zip"
    raw = offline.local(operator, 16 << 20)
    assert sha256(raw).hexdigest() == ux_release.OPERATORS[ed]
    with ZipFile(BytesIO(raw)) as issued:
        old = issued.read(ed + ".tar.gz")
    assert sha256(old).hexdigest() == ux_release.ARCHIVES[ed]
    locks = offline._server_locks(old)
    locks["qa-requirements.txt"] = build_python_acceptance._requirements(locks["uv.lock"])
    pack = args.media / "Autograde-Python-R10.49.18/operations/offline" / ed / "macos-arm64.zip"
    meta = offline.verify(locks, pack, cache)
    assert meta["sha256"] == maintenance_notices.PACKS["R10.49.18-" + ed + "/macos-arm64"]
    return old, meta["sha256"]


class OperatorStatus:
    """Run each pinned trial tool on loopback, with the original input profile."""

    def __init__(self, args, folder):
        prior, current = reviewed_pair(args.release)
        assert args.release >= 53 and args.sha256 == current.DELIVERIES[current.UPDATE]
        self.folder = folder
        self.release = args.release
        self.inputs = {}
        self.reports = {}
        for number, source in ((args.release - 1, prior), (args.release, current)):
            tool = args.media / f"Autograde-Server-Operations-{source.VERSION}" / "Autograde-Operate.pyz"
            compact, pin = compact_source(args.media, source, compact_name(args))
            assert sha256(offline.local(compact, 160 << 20)).hexdigest() == pin
            self.inputs[number] = SimpleNamespace(operations=tool, operations_sha256=source.OPERATIONS_PIN,
                                                  release=number, kits=compact.parent, kit_sha256=pin)

    def __call__(self, profile, env, *, upgraded):
        from check_setup_first_class import ENDPOINTS, OperationsTrial
        # The original server runs twice before upgrade. Only the returned
        # server, started after the new probe, proves rollback compatibility.
        if not upgraded and "upgraded" not in self.reports:
            return
        step = "upgraded" if upgraded else "rolled_back"
        assert step not in self.reports
        settings = self.inputs[self.release if upgraded else self.release - 1]
        stage = self.folder / step
        stage.mkdir(mode=0o700)
        (stage / "classroom.json").write_bytes(profile.read_bytes())
        trial = OperationsTrial(stage, settings, env)
        result = trial.request("status", expected_code="ready")
        for scope in ("internal", "https"):
            assert result[scope].keys() == ENDPOINTS and all(v is True for v in result[scope].values())
        report = dict(release=trial.version, operations_sha256=trial.pin, kit_sha256=settings.kit_sha256,
                      code="ready", routes_per_scope=len(ENDPOINTS))
        print(f"Operator {trial.version} status ready on internal and HTTPS routes", file=sys.stderr, flush=True)
        if upgraded:
            prior = self.inputs[self.release - 1]
            trial.kits = prior.kits
            trial.request("status", ok=False, expected_code="integrity")
            report.update(rejected_kit_sha256=prior.kit_sha256, rejected_code="integrity")
            print(f"Operator .{self.release} rejected .{self.release-1} Compact ZIP (integrity)",
                  file=sys.stderr, flush=True)
        self.reports[step] = report


def run(args, folder):
    import check_fast_classroom_upgrade as scenario
    if args.release >= 53:
        target = compact_release(args.release)
        assert args.sha256 == target.DELIVERIES[target.UPDATE]
    bundle = offline.local(args.update, 24 << 20)
    assert sha256(bundle).hexdigest() == args.sha256
    kit = folder / "kit"
    with ZipFile(BytesIO(bundle)) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)) == 12
        assert all(not Path(n).is_absolute() and ".." not in Path(n).parts for n in names)
        checks = {name: pin for pin, name in (line.split("  ") for line in archive.read("SHA256SUMS").decode().splitlines())}
        assert set(checks) == set(names) - {"SHA256SUMS"}
        assert all(sha256(archive.read(n)).hexdigest() == pin for n, pin in checks.items())
        archive.extractall(kit)
    ed = args.edition
    cache = folder / "cache"
    old, pin = compact_inputs(args, folder, cache) if args.release >= 52 else legacy_inputs(args, cache)
    (folder / (ed + ".tar.gz")).write_bytes(old)
    config = SimpleNamespace(**{f"portal{args.release}": True},
                             before=folder, after=kit / "server", offline=cache,
                             edition=ed, maintenance=kit, guided=True, interruptions=args.interruptions)
    if getattr(args, "operator_status", False):
        config.operator_status = OperatorStatus(args, folder)
    with TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as tmp:
        report = scenario.exercise(Path(tmp).resolve(), config)
    if getattr(args, "operator_status", False):
        statuses = config.operator_status.reports
        assert set(statuses) == {"upgraded", "rolled_back"}
        report["operator_status"] = statuses
    if args.release >= 53:
        report["cache_release"] = f"R10.49.{args.cache_release}"
    return dict(report, update_sha256=args.sha256, offline_sha256=pin)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--update", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--release", choices=COMPACT_RELEASES, type=int, default=51)
    parser.add_argument("--cache-release", choices=COMPACT_RELEASES[1:], type=int,
                        help="Use the previous (default) or current Compact kit for updates from .52 onwards")
    parser.add_argument("--interruptions", action="store_true")
    parser.add_argument("--operator-status", action="store_true",
                        help="Check both issued operations tools during upgrade and rollback")
    args = parser.parse_args()
    if (args.operator_status or args.cache_release is not None) and args.release < 53:
        parser.error("--operator-status and --cache-release require .53 or later")
    if args.release >= 53:
        if args.cache_release is None:
            args.cache_release = args.release - 1
        if args.cache_release not in (args.release - 1, args.release):
            parser.error("--cache-release must be the previous or current release")
    if not (__debug__ and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 without optimization as a non-root user.")
    if args.release < 54 and host() != "macos-arm64":
        parser.error("Older operations rehearsals require an Apple Silicon Mac.")
    os.umask(0o077)
    local_docker()
    with exclusive_rehearsal(), TemporaryDirectory() as tmp, redirect_stdout(sys.stderr):
        result = run(args, Path(tmp).resolve())
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
