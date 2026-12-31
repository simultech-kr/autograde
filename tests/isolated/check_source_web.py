"""Verify the R10.49.62 Git snapshot with a private, offline Mac web build.

Run python3.12 -ISB with the release bundle, a Node.js binary from the Mac
ARM64 distribution and a local npm cache. No existing node_modules, registry
settings or user Git checkout are used. Failed attempts retain private logs.
"""
from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256, sha512
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require
from scripts.receipt_source import repository as repo

SANDBOX = Path("/usr/bin/sandbox-exec")
PROFILE = "(version 1) (allow default) (deny network*)"
NODE = "v26.13.0"
NPM = "11.20.0"


def _blobs(lock):
    """Only the exact tarballs selected by the lockfile for this OS and CPU."""
    _require(lock["lockfileVersion"] == 3, "Unexpected lockfile format")
    contents = set()
    for name, row in lock["packages"].items():
        if not name:
            continue
        if "darwin" not in row.get("os", ["darwin"]) or "arm64" not in row.get("cpu", ["arm64"]):
            _require(row.get("optional") is True, "Required dependency not available on Mac")
            continue
        _require(row["resolved"].startswith("https://registry.npmjs.org/") and not row.get("link"),
                 "Unexpected dependency source")
        algorithm, integrity = row["integrity"].split("-", 1)
        value = b64decode(integrity, validate=True)
        _require(algorithm == "sha512" and len(value) == 64, "Expected SHA512 integrity")
        contents.add(value.hex())
    _require(contents, "Empty lockfile")
    return sorted(contents)


def _stage_cache(source, dest, lock):
    blobs, size = _blobs(lock), 0
    for key in blobs:
        path = Path("_cacache/content-v2/sha512") / key[:2] / key[2:4] / key[4:]
        data = _read(source / path, 100 << 20)
        _require(sha512(data).hexdigest() == key, "npm cached package integrity mismatch")
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with target.open("xb") as file:
            file.write(data)
        size += len(data)
    return dict(sha512_blobs=len(blobs), bytes=size, selection_sha256=sha256("\n".join(blobs).encode()).hexdigest())


def _summary(data):
    fields = ("tests", "pass", "fail", "cancelled", "skipped", "todo")
    rows = re.findall(rb"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)$", data, re.M)
    counts = {key.decode(): int(number) for key, number in rows}
    _require(len(rows) == len(fields) and counts.keys() == set(fields)
             and counts["tests"] == counts["pass"] == 573
             and all(counts[k] == 0 for k in fields[2:]), "Incomplete web suite")
    return dict(counts, tap_sha256=sha256(data).hexdigest())


def _paths(bundle, node, cache, output):
    _require(all(p.resolve(strict=True) == p for p in (bundle, node, cache))
             and bundle.is_file() and node.is_file() and node.name == "node" and cache.is_dir(),
             "Use real, unlinked bundle, Node and npm cache paths")
    _require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output)
             and not any(output.is_relative_to(p) for p in (cache, bundle.parent, node.parent, ROOT / "web"))
             and ".git" not in output.parts
             and (output.is_relative_to(ROOT / "build") or output.is_relative_to("/private/tmp")),
             "Use a new private directory below build or /private/tmp, outside the supplied inputs")


