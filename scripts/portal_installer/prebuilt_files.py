"""Portable portal files for a trusted, externally pinned Ubuntu Next.js build.

An uncompressed, canonical manifest followed by contiguous file bodies. No links,
permissions, offsets or extraction instructions come from the input. The caller
must authenticate the complete payload before treating its contents as code.
"""
from base64 import b64decode, b64encode
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat

_MAGIC = b"AG-NEXT-1\n"
_MAX = 64 << 20
_HEADER = 512 << 10
_FILE = 16 << 20
_COUNT = 2048
_SKIP = {"cache", "types", "diagnostics"}
_PREVIEW = "server/preview-props.json"
_PRERENDER = "prerender-manifest.json"
_ACTIONS = "server/server-reference-manifest.json"
_EDGE = "server/server-reference-manifest.js"
_PREFIX = "self.__RSC_SERVER_MANIFEST="
_ENV = "process.env.NEXT_SERVER_ACTIONS_ENCRYPTION_KEY"
_KEYS = {"previewModeId": 32, "previewModeSigningKey": 64, "previewModeEncryptionKey": 64}
_MARKS = {key: "__AUTOGRADE_PER_INSTALL_" + key + "__" for key in (*_KEYS, "encryptionKey")}
_REQUIRED = {_PREVIEW, _PRERENDER, _ACTIONS, _EDGE, "BUILD_ID", "required-server-files.json",
             "build-manifest.json", "routes-manifest.json", "server/app/page.js",
             "server/app/healthz/route.js", "server/app/student/page.js", "server/app/classroom/page.js"}


def _check(condition):
    if not condition:
        raise ValueError("포털 사전 빌드의 파일, 버전, 경로와 지문을 확인하세요.")


def _encode(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()


def _unique(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs))
    return result


def _json(data):
    try:
        return json.loads(data, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError("포털 사전 빌드의 JSON 형식을 확인하세요.") from None


def _metadata(data):
    _check(type(data) is dict and 0 < len(data) <= 64 and
           all(type(k) is str and type(v) is str and 0 < len(k) <= 128 and len(v) <= 4096
               for k, v in data.items()))


def _name(name):
    _check(type(name) is str and len(name) <= 480)
    parts = name.split("/")
    _check(len(parts) <= 16 and all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,191}", p)
                                    and not p.endswith(".") for p in parts))
    _check((len(parts) == 1 and not name.startswith("trace") and
            (name == "BUILD_ID" or name.endswith((".js", ".json")))) or
           (len(parts) > 1 and parts[0] in ("server", "static") and
            name.endswith((".js", ".css", ".json", ".rsc", ".html", ".meta", ".body", ".txt",
                           ".woff", ".woff2", ".svg", ".ico", ".png"))))
    return parts


def _validate(files):
    _check(_REQUIRED <= files.keys() and 0 < len(files) <= _COUNT)
    _check(re.fullmatch(rb"[A-Za-z0-9_-]{1,128}", files["BUILD_ID"]))
    for suffix in (".css", ".js"):
        _check(any(p.startswith("static/") and p.endswith(suffix) for p in files))
    seen = {}
    for name, data in files.items():
        parts = _name(name)
        for i in range(1, len(parts) + 1):
            path = "/".join(parts[:i])
            kind = (path, i == len(parts))
            _check(seen.setdefault(path.lower(), kind) == kind)
        _check(0 < len(data) <= _FILE)
        _check(not any(marker in data for marker in (b"/Users/", b"/private/var/folders/",
                                                    b"/home/", b"/tmp/", b"/var/tmp/")))


def _key_locations(files, normalized):
    preview = _json(files[_PREVIEW])
    prerender = _json(files[_PRERENDER])
    actions = _json(files[_ACTIONS])
    js = files[_EDGE]
    _check(js.startswith(_PREFIX.encode()))
    body = _json(js[len(_PREFIX):])
    _check(isinstance(body, str))
    edge = _json(body)
    _check(type(preview) is dict and preview.keys() == _KEYS.keys()
           and type(prerender) is dict and prerender.get("preview") == preview)
    for entry in (actions, edge):
        _check(type(entry) is dict and entry.keys() == {"node", "edge", "encryptionKey"}
               and entry["node"] == {} and entry["edge"] == {} and type(entry["encryptionKey"]) is str)
    values = {**preview, "encryptionKey": actions["encryptionKey"]}
    if normalized:
        _check(values == _MARKS)
    else:
        for k, n in _KEYS.items():
            _check(type(values[k]) is str and re.fullmatch("[0-9a-f]{%d}" % n, values[k]))
        key = values["encryptionKey"]
        _check(len(key) == 44 and len(b64decode(key, validate=True)) == 32)
    _check(edge["encryptionKey"] in (_ENV, values["encryptionKey"]))
    paths = {k: {_PREVIEW, _PRERENDER} for k in _KEYS}
    paths["encryptionKey"] = {_ACTIONS} if edge["encryptionKey"] == _ENV else {_ACTIONS, _EDGE}
    for key, value in values.items():
        for path, data in files.items():
            _check(data.count(value.encode()) == int(path in paths[key]))
    return values, paths


