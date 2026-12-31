"""Identify the reviewed deployment and guard against a concurrent program replacement."""
from contextlib import contextmanager
import csv
import fcntl
from hashlib import sha256
from io import StringIO
import json
import os
import re
import stat

from scripts.portal_setup.queue_db import Failure, require
from scripts.portal_update import classwork_release as releases

_MODULES = ("platform_bundle_worker", "platform_events", "platform_state", "grading_recovery")


def _private(info, folder=False):
    require(info.st_uid == os.geteuid() and not info.st_mode & 0o077
            and (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
            "installation")


def _read(path):
    _private(path.lstat())
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        _private(info)
        require(0 < info.st_size <= 2 << 20, "installation")
        data = stream.read(info.st_size + 1)
        last = path.lstat()
        require(os.path.samestat(info, last) and last.st_size == info.st_size == len(data)
                and last.st_ctime_ns == info.st_ctime_ns, "installation")
        return data


def _unique(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "installation")
    return fields


def _inspect(root, fd):
    require(root.resolve(strict=True) == root and os.path.samestat(os.fstat(fd), root.lstat()), "installation")
    for folder in ("run", "data", "source", "source/src", "source/src/autograde"):
        _private((root / folder).lstat(), folder=True)
    require(not os.path.lexists(root / "run/upgrade.json"), "busy")
    files = [_read(root / name) for name in ("installation.json", "deployment.json", "source/.autograde-source-manifest.json",
                                             "pilot.csv")]
    state, profile, manifest = [json.loads(body, object_pairs_hook=_unique) for body in files[:3]]
    require(all(type(obj) is dict for obj in (state, profile, manifest)), "installation")
    require(state["status"] == "installed" and state.get("for_restore", False) is False
            and profile["schema"] == "autograde.deployment.v1" and profile["deployment"] == "institution"
            and profile["platform"] in ("ubuntu", "macos") and profile["install_dir"] == str(root)
            and profile["http_server"] == "uvicorn-asgi" and profile["instructor_assignment_languages"] == "python"
            and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?", profile["installation_id"])
            and manifest == state["source_manifest"], "installation")
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    compact = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(compact in releases.RELEASES and state["release_id"] == profile["installation_id"] + "-" + digest[:16],
            "release")
    edition, revision = releases.RELEASES[compact]
    for module in _MODULES:
        name = "src/autograde/" + module + ".py"
        require(sha256(_read(root / "source" / name)).hexdigest() == manifest[name], "release")
    header, *rows = csv.reader(StringIO(files[-1].decode("utf-8-sig")), strict=True)
    require(header == ["key", "value"] and all(len(r) == 2 and r[0] == r[0].strip() for r in rows),
            "installation")
    values = _unique(rows)
    require(values["data_root"] == "data" and values["grading_runtime"] == "docker"
            and values["instructor_assignment_languages"] == "python" and values["http_server"] == profile["http_server"]
            and values["instructor_runner_image"] == profile["runner_image"], "installation")
    return (dict(edition=edition, release=releases.COMMITS[revision][:12], platform=profile["platform"]),
            tuple(sha256(body).digest() for body in files))


@contextmanager
def identify(root):
    try:
        require(root.is_absolute() and root.resolve(strict=True) == root, "installation")
        fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            _private(os.fstat(fd), folder=True)
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            before = _inspect(root, fd)
            yield before[0]
            require(_inspect(root, fd) == before, "changed")
        finally:
            os.close(fd)
    except BlockingIOError:
        raise Failure("busy") from None
    except (ValueError, OSError, csv.Error, KeyError, TypeError, RecursionError) as exc:
        raise Failure("installation") from exc
