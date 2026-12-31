"""Compare a packaged Next CLI with the full app, using a throwaway loopback copy.

This exercises server-side HTTP only. The dynamic module list supplements static
file tracing, it is not an exhaustive dependencies or redistribution check.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from urllib.parse import unquote, urlsplit

PRELOAD = r"""
const fs = require('node:fs'), path = require('node:path'), net = require('node:net');
const relativeRoot = path.join(process.cwd(), 'node_modules') + path.sep;
const paths = new Set();
function record(p) {
  if (typeof p !== 'string') return;
  const file = path.resolve(p);
  if (file.startsWith(relativeRoot)) paths.add(file.slice(relativeRoot.length));
}
// The CLI probes paths via require.resolve without necessarily loading them.
const Module = require('node:module');
const resolveFilename = Module._resolveFilename;
Module._resolveFilename = function (...args) {
  const resolved = resolveFilename.apply(this,args);
  if (path.isAbsolute(resolved)) record(resolved);
  return resolved;
};
const original = fs.readFileSync;
fs.readFileSync = function (p,...args) {
  const result=original.call(this,p,...args);
  record(p);
  return result;
};
const asyncRead = fs.promises.readFile;
fs.promises.readFile = async function (p,...args) {
  const result=await asyncRead.call(this,p,...args);
  record(p);
  return result;
};
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function(...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const target = first && typeof first === 'object' ? first.host : args[1];
  if (target !== '127.0.0.1') throw Error("non-loopback socket blocked by fixture");
  return connect.apply(this, args);
};
process.on('exit', () => {
  Object.keys(require.cache).forEach(record);
  fs.writeFileSync(process.env.TRACE_FILE, JSON.stringify([...paths]));
});
"""


def request(port: int, path: str):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        client.request("GET", path)
        response = client.getresponse()
        body = response.read()
        result = {"status": response.status, "type": response.getheader("Content-Type", "").split(";")[0]}
        if response.getheader("Set-Cookie"):
            raise ValueError("Unexpected session cookie")
        location = response.getheader("Location")
        if location:
            parsed = urlsplit(location)
            if parsed.netloc and parsed.netloc != f"127.0.0.1:{port}":
                raise ValueError("External redirect")
            result["redirect"] = parsed.path
        return result, body
    finally:
        client.close()


def probe(port: int, web: Path, proc: subprocess.Popen):
    for _ in range(150):
        if proc.poll() is not None:
            raise RuntimeError("Next start failed")
        try:
            health, data = request(port, "/app/healthz")
            if health["status"] != 200 or not json.loads(data)["ok"]:
                raise ValueError("healthz")
            break
        except ConnectionRefusedError:
            time.sleep(.1)
    else:
        raise TimeoutError("waiting for healthz")

    routes = {}
    manifest = json.loads((web / ".next/app-path-routes-manifest.json").read_bytes())
    paths = {"/app" + p.rstrip("/") for p in manifest.values() if not p.startswith("/_")}
    required = {"/app", "/app/student", "/app/preview", "/app/preview/portal",
                "/app/classroom", "/app/healthz", "/app/python-lab/frame"}
    if not required <= paths:
        raise ValueError("Missing public route")
    for path in sorted(paths):
        result, body = request(port, path)
        if result["status"] != 200 or not body:
            raise ValueError((path, result))
        routes[path] = result
        slash, _ = request(port, path + "/")
        if slash["status"] != 308 or slash.get("redirect") != path:
            raise ValueError((path + "/", slash))
        routes[path + "/"] = slash

    # Python APIs must not be served by Next. No redirects are followed.
    for path in ("/student/api/bootstrap", "/instructor/api/v1/bootstrap", "/app/no-such-page",
                 "/app/student/api/bootstrap", "/app/instructor/api/v1/bootstrap"):
        result, _ = request(port, path)
        if result["status"] != 404:
            raise ValueError((path, result))
        routes[path] = result
        slash, _ = request(port, path + "/")
        if slash["status"] != 308 or slash.get("redirect") != path:
            raise ValueError((path + "/", slash))
        routes[path + "/"] = slash

    static = web / ".next/static"
    count = 0
    for item in sorted(static.rglob("*")):
        if item.is_file() and item.suffix in (".js", ".css"):
            url = "/app/_next/static/" + item.relative_to(static).as_posix()
            result, body = request(port, url)
            if result["status"] != 200 or body != item.read_bytes():
                raise ValueError(("asset", result))
            count += 1
    if not count:
        raise ValueError("No client assets")
    return routes, count


def trace(source: Path, node: Path):
    with tempfile.TemporaryDirectory(prefix="next-compact-") as directory:
        root = Path(directory).resolve()
        web = root / "web"
        # Copy the installed bits, excluding unrelated data, env files and secrets.
        for name in ("node_modules", ".next"):
            shutil.copytree(source / name, web / name, ignore=shutil.ignore_patterns(".env*"))
        for name in ("next.config.mjs", "next.config.ts", "package.json", "package-lock.json", "tsconfig.json"):
            if (source / name).is_file():
                shutil.copyfile(source / name, web / name)
        runner = root / "node"
        shutil.copy2(node, runner)
        (root / "record.cjs").write_text(PRELOAD)
        cache = root / "record.json"
        coverage = root / "coverage"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(HOME=str(root), PATH=f"{root}:/usr/bin:/bin", TMPDIR=str(root),
                   NODE_ENV="production", NEXT_TELEMETRY_DISABLED="1", TRACE_FILE=str(cache),
                   NODE_V8_COVERAGE=str(coverage))
        with (root / "log.txt").open("wb") as log:
            proc = subprocess.Popen([runner, "--require", root / "record.cjs", "node_modules/next/dist/bin/next",
                                     "start", "-H", "127.0.0.1", "-p", str(port)], cwd=web, env=env,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            try:
                routes, assets = probe(port, web, proc)
            finally:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGTERM)
                    try:
                        proc.wait(timeout=12)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
                        raise
        if not cache.is_file() or not coverage.is_dir():
            raise RuntimeError("Incomplete runtime trace")
        modules = set(json.loads(cache.read_bytes()))
        for report in coverage.glob("*.json"):
            for item in json.loads(report.read_bytes()).get("result", []):
                url = urlsplit(item["url"])
                if url.scheme == "file":
                    path = Path(unquote(url.path))
                    if path.is_relative_to(web / "node_modules"):
                        modules.add(path.relative_to(web / "node_modules").as_posix())
        if "next/dist/bin/next" not in modules:
            raise ValueError("CLI was not traced")
        for path in modules:
            check = web / "node_modules" / path
            if not check.resolve().is_relative_to(web / "node_modules") or not check.is_file():
                raise ValueError("Path outside runtime")
        return {"modules": sorted(modules), "routes": routes, "static_assets": assets,
                "node_sha256": hashlib.sha256(runner.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--web", type=Path, help="Override web tree for a candidate")
    parser.add_argument("--compare", type=Path, help="Compare against previous CLI report")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    resources = args.app.resolve() / "Contents/Resources"
    source = args.web or resources / "Room/Autograde-Institution-Python/source/web"
    result = trace(source.resolve(), resources / "Engine/Python/packages/playwright/driver/node")
    if args.compare:
        baseline = json.loads(args.compare.read_bytes())
        if result != baseline:
            raise ValueError("Runtime routes, modules, Node distribution or asset count changed")
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, sort_keys=True, indent=2, ensure_ascii=False)
        output.write("\n")
    print(f"Next CLI OK: {len(result['modules'])} files, {len(result['routes'])} routes, "
          f"{result['static_assets']} static assets")


if __name__ == "__main__":
    main()
