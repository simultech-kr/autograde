"""Independent validation of the update-only .62 release on an Ubuntu .61 base."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import first_class_verify as gate
from accounts import checked
from scripts.portal_update import receipt_release as current
from scripts.qa_files import _read, _require


ROOT = Path(__file__).resolve().parents[3]
PRIOR = current.previous
INPUTS = {
    "update": "b29ba3d28a25e45fa9f7f8c5fc0e45a402f9094236f186a6c05ea290648bded1",
    "capacity40": "fc18acbeceded40ffc6fb4c126148aa3358302353a95390572688302df36b081",
}
TOOLS = {
    "classroom": "f09de7e4004d1fa306a8b13a2355e1d6816f2e7ec35657cc79f7dfc8f6df40f4",
    "maintain": "28d14c5f4b3b0ba3ab1553e6ded835c889d8f8e3e392b9ab7cb5fa7343080ae0",
}


def inventory62(media, mode, original):
    """The old installer supplies the offline dependencies. Never pretend to have a .62 installer."""
    _require(mode in INPUTS, "Unexpected .62 trial")
    load = mode == "capacity40"
    base_mode = "capacity40" if load else "install"
    baseline = sha256()
    extra = ["scripts/portal_update/receipt_release.py"]
    for name, raw in original(media, base_mode, 61):
        baseline.update(f"{sha256(raw).hexdigest()}  {name}\n".encode("ascii"))
        if name == "fast_update_trial":
            if load:
                raw = raw.replace(b"refresh_capacity.py", b"receipt_vm_pressure.py")
                raw = raw.replace(b"--release 61 --students", b"--students")
            else:
                raw = raw.replace(b"check_ubuntu_ide_release.py", b"receipt_vm_update.py")
                raw = raw.replace(b'"$exercise" install --media', b'"$exercise" update --media')
        if name not in ("tests/isolated/refresh_capacity.py", "tests/isolated/ide_vm_install.py",
                        "tests/isolated/check_ubuntu_ide_release.py"):
            yield name, raw
    _require(baseline.hexdigest() == gate.input_pin(61, base_mode), "Review the .61 guest fixture")
    modules = ("receipt_vm_pressure",) if load else ("receipt_installed_files", "receipt_vm_update")
    for name in extra + [f"tests/isolated/{module}.py" for module in modules]:
        yield name, _read(ROOT / name, 64 << 10)
    archive = Path(current.UPDATE).stem + "/" + current.UPDATE
    yield "media/" + archive, checked(media / archive, current.DELIVERIES[current.UPDATE], 24 << 20)


def expected(edition):
    """Reuse the stable user workflow, but require both installed readers and the exact updater."""
    result = gate.expected(edition, "update", 61)
    del result["operator_status"]  # No .62 operations kit has been issued.
    result.update(gate.base._upgrade(edition, False, TOOLS, {}, {}, PRIOR, current))
    result.update(cache_release=PRIOR.VERSION, update_sha256=current.DELIVERIES[current.UPDATE],
                  offline_sha256=gate.base._compact(PRIOR)[f"Autograde-Compact-{edition}-ubuntu-arm64.zip"],
                  interruption_recovery=True, missing_css_recovery=True, update_only=True, operator_status_tested=False,
                  submission_diagnostics=dict(admin_visible=True, empty_counters_hidden=True))
    starts = []
    for spec in (PRIOR, PRIOR, current, PRIOR):
        starts.append(dict(gate.startup(PRIOR), release=spec.VERSION, wheel_sha256=spec.WHEEL,
                           receipt_recovery_enabled=spec is current, server_modules_checked=5, student_modules_checked=2))
    result["account_checks"]["starts"] = starts
    result["restore_readers"] = [
        dict(reader=spec.VERSION, submission_receipts=count, learning_checkpoints=2, ide_extension_releases=1,
             ide_extensions_published=1, checkpoint_history_compared=True, extension_history_compared=True)
        for spec, count in ((PRIOR, 2), (current, 2), (current, 2), (current, 3), (PRIOR, 3), (PRIOR, 3))
    ]
    return result


def validate_load(data, edition, rules):
    _require(data.pop("update_sha256") == current.DELIVERIES[current.UPDATE]
             and data.pop("archive_sha256") == current.ARCHIVES[edition], "Unrecognized load test program")
    # Only the cache comes from the prior ZIP. No .62 setup tool or stand-alone page is exercised.
    name = f"Autograde-Server-{PRIOR.VERSION}-{edition}-ubuntu-arm64.zip"
    old = gate.expected(edition, "install", 61)
    spec = SimpleNamespace(VERSION=current.VERSION, WHEEL=current.WHEEL, SETUP_PIN=None,
                           DELIVERIES={name.replace(PRIOR.VERSION, current.VERSION): PRIOR.DELIVERIES[name]})
    rules.validate_installation(data, spec, "ubuntu-arm64", dict(old, page_sha256=None))
