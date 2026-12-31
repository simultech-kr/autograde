"""Additional .63 x86 VM run. Keep the initial input set and both product releases immutable."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.qa_files import _read, _require

loader = spec_from_file_location("_trace_base", HERE / "lookup_amd64.py")
base = module_from_spec(loader)
loader.loader.exec_module(base)
ORIGINAL = dict(base.PINS)
PINS = {
    "standard": "0117dd3d0c6d6b052ad415a4aca27f9e45799fe9ead5b5ea35b6d67da429f410",
    "google": "f01585292b0b21c7512a0e0314c85f965d78013b5dc954fb0fd878fd1673814f",
}


def scope(blob):
    marker = "        child = subprocess.run([sys.executable, \"-ISB\", kit / \"classroom.py\", action,"
    trace = """        from receipt_amd64_probe import observe
        import functools
        invoke = functools.partial(observe, subprocess.run, root=root) if action == "apply" and not reject else subprocess.run
        child = invoke([sys.executable, "-ISB", kit / "classroom.py", action,"""
    _require(blob.count(marker.encode()) == 1, "Review the original test command")
    body = blob.replace(marker.encode(), trace.encode())
    compile(body, "check_fast_classroom_upgrade.py", "exec")
    return body


def inventory(media, edition):
    original = {}
    for name, blob in base.inventory(media, edition):
        original[name] = sha256(blob).hexdigest()
        if name.endswith("/check_fast_classroom_upgrade.py"):
            blob = scope(blob)
        elif name.endswith("/receipt_amd64_probe.py"):
            blob += b"\n" + _read(HERE / "fresh_amd64_diagnostics.py", 4096)
            blob += b"\n" + _read(HERE / "lookup_apply_probe.py", 8192)
            compile(blob, name, "exec")
        yield name, blob
    _require(sha256(base.run.sums(original)).hexdigest() == ORIGINAL[edition], "Base guest files changed")


def main():
    base.PINS = base.verifier.PINS = base.transport.PINS = PINS
    base.transport.inventory = inventory
    base.main()


if __name__ == "__main__":
    os.umask(0o077)
    main()
