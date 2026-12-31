"""Read-only comparison for Autograde abc69d6ee0b9. No site code, network, or database access.

Run as the installation owner with Python 3.12 -ISB. Optional stdin contains
one operator-provided deploy.py check result. It is not an attestation.
"""
import argparse
from contextlib import contextmanager
import fcntl
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile

RELEASE = "abc69d6ee0b9"
# deploy.release_id hashes the canonical JSON object, since _copy_snapshot
# reorders the export manifest. Pin the whole hash, not the release ID prefix.
MANIFESTS = {
    "standard": "df4d2dfbaa71114bf4d43cd6646f8b83e4c0f84b4c295a9ccb4849e4e2e6fe2f",
    "google": "ab44b24daeb59bc455968c04df881ee38f5fccba35ca7d37b30f443523808630",
}
MANIFEST = "source/.autograde-source-manifest.json"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
NEXT_MANIFEST = "ed29e68845a44d4cd30518dd0df0554fcf6f6ada99b81f4e8798d26dc6964f82"
ROUTES = ("api", "api_route", "instructor_login", "instructor_portal",
          "next", "student_bootstrap", "student_portal", "web")
LIMIT = 1 << 16
WEB_FILES = ("node_modules/next/dist/bin/next", ".next/BUILD_ID", ".next/server/app/page.js",
             ".next/server/app/student/page.js", ".next/server/app/healthz/route.js")
KNOWN_ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError)


def require(condition):
    if not condition:
        raise ValueError


def _object(raw):
    def unique(pairs):
        fields = dict(pairs)
        require(len(fields) == len(pairs))
        return fields

    def invalid(value):
        raise ValueError

    result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    require(type(result) is dict)
    return result


def _digest(table):
    return sha256(json.dumps(table, sort_keys=True).encode()).hexdigest()


@contextmanager
def _dir(base, name):
    """Walk only fixed or publisher-pinned relative components, without following links."""
    fd = os.dup(base)
    try:
        for part in name.split("/"):
            require(part and part not in (".", ".."))
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            require(os.fstat(fd).st_uid == os.getuid() and os.fstat(fd).st_dev == os.fstat(base).st_dev)
        yield fd
    finally:
        os.close(fd)


def _read(base, name, limit=LIMIT):
    parent, _, part = name.rpartition("/")
    if parent:
        with _dir(base, parent) as folder:
            return _read(folder, part, limit)
    before = os.stat(part, dir_fd=base, follow_symlinks=False)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_uid == os.getuid()
            and before.st_dev == os.fstat(base).st_dev and before.st_size <= limit)
    fd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=base)
    with os.fdopen(fd, "rb") as file:
        require(os.path.samestat(before, os.fstat(fd)))
        raw = file.read(before.st_size + 1)
        after = os.stat(part, dir_fd=base, follow_symlinks=False)
        require(os.path.samestat(before, after) and len(raw) == before.st_size == after.st_size
                and before.st_ctime_ns == after.st_ctime_ns)
        return raw


