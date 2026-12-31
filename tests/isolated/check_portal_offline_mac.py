"""Build a fresh offline kit and production web runtime per edition on Apple Silicon.

Run python3.12 -ISB tests/isolated/check_portal_offline_mac.py --media ../output
No services, institutional orders, Docker daemon or pre-populated registry caches.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shlex
import signal
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZIP_STORED, ZipFile

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts import history_components as history
from scripts.delivery_signature.verify import _regular, _stamp, _unique
from scripts.installation_review import python_env, web
from scripts.portal_components import readiness_inventory as inv
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.qa_files import _cli_path, _read

TARGET = "macos-arm64"
EDITIONS = {"standard": 12, "google": 20}
NODE_HOME = ROOT / ".cache/node-v26.13.0-darwin-arm64"
NODE = NODE_HOME / "bin/node"
NPM = NODE_HOME / "lib/node_modules/npm/bin/npm-cli.js"
TOOLS = {
    NODE: "533bd644c5ae0e0ea3a80e433aad16b817447ccba1e1eea701875eac80cb75d4",
    NPM: "8e5f6f3429f8cdbe693cdc29904e9d5a7b127a494bd15c804bd54c7403bfcbe7",
}
SANDBOX = "/usr/bin/sandbox-exec"
POLICY = "(version 1) (allow default) (deny network*)"


def digest(path):
    with _regular(path) as (stream, _):
        return file_digest(stream, "sha256").hexdigest()


def observe(folder, args):
    """Observe the live temporary installation before the receiver removes it."""
    if args[:1] == ["ci"]:
        assert "--include=dev" in args and "--ignore-scripts" in args
        assert os.environ["npm_config_offline"] == "true"
        cache = Path(os.environ["npm_config_cache"]).resolve(strict=True)
        assert cache.is_relative_to(folder / "temp") and not Path("node_modules").exists()
        entries = cache / "_cacache/content-v2/sha512"
        assert sum(1 for p in entries.glob("*/*/*") if p.is_file()) == 68
        assert not (folder / "built.json").exists()
        (folder / "ci").touch(exist_ok=False)
    subprocess.run([NODE, NPM, *args], check=True)
    if args == ["run", "build"]:
        assert (folder / "ci").is_file() and Path(".next/BUILD_ID").stat().st_size
        assert os.environ["npm_config_offline"] == "true"
        root = Path.cwd().parents[1]
        assert root.is_relative_to(folder / "temp")
        py = python_env.inspect(root / ".venv", (root / inv.REQUIREMENTS).read_bytes(), (root / inv.WHEEL).read_bytes())
        js = web.inspect(Path.cwd(), (root / inv.LOCK).read_bytes(), Path("package.json").read_bytes())
        with (folder / "built.json").open("x") as stream:
            json.dump(dict(python=Counter(p["status"] for p in py), npm=Counter(p["status"] for p in js)), stream)


def run(room, *args):
    # Each command starts in a newly allocated private workspace. Do not set
    # npm_config_offline or PIP_NO_INDEX here; those are the tool's responsibility.
    home, tmp, tools = room / "home", room / "temp", room / "bin"
    for folder in (home, tmp, tools):
        folder.mkdir(parents=True, mode=0o700)
    (tools / "node").symlink_to(NODE)
    observer = "import pathlib,runpy,sys;runpy.run_path(sys.argv[1])['observe'](pathlib.Path(sys.argv[2]),sys.argv[3:])"
    command = shlex.join([sys.executable, "-ISB", "-c", observer, str(HERE), str(room)])
    (tools / "npm").write_text('#!/bin/sh\nexec ' + command + ' "$@"\n')
    (tools / "npm").chmod(0o700)
    env = dict(PATH=f"{tools}:/usr/bin:/bin:/usr/sbin:/sbin", LANG="en_US.UTF-8",
               HOME=str(home), TMPDIR=str(tmp) + "/", CI="1")
    before = monotonic()
    cmd = [SANDBOX, "-p", POLICY, sys.executable, "-ISB", *args]
    with subprocess.Popen(cmd, env=env, cwd=room, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as child:
        try:
            stdout, stderr = child.communicate(timeout=600)
        except BaseException:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
            raise
    if child.returncode and b'"ok"' not in stdout:
        raise AssertionError((args[0].name, child.returncode, stderr[-1200:]))
    assert len(stdout.splitlines()) == 1 and b"Traceback" not in stderr, (args[0].name, stderr[-1200:])
    assert not list(tmp.iterdir()) and not list(home.iterdir()), "temporary build or user cache persisted"
    return json.loads(stdout, object_pairs_hook=_unique), child.returncode, round(monotonic() - before, 3)


def prepare_edition(media, scratch, edition):
    portal = media / history.source.intake.PORTAL
    raw = _read(portal / history.source.intake.server(edition), 16 << 20)
    assert sha256(raw).hexdigest() == history.release.INSTALLERS[edition, 2]
    files = verified_server(BytesIO(raw), edition, history.release.ARCHIVES[edition])
    assert len(files) == {"standard": 501, "google": 502}[edition]
    return prepare(files, scratch / ("prepared " + edition)).parent


def snapshot(path):
    return {p.relative_to(path): _stamp(p.lstat()) for p in path.rglob("*")}


def corrupt_copy(kit):
    # Change a single byte inside one data member of the disposable kit. Do not
    # modify the executable entry point or duplicate the full installer archive.
    with ZipFile(kit) as package:
        entry = next(i for i in package.infolist() if i.filename.startswith("data/"))
        assert entry.compress_type == ZIP_STORED and entry.file_size > 1
    with kit.open("r+b") as stream:
        stream.seek(entry.header_offset)
        assert stream.read(4) == b"PK\x03\x04"
        stream.seek(entry.header_offset + 26)
        stream.seek(sum(struct.unpack("<HH", stream.read(4))), os.SEEK_CUR)
        old = stream.read(1)
        stream.seek(-1, os.SEEK_CUR)
        stream.write(bytes([old[0] ^ 1]))


def exercise(media, scratch, edition):
    prepared = prepare_edition(media, scratch, edition)
    other = prepare_edition(media, scratch, "google" if edition == "standard" else "standard")
    kit = scratch / "Offline Portal.pyz"
    common = dict(release=history.VERSION, target=TARGET, edition=edition, npm=68, python=EDITIONS[edition])
    built, exit_code, pack_seconds = run(scratch / "supplier", ROOT / "scripts/build_portal_offline.py",
                                        "--media", media, "--edition", edition, "--target", TARGET, "--output", kit)
    assert exit_code == 0 and built["sha256"] == digest(kit) and built["bytes"] == kit.stat().st_size
    assert built["sums_sha256"] == digest(prepared / "SHA256SUMS")
    assert built["installer_sha256"] == history.release.INSTALLERS[edition, 2]
    assert built["production_approved"] is built["redistribution_approved"] is False
    assert common.items() <= built.items()

    observed = {}

    def probe(name, source=None, *, reject=False):
        action = "build-check" if source else "verify"
        extra = ["--prepared", source] if source else []
        before = snapshot(source) if source else None
        folder = scratch / name
        row, code, seconds = run(folder, kit, action, *extra)
        assert not source or snapshot(source) == before, "prepared inputs changed"
        assert row["service_started"] is row["production_approved"] is False and row["temporary_removed"] is True
        if reject:
            assert code > 0 and row["ok"] is False and row["code"], (name, code, row)
            assert not (folder / "ci").exists()
            return row["code"]
        assert code == 0 and row["ok"] is True and row["action"] == action and common.items() <= row.items(), row
        assert row["status"] == ("built" if source else "verified")
        if source:
            assert len(bytes.fromhex(row["web_sha256"])) == 32
            observed["web_sha256"] = row["web_sha256"]
        return seconds

    verify_seconds = probe("verify")
    wrong = probe("wrong edition", other, reject=True)
    note = prepared / "source/web/package.json"
    original = note.read_bytes()
    try:
        note.write_bytes(original + b"\n")
        changed = probe("changed source", prepared, reject=True)
    finally:
        note.write_bytes(original)
    elapsed = probe("build", prepared)
    installed = json.loads((scratch / "build/built.json").read_bytes())
    assert installed == {"python": {"present": EDITIONS[edition] + 1, "tool": 1},
                         "npm": {"present": 66, "optional_absent": 32}}, installed
    assert digest(kit) == built["sha256"]
    corrupt_copy(kit)
    bad = probe("changed dependency", reject=True)
    assert (wrong, changed, bad) == ("prepared", "prepared", "kit")
    return dict(**observed, kit_sha256=built["sha256"], kit_bytes=built["bytes"], installer_sha256=built["installer_sha256"],
                sums_sha256=built["sums_sha256"], pack_seconds=pack_seconds, verify_seconds=verify_seconds,
                build_seconds=elapsed, npm_cache_blobs=68, npm_offline=True, installed=installed, next_build_id=True,
                prepared_files_unchanged=True, rejected=dict(edition=wrong, prepared=changed, package=bad))


def check(media, only):
    assert history.VERSION == "3405e7cc80d5" and media.resolve(strict=True) == media
    assert all(digest(path) == pin for path, pin in TOOLS.items())
    records = {}
    for edition in ([only] if only else EDITIONS):
        with TemporaryDirectory(dir="/private/tmp", prefix="ag offline ") as tmp:
            scratch = Path(tmp).resolve(strict=True)
            records[edition] = exercise(media, scratch, edition)
        assert not os.path.lexists(scratch)
    return dict(passed=True, release=history.VERSION, target=TARGET, editions=records, builds=len(records),
                network_denied=True, empty_home=True, temporary_removed=True, service_started=False,
                production_approved=False, live_installations=0, node_sha256=TOOLS[NODE], npm_sha256=TOOLS[NPM])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--only", choices=EDITIONS)
    args = cli.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and sys.platform == "darwin" and platform.machine() == "arm64"
            and os.getuid() == os.geteuid() != 0 and os.access(SANDBOX, os.X_OK)):
        cli.error("Use python3.12 -ISB on the prepared Apple Silicon host as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.media, args.only), sort_keys=True, separators=(",", ":")))
