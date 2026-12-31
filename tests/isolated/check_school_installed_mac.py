"""Compare the school package reader with Inspect.pyz on real disposable Mac installs.

Uses the reviewed local runtime cache and existing grader image. No running
classroom, accounts, credentials, network listeners or container starts.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import pwd
import signal
import subprocess
import sys
from tempfile import mkdtemp
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_deadlines_opening_mac import kit, runner, trial
import check_portal_offline_install as reference
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read

# Reuse the reviewed installation sequence in an isolated module. Only the
# pinned installer generation and package inventory change for this release.
installer = kit._private(reference, "454836463b6081205c3a44abc1fa26cb9c580c283dc476b512d48635756b85af")
installer.audit = trial
installer.BUILD = ROOT / "scripts/build_deadlines_offline.py"


def digest(data):
    return sha256(data).hexdigest()


def inspect_pair(tool, inspector, room, env, folder, *, difference=False):
    """Compare the independent entry points, including the zero-input prompt."""
    official = room.parent / ("reference-" + folder.name)
    status = runner._probe(inspector, room, env, save=official, success=not difference)
    assert status["packages"] == ("difference" if difference else "verified")
    args = [sys.executable, "-ISB", tool, "--save", folder]
    if difference:
        args.extend(["--root", room])
    proc = subprocess.run(args, input=b"" if difference else os.fsencode(room) + b"\n",
                          env=env, cwd=room.parent, capture_output=True, timeout=240)
    assert proc.returncode == int(difference) and bool(proc.stderr) == (not difference)
    names = {"review.json"} if difference else {"review.json", "installed.cdx.json"}
    assert set(os.listdir(folder)) == names and not folder.stat().st_mode & 0o077
    assert all(not (folder / name).stat().st_mode & 0o077 for name in names)
    saved = {name: _read(folder / name, 256 << 10) for name in names}
    assert saved["review.json"] == proc.stdout
    for block in (*saved.values(), proc.stderr):
        assert not any(item in block for item in (os.fsencode(room.parent), b"127.0.0.1",
                       b"portal.invalid", b"api.invalid", os.fsencode(env["DOCKER_HOST"])))
    review = json.loads(proc.stdout)
    baseline = json.loads(_read(official / "review.json", 256 << 10))
    # Different invocations have different clocks. No other field may vary.
    for row in (review, baseline):
        assert row.pop("checked_at")
    assert review == baseline
    _, direct = trial.run(tool, room, env, difference=difference, cdx=True)
    if difference:
        assert [r["name"] for r in review["components"] if r["status"] == "missing"] == ["client-only"]
        assert direct is None
    else:
        assert direct == saved["installed.cdx.json"] == _read(official / "installed.cdx.json", 256 << 10)
    return saved


def validate(folder, env, raw, edition, profile):
    schemas = trial.SCHEMAS
    proc = subprocess.run([schemas / "schema-venv/bin/python", "-IB", HERE / "check_cyclonedx_schema.py",
                           "--schemas", schemas / "schemas", "--documents", folder],
                          cwd=folder, env=env, capture_output=True, check=True, timeout=60)
    status = json.loads(proc.stdout)
    assert status["ok"] and status["document_sha256"] == {"installed.cdx.json": digest(raw)}
    doc = json.loads(raw)
    props = {r["name"]: r["value"] for r in doc["metadata"]["properties"]}
    assert props["autograde:release"] == kit.RELEASE and props["autograde:edition"] == edition
    assert props["autograde:kit-sha256"] == profile["installer_sha256"]
    assert props["autograde:input-bom-sha256"] == profile["bom_sha256"]
    assert props["autograde:target"] == trial.TARGET
    return len(doc["components"]) + 1


def exercise(root, media, edition, env, app, official, profile):
    tool, inspector = root / "tool/Installed-Pack.pyz", root / "school/Inspect.pyz"
    trial.put(tool, app)
    trial.put(inspector, official)
    state = installer.exercise(media, edition, env, root, tool)
    env = dict(env, TMPDIR=str(root / "work"), HOME=str(root / "work"))
    room, folder = root / edition, root / "saved results"
    before = trial.snapshot(room)
    saved = inspect_pair(tool, inspector, room, env, folder)
    count = validate(folder, env, saved["installed.cdx.json"], edition, profile)
    for refused in (folder, room / "bad", tool.parent / "bad"):
        result = subprocess.run([sys.executable, "-ISB", tool, "--root", room, "--save", refused],
                                cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=240)
        assert result.returncode == 2 and not result.stdout
    assert not os.path.lexists(tool.parent / "bad") and trial.snapshot(room) == before
    assert all(_read(folder / name, 256 << 10) == raw for name, raw in saved.items())

    # Quarantine one complete required npm package only in the new private
    # install. Its original bytes stay on disk even if an assertion fails.
    package = room / "source/web/node_modules/client-only"
    assert package.is_dir() and package.resolve(strict=True) == package
    held = root / "held"
    package.rename(held)
    try:
        changed = inspect_pair(tool, inspector, room, env, root / "difference", difference=True)
        saved["difference.json"] = changed["review.json"]
    finally:
        held.rename(package)
    _, recovered = trial.run(tool, room, env, cdx=True)
    assert recovered == saved["installed.cdx.json"]
    assert not os.listdir(root / "work")
    return saved, dict(installation=state, installed_components=count, input_bom_sha256=profile["bom_sha256"],
                       matched_inspector=True, schema_checked=True, package_removed="client-only",
                       difference_review_only=True, restored_same_cdx=True, unsafe_save_refused=True,
                       installation_unchanged=True, prompt_checked=True)


def check(media, tool, pin, output, only):
    app = _read(tool, 512 << 10)
    assert digest(app) == pin
    archive = _read(media / (kit.FOLDER + ".zip"), 512 << 10)
    assert digest(archive) == kit.ARCHIVE
    with ZipFile(BytesIO(archive)) as bundle:
        official = bundle.read(kit.FOLDER + "/site/Inspect.pyz")
    assert digest(official) == kit.INSPECTOR
    profiles = kit.components.inventory(media)["profiles"]
    socket = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".docker/run/docker.sock"
    assert socket.is_socket() and socket.resolve(strict=True) == socket and socket.stat().st_uid == os.getuid()
    trial.live.sources(media)
    python = Path(sys.executable).resolve(strict=True)
    assert (python.parent / "python3.12").samefile(python)
    env = dict(PATH=f"{python.parent}:{trial.live.NODE.parent}:{trial.live.NGINX.parent}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               LANG="en_US.UTF-8", DOCKER_HOST="unix://" + str(socket))
    assert output.resolve() == output and not output.is_relative_to(media)
    for edition in ([only] if only else trial.EDITIONS):
        destination = output / edition
        destination.mkdir(mode=0o700, parents=True)
        root = Path(mkdtemp(dir="/private/tmp", prefix="ag-school-pack-", suffix=".noindex"))
        identity = qa_run._identity(root.lstat())
        try:
            files, details = exercise(root, media, edition, env, app, official, profiles[edition + "-" + trial.TARGET])
            for name, data in files.items():
                trial.put(destination / name, data)
                assert _read(destination / name, 256 << 10) == data
            verified_builds.wait_idle(root)
            parent = os.open(root.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                qa_run._discard(parent, root.name, identity)
            finally:
                os.close(parent)
            assert not os.path.lexists(root)
        except BaseException:
            print(f"Check private trial directory: {root}", file=sys.stderr)
            raise
        summary = dict(passed=True, edition=edition, target=trial.TARGET, release=kit.RELEASE,
                       tool_sha256=pin, inspector_sha256=kit.INSPECTOR, temporary_removed=True,
                       synthetic=True, service_started=False, production_approved=False,
                       grader_executed=False, real_google_checked=False,
                       files={name: digest(data) for name, data in files.items()}, **details)
        trial.put(destination / "summary.json", (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode())
        print(json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "tool", "output"):
        parser.add_argument("--" + flag, type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--only", choices=trial.EDITIONS)
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -IB on a prepared Apple Silicon Mac as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    check(args.media, args.tool, args.sha256, args.output, args.only)