def check(bundle, node, cache, output):
    _paths(bundle, node, cache, output)
    npm = node.parent.parent / "lib/node_modules/npm/bin/npm-cli.js"
    _require(npm.resolve(strict=True) == npm and npm.is_file(), "Node distribution must include npm")
    listing = repo.pinned(ROOT / "scripts/receipt_source" / repo.LIST, 128 << 10, repo.LIST_PIN)
    started = time.monotonic()
    with qa_run.attempt(output, bundle.parent) as (work, report):
        source = repo.restore(bundle, listing, work, repo.REFERENCE).rename(work / "source")
        web, home, temp = source / "web", work / "home", work / "temp"
        home.mkdir()
        temp.mkdir()
        lock = _read(web / "package-lock.json", 2 << 20)
        material = _stage_cache(cache, home / ".npm", json.loads(lock))
        env = dict(PATH=f"{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(home), TMPDIR=str(temp),
                   LANG="en_US.UTF-8", NEXT_TELEMETRY_DISABLED="1", npm_config_cache=str(home / ".npm"),
                   npm_config_offline="true", npm_config_userconfig=os.devnull, npm_config_audit="false",
                   npm_config_globalconfig=str(home / "global.npmrc"), npm_config_fund="false",
                   npm_config_update_notifier="false", CI="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="", GIT_CEILING_DIRECTORIES=str(work))

        def run(label, *command):
            print(label, flush=True)
            log = work / (label + ".log")
            with log.open("xb") as stdout, (work / (label + ".err")).open("xb") as stderr:
                with subprocess.Popen([SANDBOX, "-p", PROFILE, *command], env=env, cwd=web, stdin=subprocess.DEVNULL,
                                      stdout=stdout, stderr=stderr, start_new_session=True) as child:
                    try:
                        status = child.wait(timeout=360)
                    except BaseException:
                        if child.poll() is None:
                            os.killpg(child.pid, signal.SIGKILL)
                        raise
            _require(status == 0, f"Failed web step: {label}")
            return log.read_bytes()

        _require(run("node", node, "--version").decode().strip() == NODE
                 and run("npm", node, npm, "--version").decode().strip() == NPM, "Unexpected Node distribution")
        run("install", node, npm, "ci", "--offline", "--include=dev", "--ignore-scripts")
        tool = source / "scripts/next_semver_rebuild.py"
        vendor = source / "scripts/deploy/web_vendor"
        for action in ("apply", "verify"):
            response = json.loads(run(action, sys.executable, "-ISB", tool, action,
                                      "--candidate", vendor, "--web", web))
            _require(response["ok"] is True and response["status"] == {"apply": "applied", "verify": "verified"}[action],
                     "Next.js component patch mismatch")
            if action == "apply":
                run("typecheck", node, npm, "run", "typecheck")
                modules = sorted(p.relative_to(web) for p in (web / "tests").glob("*.test.ts"))
                _require(len(modules) == 30, "Unexpected web test inventory")
                tests = _summary(run("tests", node, "--test", "--test-reporter=tap", *modules))
                run("build", node, npm, "run", "build")

        # Reuse the actual installer check on the cloned files and generated assets.
        probe = ("import pathlib,sys; sys.path.insert(0,sys.argv[1]); import deploy; "
                 "print(deploy.web_runtime_digest(pathlib.Path(sys.argv[2])))")
        digest = run("runtime", sys.executable, "-ISB", "-c", probe, source / "scripts/deploy", work).decode().strip()
        _require(re.fullmatch("[0-9a-f]{64}", digest), "Incomplete web runtime")
        _require(not repo.git(source, "status", "--porcelain", "--untracked-files=all"), "Checkout changed")
        inputs = repo.entries(listing)
        for name, pin in inputs.items():
            repo.pinned(source / name, 5 << 20, pin)
        size = sum(f.stat().st_size for f in work.rglob("*") if not f.is_symlink() and f.is_file())
        report.update(release=repo.RELEASE, source=repo.REFERENCE, inputs_sha256=repo.LIST_PIN,
                      checked_files=len(inputs), source_unchanged=True, node=NODE, npm=NPM, target="macos-arm64",
                      private_cache=material, lock_sha256=sha256(lock).hexdigest(), npm_offline=True,
                      sandbox_network_denied=True, install_scripts=False, typechecked=True, test_files=len(modules),
                      tests=tests, built=True, runtime_sha256=digest, patched_and_verified=True, passed=True,
                      elapsed_seconds=round(time.monotonic()-started, 1),
                      production_approved=False, temporary_file_bytes=size)
    return output / "summary.json"


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for opt in ("bundle", "node", "cache", "output"):
        parser.add_argument("--" + opt, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "darwin" and os.uname().machine == "arm64"
            and os.getuid() == os.geteuid() != 0 and SANDBOX.is_file()):
        parser.error("Run python3.12 -ISB as an ordinary user on Apple Silicon with sandbox-exec")
    os.umask(0o077)
    print(check(**vars(args)))


if __name__ == "__main__":
    main()