def _replace_keys(files, normalized):
    # This release has no server actions. Never publish the builder's preview
    # credentials, nor reuse them (or the same credentials) across installations.
    old, paths = _key_locations(files, normalized)
    fresh = ({**{k: secrets.token_hex(n // 2) for k, n in _KEYS.items()},
              "encryptionKey": b64encode(secrets.token_bytes(32)).decode()} if normalized else _MARKS)
    for k, names in paths.items():
        for name in names:
            files[name] = files[name].replace(old[k].encode(), fresh[k].encode())
    _key_locations(files, not normalized)


@contextmanager
def _directory(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
        _check(os.path.samestat(os.fstat(fd), os.stat(name, dir_fd=parent, follow_symlinks=False)))
    finally:
        os.close(fd)


def _web(web):
    _check(isinstance(web, Path) and web.is_absolute() and web.resolve(strict=True) == web)
    return _directory(None, web)


def _collect(parent, prefix, root, files, used):
    _check(len(prefix) < 16)
    for name in os.listdir(parent):
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
        folder = stat.S_ISDIR(info.st_mode)
        _check(folder or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1))
        if not prefix and (name in _SKIP or name.startswith("trace")):
            continue
        if folder:
            with _directory(parent, name) as sub:
                _check(os.path.samestat(info, os.fstat(sub)))
                used = _collect(sub, prefix + (name,), root, files, used)
            continue
        rel = "/".join((*prefix, name))
        _name(rel)
        used += info.st_size
        _check(len(files) < _COUNT and used <= _MAX and 0 < info.st_size <= _FILE)
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent), "rb") as stream:
            actual = os.fstat(stream.fileno())
            _check(os.path.samestat(actual, info) and actual.st_nlink == 1)
            data = stream.read(info.st_size + 1)
            after = os.fstat(stream.fileno())
            _check(len(data) == info.st_size and after.st_ctime_ns == info.st_ctime_ns)
        if root in data:
            # Webpack uses absolute RSC module IDs. Change both halves of each
            # reference together. Public assets are content-addressed.
            _check(not rel.startswith("static/") and rel.endswith((".js", ".json")))
            data = data.replace(root, b"/autograde/web")
        files[rel] = data
    return used


def pack(web: Path, metadata: dict) -> bytes:
    """Pack a finished build in its original web directory, with no machine-specific keys."""
    _metadata(metadata)
    files = {}
    with _web(web) as folder, _directory(folder, ".next") as source:
        _collect(source, (), os.fsencode(web), files, 0)
    _validate(files)
    _replace_keys(files, False)
    entries = [[name, len(data), sha256(data).hexdigest()] for name, data in sorted(files.items())]
    header = _encode({"metadata": metadata, "files": entries})
    _check(len(header) <= _HEADER and len(_MAGIC) + 4 + len(header) + sum(x[1] for x in entries) <= _MAX)
    return b"".join([_MAGIC, len(header).to_bytes(4), header, *(files[x[0]] for x in entries)])


def _parse(payload, expected):
    _metadata(expected)
    _check(type(payload) is bytes and len(payload) <= _MAX and payload.startswith(_MAGIC))
    start = len(_MAGIC) + 4
    length = int.from_bytes(payload[len(_MAGIC):start])
    _check(0 < length <= _HEADER and start + length < len(payload))
    raw = payload[start:start + length]
    header = _json(raw)
    _check(type(header) is dict and header.keys() == {"metadata", "files"} and header["metadata"] == expected
           and _encode(header) == raw and type(header["files"]) is list and len(header["files"]) <= _COUNT)
    cursor = start + length
    files = {}
    previous = ""
    for row in header["files"]:
        _check(type(row) is list and len(row) == 3)
        name, size, digest = row
        _name(name)
        _check(name > previous and type(size) is int and 0 < size <= _FILE and cursor + size <= len(payload))
        data = payload[cursor:cursor + size]
        _check(sha256(data).hexdigest() == digest)
        previous, files[name] = name, data
        cursor += size
    _check(cursor == len(payload))
    _validate(files)
    _key_locations(files, True)
    return files


def inspect(payload: bytes, expected: dict) -> dict:
    """Return hashes relative to .next, before installation-specific key generation."""
    return {name: sha256(data).hexdigest() for name, data in _parse(payload, expected).items()}


def _write(parent, parts, data):
    name = parts[0]
    if len(parts) > 1:
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
        with _directory(parent, name) as child:
            _write(child, parts[1:], data)
        return
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    with os.fdopen(fd, "wb") as stream:
        _check(stream.write(data) == len(data))
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent), "rb") as stream:
        info = os.fstat(stream.fileno())
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == len(data)
               and sha256(stream.read(len(data) + 1)).digest() == sha256(data).digest())


def unpack(payload: bytes, expected: dict, web: Path) -> None:
    """Materialize only a new .next. A failed write cannot publish BUILD_ID."""
    files = _parse(payload, expected)
    _replace_keys(files, True)
    with _web(web) as parent:
        os.mkdir(".next", mode=0o700, dir_fd=parent)
        with _directory(parent, ".next") as root:
            build_id = files.pop("BUILD_ID")
            for name, data in files.items():
                _write(root, name.split("/"), data)
            _write(root, ["BUILD_ID"], build_id)
