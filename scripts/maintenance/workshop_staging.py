"""Retire only the four verified IDE copies used by historical lesson and seat rehearsals."""
from importlib.util import module_from_spec
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import institution_staging, retired_trial_copies


# Each rehearsal has its own pinned local manifest. The original file is selected explicitly:
# there are two different Mac archives at 0.5.34, with the same filename.
CHECKS = {
    "rehearsal-r8.1": ("mac-0.5.34", "41730314f2e5d8c307684b52b4ba9e17c70505b1cc76bee61863d4a3f2383765"),
    "seat-r8.3": ("linux-0.5.34", "fa427b232e9d1485a26e87043f658e2d373bb2806a321f7b9e2e372b47c5fcc4"),
    "teaching-r90": ("mac-0.5.34", "48729eee10e1c1e89efec005c111d032af99942aca9a5dd680ffaac86c146aa5"),
    "teaching-r95": ("teaching-r93", "c9206eda6846608496c3a09f7185cca4fde0c0d62cd6fa08b1f11a0e091c95cf"),
}


def _private(module):
    # Isolate target lists so the earlier tools and their receipts do not change.
    copy = module_from_spec(module.__spec__)
    module.__spec__.loader.exec_module(copy)
    return copy


def _protocol():
    worker = _private(retired_trial_copies)
    sources = worker.COPIES
    worker.COPIES = {}
    for key, (original, manifest) in CHECKS.items():
        parent = "linux-0.5.34" if key == "seat-r8.3" else "0.5.34"
        item = sources[original]
        target = str(Path(key, parent, Path(item.source).name))
        worker.COPIES[key] = item._replace(target=target, mode=0o644, evidence=manifest)
    worker.PRACTICE = set(CHECKS)
    worker.REBUILT = {"teaching-r95"}
    return worker


def _review():
    review = _private(institution_staging)
    review.CHECKS = CHECKS
    review._protocol = _protocol
    return review


def run(root, key, *, apply=False, restore=False):
    return _review().run(root, key, apply=apply, restore=restore)


if __name__ == "__main__":
    _review().main()
