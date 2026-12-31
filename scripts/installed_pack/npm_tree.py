"""Fingerprint package payloads independently of npm metadata or file times."""
from hashlib import sha256
import json
import os
import stat

from scripts.installation_review import web

MAX_BYTES = 768 << 20
MAX_FILE = 192 << 20
MAX_FILES = 32000
REPLACED = "dist/compiled/semver/"


def require(condition):
    if not condition:
        raise ValueError("Invalid npm package contents")


def fingerprint(files):
    require("package.json" in files)
    return sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _regular(directory, name, remaining):
    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and 0 <= info.st_size <= min(MAX_FILE, remaining))
    digest = sha256()
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory), "rb") as stream:
        require(web._stamp(info) == web._stamp(os.fstat(stream.fileno())))
        left = info.st_size
        while left:
            block = stream.read(min(left, 256 << 10))
            require(block)
            digest.update(block)
            left -= len(block)
        require(not stream.read(1) and web._stamp(info) == web._stamp(os.fstat(stream.fileno())) ==
                web._stamp(os.stat(name, dir_fd=directory, follow_symlinks=False)))
    return digest.hexdigest(), info.st_size


def _payload(fd, capacity):
    files = {}

    def walk(parent, prefix, level):
        require(level <= 32)
        with os.scandir(parent) as children:
            for item in children:
                capacity[0] -= 1
                path = prefix + item.name
                require(capacity[0] >= 0 and len(path) <= 1024)
                if item.is_dir(follow_symlinks=False):
                    if level == 0 and item.name == "node_modules":
                        # Nested packages have their own locked paths and are scanned separately.
                        continue
                    with web._child(parent, item.name) as child:
                        walk(child, path + "/", level + 1)
                else:
                    files[path], size = _regular(parent, item.name, capacity[1])
                    capacity[1] -= size

    walk(fd, "", 0)
    return fingerprint(files), files["package.json"]


def verify(root, rows, pins):
    """Rows and paths are derived only from the release lockfile and the reviewed target profile."""
    from contextlib import ExitStack

    capacity = [MAX_FILES, MAX_BYTES]
    with web._root(root) as base:
        for row in rows:
            if row["status"] == "unexpected":
                continue
            path = row["path"]
            if path not in pins:
                require(row["optional"])
                if row["status"] != "optional_absent":
                    row["status"] = "foreign"
                continue
            if row["status"] == "optional_absent":
                # Fallbacks present in the offline cache can be omitted on a native host.
                if row["name"] not in {"@img/sharp-wasm32", "@emnapi/runtime"}:
                    row["status"] = "missing"
                continue
            if row["status"] != "present":
                continue
            with ExitStack() as stack:
                fd = base
                for part in path.split("/"):
                    require(part not in ("", ".", ".."))
                    fd = stack.enter_context(web._child(fd, part))
                observed, metadata = _payload(fd, capacity)
            if observed != pins[path] or metadata != row["manifest_sha256"]:
                row["status"] = "mismatch"
