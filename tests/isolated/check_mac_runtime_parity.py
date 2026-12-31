"""Compare two verified Mac trial installations using disposable local web copies.

Only synthetic page shells and static assets are requested. Never connect to
the school service, reuse a student session, or start a grading worker here.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import quote


HOST = "127.0.0.1"
WEB = ".runtime/Autograde-Institution-Python/source/web"
EXCLUDED = ("client-only", "server-only", "babel-packages", "unistore", "@next/font/dist/fontkit")
PAGES = ("/app", "/app/student", "/app/classroom", "/app/preview", "/app/preview/portal")
HEALTH, LAB, MISSING = "/app/healthz", "/app/python-lab/frame", "/app/not-a-page"
LIMIT = 8 << 20
# SHA-256 of .next/BUILD_ID -> (release, count, SHA-256 of {relative path: file SHA-256}).
# Derived from the full PYZs pinned in scripts/build_mac_classroom_runtime.py.
# Never select a profile by the observed number of files or by the install folder name.
STATIC_PROFILES = {
    "e379e8f441b2a7e192006fc3f00021bc01275ca1deb6da88316a66bf85bc601e":
        ("10.49.2", 33, "7519a57607f841a2f05e51214155c504fde9958a9c047dde0d0aa0078aaa9948"),
    "e85b7c9f68701341677602ce55e003a18abe769dd4e2041e7b62e5d6ce5dcd1e":
        ("10.46.1", 32, "20f1f01bf0b1eb2d8d2b53953c8f30ee1d729d82254a297aec350fca98ff56f6"),
    "7b5797744b0a762779c2670692ce855e0154f41fe42b783181e02a3edf9546df":
        ("10.47.0", 32, "822568aa326754cd55c4df11ba47bd201f77e1fd0d3a18e5d8167c2150dd60f8"),
    "67cac588f449c1144987a9c0a3268448e05ae01b2a941ae0c6e9579049d0c924":
        ("10.48.0", 32, "000d778699a63d8578865685bf62b862fec63d7dca5b54fba5b5a8862989a8df"),
    "37ff2e93f91dbbed93dfb8e7bd5e89e913deef99184edb84eb2f32b8e9c5d963":
        ("10.48.1", 32, "692f1eae8447fdd582df326bea81c3717a66a5a44081bbe221b36a4e1a6f7c3e"),
    "61db4aeeeac14c00b85830dd6696abd20661da100f8758bab47f746de0b380cb":
        ("10.49.0", 33, "a72f7a79d0c29c1b61ce27d567f6bbbf679f9e9bea10cd2bb957da7a3a5e0a1f"),
}


class ParityError(ValueError):
    """Only static, path-free diagnostics may be emitted."""


def require(ok, reason):
    if not ok:
        raise ParityError(reason)


def fetch(port, path):
    connection = http.client.HTTPConnection(HOST, port, timeout=8)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        data = response.read(LIMIT + 1)
        require(0 < len(data) <= LIMIT and not response.headers.get_all("Set-Cookie"), "unexpected response")
        return response.status, response.headers, data
    finally:
        connection.close()


@contextmanager
def server(root, home, *, record=False):
    node = (root / ".local/bin/node").resolve(strict=True)
    require(node.is_relative_to(root / ".local") and node.is_file(), "missing private Node")
    # All writes (including Next caches) stay in the disposable copy. Reject
    # links and ancestor module trees so a missing dependency cannot be masked.
    web = home / "web"
    shutil.copytree(root / WEB, web, symlinks=True)
    require(not any(p.is_symlink() for p in web.rglob("*")), "linked web content")
    require(not any(os.path.lexists(p / "node_modules") for p in web.parents), "outside module tree")
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]
    env = dict(PATH=str(node.parent), HOME=str(home), TMPDIR=str(home),
               NEXT_TELEMETRY_DISABLED="1", NODE_ENV="production")
    command = [str(node), "--no-global-search-paths", "node_modules/next/dist/bin/next",
               "start", "-H", HOST, "-p", str(port)]
    if record:
        # Only in a third, throw-away process. The two parity runs above the
        # packaged entry points must be independent of our instrumentation.
        probe = home / "resolve.cjs"
        probe.write_text("""const Module = require('node:module');