def _entries(fd, prefix="", depth=0):
    require(depth < 24)
    for item in os.listdir(fd):
        info = os.stat(item, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISDIR(info.st_mode):
            with _dir(fd, item) as child:
                yield from _entries(child, prefix + item + "/", depth + 1)
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            yield prefix + item


def _package(base, wheel):
    # Read the already-verified wheel from memory, never via the installed interpreter.
    with ZipFile(BytesIO(wheel)) as archive:
        expected = {name.removeprefix("autograde/"): sha256(archive.read(name)).digest()
                    for name in archive.namelist() if name.startswith("autograde/")}
    require("__init__.py" in expected)
    with _dir(base, ".venv/lib") as lib:
        versions = [v for v in os.listdir(lib) if re.fullmatch(r"python3\.\d+t?", v)]
        require(versions == ["python3.12"])
        with _dir(lib, "python3.12/site-packages/autograde") as package:
            seen = set()
            for name in _entries(package):
                match = re.fullmatch(r"(.*?/)?__pycache__/([^/]+)\.cpython-312(?:\.opt-[12])?\.pyc", name)
                if match:
                    require((match[1] or "") + match[2] + ".py" in expected)
                    continue
                require(name in expected and sha256(_read(package, name, 8 << 20)).digest() == expected[name])
                seen.add(name)
            require(seen == expected.keys())


def _web(base, manifest, expected):
    # Match deploy.web_runtime_digest's fixed outputs. Mutable Next caches are excluded.
    with _dir(base, "source/web") as web:
        files = {}
        require(sha256(_read(web, "node_modules/next/package.json", 128 << 10)).hexdigest() == NEXT_MANIFEST)
        with _dir(web, "node_modules/next/dist/compiled") as compiled:
            require(".autograde-semver-7.8.6" not in os.listdir(compiled))
            with _dir(compiled, "semver") as semver:
                require(set(os.listdir(semver)) == {"LICENSE", "index.js", "package.json"})
        for name in WEB_FILES:
            raw = _read(web, name, 64 << 20)
            require(raw.strip())
            files[name] = sha256(raw).hexdigest()
        for name in ("LICENSE", "index.js", "package.json"):
            key = "node_modules/next/dist/compiled/semver/" + name
            files[key] = sha256(_read(web, key, 1 << 20)).hexdigest()
            require(files[key] == manifest["scripts/deploy/web_vendor/semver/" + name])
        with _dir(web, ".next/static") as folder:
            kinds = set()
            for name in _entries(folder):
                suffix = Path(name).suffix
                if suffix in {".css", ".js"}:
                    raw = _read(folder, name, 64 << 20)
                    require(raw)
                    kinds.add(suffix)
                    files[".next/static/" + name] = sha256(raw).hexdigest()
            require(kinds == {".css", ".js"})
        require(_digest(files) == expected)


def _metadata(fd):
    with _dir(fd, "run") as runtime:
        require("upgrade.json" not in os.listdir(runtime))
    return _read(fd, "installation.json", 256 << 10), _read(fd, "deployment.json")


def _inspect(root, expected):
    stage = "path"
    try:
        require(root.is_absolute() and root.resolve(strict=True) == root and ".." not in root.parts)
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            require(info.st_uid == os.getuid() and not info.st_mode & 0o077)
            stage = "state"
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            before = _metadata(fd)
            state, profile = map(_object, before)
            require(state.get("status") == "installed" and state.get("for_restore", False) is False
                    and profile["schema"] == "autograde.deployment.v1" and profile["deployment"] == "institution"
                    and profile["platform"] in ("ubuntu", "macos") and profile["install_dir"] == str(root)
                    and profile["http_server"] == "uvicorn-asgi" and profile["instructor_assignment_languages"] == "python"
                    and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?", profile["installation_id"]))
            stage = "release"
            raw = _read(fd, MANIFEST, 128 << 10)
            manifest = _object(raw)
            pin = _digest(manifest)
            require(pin in MANIFESTS.values() and state["source_manifest"] == manifest
                    and state["release_id"] == profile["installation_id"] + "-" + pin[:16])
            stage = "edition"
            require(pin == MANIFESTS[expected])
            stage = "source"
            with _dir(fd, "source") as source:
                for name, digest in manifest.items():
                    data = _read(source, name, 16 << 20)
                    require(sha256(data).hexdigest() == digest)
                    if name == WHEEL:
                        wheel = data
            stage = "python"
            _package(fd, wheel)
            stage = "web"
            _web(fd, manifest, state["web_runtime_sha256"])
            stage = "changed"
            require(root.resolve(strict=True) == root and os.path.samestat(info, root.lstat())
                    and _metadata(fd) == before and _read(fd, MANIFEST, 128 << 10) == raw)
        finally:
            os.close(fd)
    except KNOWN_ERRORS:
        return stage
    return "verified"


def _routes(raw):
    require(type(raw) is bytes and len(raw) <= LIMIT)
    reply = _object(raw)
    require(set(reply) == {"ok", "result"} and type(reply["result"]) is dict)
    result = reply["result"]
    require(result["production_ready"] is False and not set(result).difference(
        {"internal", "https", "production_ready", "portal_asset_errors", "api_route_guidance"}))
    missing = {}
    for scope in ("internal", "https"):
        flags = result[scope]
        require(type(flags) is dict and set(flags) == set(ROUTES) and all(type(v) is bool for v in flags.values()))
        missing[scope] = [name for name in ROUTES if not flags[name]]
    passed = not any(missing.values())
    require(reply["ok"] is passed)
    if "api_route_guidance" in result:
        require(type(result["api_route_guidance"]) is str and any("api_route" in row for row in missing.values()))
    if "portal_asset_errors" in result:
        errors = result["portal_asset_errors"]
        require(type(errors) is dict and errors and not set(errors).difference(missing))
        for scope, messages in errors.items():
            require(type(messages) is dict and messages and all(
                k in ("instructor_portal", "student_portal") and k in missing[scope] and type(v) is str
                for k, v in messages.items()))
    return "passed" if passed else "failed", missing


def check(root: Path, expect: str, routes: bytes | None = None) -> dict:
    require(expect in MANIFESTS)
    stage = _inspect(root, expect)
    result = dict(ok=stage == "verified", release=RELEASE, edition=expect, installation=stage,
                  routes="not_checked", internal=None, https=None, production_approved=False)
    if result["ok"] and routes is not None:
        try:
            state, missing = _routes(routes)
        except KNOWN_ERRORS:
            result.update(ok=False, routes="invalid")
        else:
            result.update(missing, ok=state == "passed", routes=state)
    return result


class _Arguments(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Usage: python3.12 -ISB check_gradebook_site.py --root PATH --expect standard|google [--routes-stdin]\n")


def main():
    parser = _Arguments(allow_abbrev=False, description=__doc__)
    parser.add_argument("--root", required=True, action="append")
    parser.add_argument("--expect", required=True, choices=MANIFESTS, action="append")
    parser.add_argument("--routes-stdin", action="count", default=0)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and len(args.root) == len(args.expect) == 1 and args.routes_stdin <= 1):
        parser.error("Use Python 3.12 -ISB once per argument as the installation owner.")
    raw = sys.stdin.buffer.read(LIMIT + 1) if args.routes_stdin else None
    result = check(Path(args.root[0]), args.expect[0], raw)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
