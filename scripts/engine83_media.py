"""Use the original offline grader from an issued R10.49.62 Ubuntu classroom."""
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import mkdtemp
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from scripts.delivery_signature.verify import _regular, _stamp, _unique


_HOST = "unix:///run/autograde-grader/docker.sock"
_SERVERS = {
    "Autograde-Classroom-R10.49.62-google-ubuntu-amd64.zip":
        (165773750, "b76b5c685bfa39d84e6c4330835a9077aec7d17568d7ac85de5da69bea300f0c"),
    "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip":
        (163070329, "2773dc999b097cd1d772f9394329ad42101d6d956f84088cad321b2d7fbae275"),
    "Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip":
        (164690124, "ef1dc5274065126ff646f5c6991dfbea32f0bb3e386115cad5f683ff05912778"),
    "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip":
        (161986835, "4ea00aac7a791d70898020cf25368607ba4444f3c439cc371b8a9cc845c86da8"),
}
_GRADERS = {
    "amd64": "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
    "arm64": "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
}
_IMAGES = {
    "amd64": "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab",
    "arm64": "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6",
}


class MediaError(ValueError):
    """Only public error codes cross the boundary to the launcher."""


def image(cpu: str) -> str:
    if not isinstance(cpu, str) or cpu not in _IMAGES:
        raise MediaError("media")
    digest = _IMAGES[cpu]
    return f"docker.io/library/autograde-kit-python-312-{digest[:16]}@sha256:{digest}"


def _grader(server, cpu):
    """Check the complete ZIP before parsing it. Never extract a member by path."""
    try:
        if not server.name.endswith(f"-ubuntu-{cpu}.zip"):
            raise MediaError("media")
        expected, digest = _SERVERS[server.name]
        with _regular(server) as (source, size):
            if size != expected or file_digest(source, "sha256").hexdigest() != digest:
                raise MediaError("media")
            source.seek(0)
            with ZipFile(source) as bundle:
                item = bundle.getinfo(f"grader/Autograde-Python-Grader-linux-{cpu}.pyz")
                if (item.compress_type != ZIP_STORED or not 0 < item.file_size <= 64 << 20
                        or not stat.S_ISREG(item.external_attr >> 16)):
                    raise MediaError("media")
                data = bundle.read(item)
                if sha256(data).hexdigest() != _GRADERS[cpu]:
                    raise MediaError("media")
        return data
    except (OSError, AttributeError, ValueError, KeyError, BadZipFile, EOFError, RuntimeError):
        raise MediaError("media") from None


@contextmanager
def _staged(server, cpu):
    # /tmp is a symlink to /private/tmp on the development Mac. On Ubuntu
    # require the physical system directory, irrespective of TMPDIR.
    root = Path("/private/tmp" if sys.platform == "darwin" else "/tmp")
    meta = root.lstat()
    if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0 or not meta.st_mode & stat.S_ISVTX):
        raise MediaError("storage")
    folder = Path(mkdtemp(prefix="autograde-engine-", dir=root))
    original = folder.lstat()
    if (not stat.S_ISDIR(original.st_mode) or original.st_uid != os.geteuid()
            or stat.S_IMODE(original.st_mode) != 0o700):
        raise MediaError("storage")
    tool = folder / "grader.pyz"
    created = None
    try:
        with os.fdopen(os.open(tool, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as out:
            created = os.fstat(out.fileno())
            out.write(_grader(server, cpu))
            out.flush()
            created = os.fstat(out.fileno())
        yield tool, _stamp(created)
    finally:
        # Remove only the file we created. Never recurse into a replaced tree.
        if not os.path.samestat(original, folder.lstat()):
            raise MediaError("storage")
        if created is not None:
            if not os.path.samestat(created, tool.lstat()):
                raise MediaError("storage")
            tool.unlink()
        folder.rmdir()


def _invoke(tool, stamp, cpu, env, mode):
    with _regular(tool) as (stream, _):
        if _stamp(os.fstat(stream.fileno())) != stamp:
            raise MediaError("storage")
        result = subprocess.run(
            [sys.executable, "-ISB", str(tool), mode, "--json"], cwd=tool.parent, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=480,
        )
    if result.stderr or not 0 < len(result.stdout) <= 4096:
        raise MediaError("grader")
    row = json.loads(result.stdout.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(row, dict):
        raise MediaError("grader")
    if (result.returncode == 1 and row.get("ok") is False and set(row) == {"ok", "error", "message"}
            and isinstance(row["message"], str) and row["message"].strip()):
        code = row["error"]
        if code == "missing" and mode == "--check":
            return "missing"
        if code in ("identity", "docker", "store", "load", "probe", "platform", "storage", "engine"):
            raise MediaError(code)
    if (result.returncode or row.get("ok") is not True or row.get("arch") != cpu
            or row.get("production_approved") is not False):
        raise MediaError("grader")
    status = row.get("status")
    if mode == "--verify-only":
        if status == "verified" and len(row) == 4:
            return status
    elif len(row) == 6 and row.get("runner_image") == image(cpu) and row.get("probe") == "ok":
        if status == "reused" or (mode == "--install" and status == "installed"):
            return status
    raise MediaError("grader")


def prepare(server: Path, cpu: str, env: dict) -> str:
    """Check an isolated engine and install only on an explicit absence."""
    image(cpu)
    if (not env.get("PATH") or env.get("DOCKER_HOST") != _HOST
            or any(key in env for key in ("DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"))):
        raise MediaError("engine")
    try:
        with _staged(server, cpu) as (tool, stamp):
            child = dict(env, TMPDIR=str(tool.parent))
            _invoke(tool, stamp, cpu, child, "--verify-only")
            if _invoke(tool, stamp, cpu, child, "--check") == "reused":
                return "present"
            status = _invoke(tool, stamp, cpu, child, "--install")
            if _invoke(tool, stamp, cpu, child, "--check") != "reused":
                raise MediaError("grader")
            return "installed" if status == "installed" else "present"
    except MediaError:
        raise
    except OSError:
        raise MediaError("storage") from None
    except (ValueError, TypeError, RecursionError, subprocess.SubprocessError):
        raise MediaError("grader") from None
