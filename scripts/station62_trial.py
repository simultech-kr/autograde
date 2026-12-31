"""Ubuntu-only .62 child. Install solely from the checked members of one new Classroom ZIP."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLASSROOMS = None
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated"), str(ROOT / "src")]

from scripts.station61_trial import (
    ERRORS, Parser, Stop, arguments, engine, host_check, need, paths, stage, tools,
)


def inputs(media, work, number, edition, target):
    from scripts.portal_update import receipt_install as release
    need(number == 62 and edition in ("google", "standard")
         and target in ("ubuntu-amd64", "ubuntu-arm64"), "media")
    server = media / "server"
    return SimpleNamespace(kits=server, release=number, edition=edition, page=None,
                           tool=server / "Autograde-Setup.pyz", sha256=release.SETUP_PIN,
                           operations=server / "Autograde-Operate.pyz", operations_sha256=release.OPERATIONS_PIN)


def media(opts):
    from scripts.delivery_signature.verify import _regular
    from scripts.portal_update import receipt_install as release
    with stage("media"):
        checked = inputs(opts.media, opts.work, 62, opts.edition, opts.target)
        checksum_file = ROOT / "docs/testing/assets/compact62/SHA256SUMS"
        with _regular(checksum_file) as (stream, size):
            need(0 < size <= 4096 and file_digest(stream, "sha256").hexdigest() == release.SUMS_PIN, "media")
            stream.seek(0)
            pins = {name: pin for pin, name in (line.split() for line in stream.read().decode().splitlines())}
        compact = f"Autograde-Compact-{opts.edition}-{opts.target}.zip"
        for path, pin, limit in (
            (checked.kits / compact, pins[compact], 160 << 20),
            (checked.tool, checked.sha256, 8 << 20),
            (checked.operations, checked.operations_sha256, 8 << 20),
            (opts.media / "Autograde-Continuity.pyz", "16ba9357d8772f6f8c4da5cafab05aec7ac6d3389e04856fc83e9b7ac3040849", 1 << 20),
        ):
            with _regular(path) as (stream, size):
                need(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin, "media")


def exercise(opts):
    with stage("qa"):
        import ide_vm_install
        from check_mac_field_release import account
        from scripts.portal_update import receipt_install as release

    with stage("paths"):
        opts.work.mkdir(mode=0o700)
    try:
        with patch.multiple(account, inputs=inputs, current=release):
            report = ide_vm_install.run(opts, opts.work)
    except Exception:
        installation = opts.work / "install"
        if any(os.path.lexists(installation / p) for p in ("offline", "detached")):
            raise Stop("restore") from None
        raise Stop("trial" if (installation / "s/deployment.json").is_file() else "install") from None
    with stage("receipt"):
        need(report["ok"] is True and report["release"] == release.VERSION and report["target"] == opts.target
             and report["edition"] == opts.edition and report["restored"] is True
             and report["synthetic"] is True and report["production_approved"] is False, "receipt")
        report["classroom"] = CLASSROOMS[opts.edition]
        raw = (json.dumps(report, sort_keys=True, allow_nan=False) + "\n").encode()
        need(len(raw) < 64000, "receipt")
        with opts.output.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())


def execute(opts):
    need(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
         and os.getuid() == os.geteuid() != 0, "python")
    host_check(opts.target)
    paths(opts)
    media(opts)
    with stage("qa"):
        from importlib import import_module
        for name in ("cryptography", "defusedxml", "google.auth", "h11", "openpyxl", "pyjevsim",
                     "pytest", "python_multipart", "requests", "uvicorn", "ide_vm_install"):
            import_module(name)
        from institution_guard import exclusive_rehearsal
    env = tools()
    with stage("ports"), exclusive_rehearsal():
        engine(opts.target, env)
        if opts.preflight:
            return "ready"
        exercise(opts)
        engine(opts.target, env)
    return "passed"


if __name__ == "__main__":
    os.umask(0o077)
    response = os.dup(1)
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    try:
        result = dict(ok=True, code=execute(arguments(sys.argv[1:])))
    except Stop as exc:
        code = exc.args[0] if exc.args and exc.args[0] in ERRORS else "internal"
        result = dict(ok=False, code=code)
    except KeyboardInterrupt:
        result = dict(ok=False, code="interrupted")
    except BaseException:
        result = dict(ok=False, code="internal")
    os.write(response, json.dumps(result, separators=(",", ":")).encode() + b"\n")
    os.close(response)
    raise SystemExit(0 if result["ok"] else 1)