const fs = require('node:fs');
const path = require('node:path');
const resolve = Module._resolveFilename;
const seen = new Set();
const prefix = process.cwd() + '/node_modules/';
Module._resolveFilename = function (...args) {
  const file = Reflect.apply(resolve, this, args);
  if (typeof file === 'string' && file.startsWith(prefix) && !seen.has(file)) {
    fs.appendFileSync(path.join(__dirname, 'resolved.txt'), file.slice(prefix.length) + '\\n');
    seen.add(file);
  }
  return file;
};
""", encoding="utf-8")
        command[2:2] = ["--require", str(probe)]
    proc = subprocess.Popen(command, cwd=web, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until = time.monotonic() + 15
        while time.monotonic() < until and proc.poll() is None:
            try:
                if fetch(port, HEALTH)[0] == 200:
                    break
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(.1)
        else:
            raise ParityError("private Next.js startup failed")
        require(proc.poll() is None, "unexpected Next.js exit")
        yield web, port
        require(proc.poll() is None, "unexpected Next.js exit")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)


def page(port, path, seen):
    status, headers, body = fetch(port, path)
    require(status == (404 if path == MISSING else 200), "route status mismatch")
    policy = headers.get("Content-Security-Policy", "").encode("ascii")
    if path == HEALTH:
        require(json.loads(body) == dict(ok=True, service="autograde-instructor-web", contract_version="1"),
                "wrong health endpoint")
    elif path == LAB:
        require(b"frame-ancestors" in policy and b"ag-python-v1" in body, "missing Python frame")
    else:
        # The portal embeds the same random nonce in both HTML and RSC data.
        # Normalize exactly that value. Do not scrub other tokens or build IDs.
        nonces = re.findall(rb"'nonce-([A-Za-z0-9+/=]{48})'", policy)
        require(len(nonces) == 2 and nonces[0] == nonces[1] and nonces[0] not in seen, "invalid CSP nonce")
        nonce = nonces[0]
        require(b'nonce="' + nonce + b'"' in body, "page does not use the CSP nonce")
        seen.add(nonce)
        policy, body = (item.replace(nonce, b"__NONCE__") for item in (policy, body))
    return status, headers.get_content_type(), sha256(policy).hexdigest(), sha256(body).hexdigest()


def verify_static(assets, profile):
    _, count, expected = profile
    require(len(assets) == count, "unexpected static file count")
    inventory = {path: digest for path, (_, digest) in assets.items()}
    data = json.dumps(inventory, sort_keys=True, separators=(",", ":")).encode()
    require(sha256(data).hexdigest() == expected, "unexpected static files or contents")


def snapshot(root, seen, profile):
    with TemporaryDirectory(prefix="autograde-parity-", dir="/private/tmp") as folder:
        with server(root, Path(folder)) as (web, port):
            pages = [page(port, path, seen) for path in (HEALTH, *PAGES, LAB, MISSING)]
            static = web / ".next/static"
            assets = {}
            for item in sorted(static.rglob("*")):
                if not item.is_file():
                    continue
                name = item.relative_to(static).as_posix()
                status, headers, data = fetch(port, "/app/_next/static/" + quote(name))
                require(status == 200 and data == item.read_bytes(), "static content mismatch")
                assets[name] = (headers.get_content_type(), sha256(data).hexdigest())
            verify_static(assets, profile)
            return pages, assets


def check_startup_files(original, seen):
    """Reproduce the offline CLI list independently of the dispatcher's checks."""
    with TemporaryDirectory() as folder:
        home = Path(folder).resolve()
        with server(original, home, record=True) as (web, port):
            for path in (HEALTH, *PAGES, LAB):
                page(port, path, seen)
        modules = web / "node_modules"
        files = set()
        for trace in (web / ".next").rglob("*.nft.json"):
            for rel in json.loads(trace.read_bytes())["files"]:
                item = (trace.parent / rel).resolve(strict=True)
                if item.is_relative_to(modules):
                    files.add(item.relative_to(modules).as_posix())
        actual = set((home / "resolved.txt").read_text().splitlines()) - files
        recipe = Path(__file__).resolve().parents[2] / "scripts/next-16.4.6.classroom.json"
        require(sorted(actual) == json.loads(recipe.read_bytes())["files"], "different Next CLI dependencies")
        return len(actual)


def compare(original, compact):
    for root in (original, compact):
        web = root / WEB
        require(web.resolve(strict=True) == web, "linked installation")
        require((web / "node_modules/client-only/index.js").is_file()
                and (web / "node_modules/client-only/package.json").is_file(), "missing runtime marker")
        compiled = web / "node_modules/next/dist/compiled"
        for item in EXCLUDED:
            directory = compiled / item
            require(directory.is_dir() if root == original else not os.path.lexists(directory),
                    "wrong compact profile")
    build = (original / WEB / ".next/BUILD_ID").read_bytes()
    require(build and build == (compact / WEB / ".next/BUILD_ID").read_bytes(), "different web builds")
    profile = STATIC_PROFILES.get(sha256(build).hexdigest())
    require(profile is not None, "unknown web build")
    seen = set()
    baseline = snapshot(original, seen, profile)
    require(snapshot(compact, seen, profile) == baseline, "web responses differ")
    pages, assets = baseline
    return dict(schema="autograde.mac-runtime-parity.v1", passed=True, synthetic=True, production_approved=False,
                release=profile[0], static_inventory_sha256=profile[2],
                page_count=len(pages) - 1, not_found_verified=True, static_files=len(assets),
                cli_files=check_startup_files(original, seen),
                normalized_responses_sha256=sha256(json.dumps(pages).encode()).hexdigest(),
                static_sha256=sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest(),
                temporary_copies_removed=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("original", "compact", "evidence"):
        cli.add_argument("--" + name, required=True, type=Path)
    opts = cli.parse_args()
    os.umask(0o077)
    try:
        roots = [p.resolve(strict=True) for p in (opts.original, opts.compact)]
        require(not roots[0].is_relative_to(roots[1]) and not roots[1].is_relative_to(roots[0]),
                "installations must be separate")
        target = opts.evidence.parent.resolve(strict=True) / opts.evidence.name
        require(target.suffix == ".json" and not os.path.lexists(target)
                and not any(target.is_relative_to(p) for p in roots), "choose a fresh external JSON file")
        result = compare(*roots)
        with target.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, sort_keys=True, indent=2)
            stream.write("\n")
    except (OSError, RuntimeError, subprocess.SubprocessError, http.client.HTTPException, ValueError) as exc:
        # No user paths, raw responses or process output in diagnostics.
        reason = str(exc) if isinstance(exc, ParityError) else "runtime or file check failed"
        sys.exit("Synthetic web parity failed: " + reason)
    print(f"Verified seven local routes, a missing page and {result['static_files']} static files.")


if __name__ == "__main__":
    main()
