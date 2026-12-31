"""Identify a live d833beb51633 Ubuntu installation without importing its code."""
import csv
import fcntl
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct

from scripts.portal_setup.queue_db import Failure


# deploy.release_id hashes the canonicalized manifest, not the indented file.
# A Google-capable package may be running with Google authentication disabled.
MANIFESTS = {
    "standard": "17251deeb2f8ea41705959cb732c64085f796caee11df932e44f524773dab3b9",
    "google": "7ca1c1bff0fa3a87cce2d77cac62b1225a0f18e32159df87c638468054d23341",
}


def _need(ok):
    if not ok:
        raise Failure("installation")


def _unique(pairs):
    value = dict(pairs)
    _need(len(value) == len(pairs))
    return value


def _object(raw):
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _need(type(result) is dict)
    return result


def _meta(path, kind, *, private=True):
    info = path.lstat()
    _need(kind(info.st_mode) and info.st_uid == os.geteuid()
          and not info.st_mode & (0o077 if private else 0o022)
          and (kind is stat.S_ISDIR or info.st_nlink == 1))
    return info


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read(path):
    before = _stamp(_meta(path, stat.S_ISREG))
    _need(0 < before[2] <= 1 << 20)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        _need(before == _stamp(os.fstat(stream.fileno())))
        data = stream.read(before[2] + 1)
        _need(len(data) == before[2] and before == _stamp(os.fstat(stream.fileno()))
              and before == _stamp(path.lstat()))
    return data


def _configuration(root):
    profile, record, raw = (_read(root / name) for name in ("deployment.json", "installation.json", "pilot.csv"))
    cfg, state = _object(profile), _object(record)
    _need(state["status"] == "installed" and not state.get("for_restore")
          and cfg["schema"] == "autograde.deployment.v1" and cfg["platform"] == "ubuntu"
          and cfg["deployment"] == "institution" and cfg["install_dir"] == str(root)
          and cfg["http_server"] == "uvicorn-asgi" and cfg["instructor_assignment_languages"] == "python"
          and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?", cfg["installation_id"])
          and type(cfg["worker_count"]) is int and 1 <= cfg["worker_count"] <= 16)
    manifest = state["source_manifest"]
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    _need(digest in MANIFESTS.values() and state["release_id"] == cfg["installation_id"] + "-" + digest[:16])
    source = root / "source"
    for folder in (source, source / "scripts", source / "scripts/deploy"):
        _meta(folder, stat.S_ISDIR, private=False)
    _need(_object(_read(source / ".autograde-source-manifest.json")) == manifest)
    for filename in ("deploy", "deployment_config", "installation_profile", "supervisor"):
        name = f"scripts/deploy/{filename}.py"
        _need(sha256(_read(source / name)).hexdigest() == manifest[name])
    header, *rows = csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True)
    _need(header == ["key", "value"] and all(len(row) == 2 and row[0] == row[0].strip() for row in rows))
    values = _unique(rows)
    expected = dict(data_root="data", grading_runtime="docker", http_server=cfg["http_server"],
                    instructor_assignment_languages="python", public_base_url=cfg["api_url"],
                    web_public_base_url=cfg["web_url"], instructor_runner_image=cfg["runner_image"],
                    bundle_worker_count=str(cfg["worker_count"]))
    _need(all(values.get(key) == value for key, value in expected.items()))
    for option in ("google_client_enabled", "instructor_rubric_web_enabled"):
        enabled = cfg.get(option, False)
        _need(type(enabled) is bool and values.get(option, "false") == str(enabled).lower())
    if cfg.get("google_client_enabled"):
        _need(digest == MANIFESTS["google"] and values.get("institution_id") == cfg["installation_id"])
    return tuple(sha256(body).digest() for body in (profile, record, raw))


def _running(run):
    address = run / "control.sock"
    lock = run / "supervisor.lock"
    try:
        current = _meta(lock, stat.S_ISREG)
        with os.fdopen(os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            _need(os.path.samestat(os.fstat(stream.fileno()), current))
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise Failure("stopped")
        before = _stamp(_meta(address, stat.S_ISSOCK))
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(3)
            client.connect(str(address))
            if hasattr(socket, "SO_PEERCRED"):
                peer = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
                _need(struct.unpack("3i", peer)[1] == os.geteuid())
            client.sendall(b"status\n")
            reply = client.recv(8193, socket.MSG_WAITALL)
        _need(len(reply) <= 8192 and before == _stamp(_meta(address, stat.S_ISSOCK))
              and os.path.samestat(current, _meta(lock, stat.S_ISREG)))
    except (FileNotFoundError, ConnectionRefusedError):
        raise Failure("stopped") from None
    row = _object(reply)
    pids = row["processes"]
    _need(row["running"] is True and row.get("stopping", False) is False
          and row["http_server"] == "uvicorn-asgi" and row["supports_stop_report"] is True
          and type(pids) is dict and pids.keys() == {"portal", "web"}
          and all(type(pid) is int and pid > 0 for pid in pids.values()) and pids["portal"] != pids["web"])
    return before, pids["portal"], pids["web"]


def identity(root: Path):
    """Return an opaque stamp to compare around each read. Never persist it in a report."""
    if not isinstance(root, Path) or not root.is_absolute() or ".." in root.parts:
        raise Failure("configuration")
    try:
        _need(os.getuid() == os.geteuid() != 0 and root.resolve(strict=True) == root)
        dirs = tuple(_meta(p, stat.S_ISDIR) for p in (root, root / "data", root / "run"))
        _need(not os.path.lexists(root / "run/upgrade.json"))
        return tuple((p.st_dev, p.st_ino) for p in dirs), _configuration(root), _running(root / "run")
    except (OSError, RuntimeError, KeyError, TypeError, ValueError, csv.Error):
        raise Failure("installation") from None
