"""Independently pin Ubuntu .62 → .63 → .62 tests and assert actual receipt lookup outcomes."""
from hashlib import sha256
from pathlib import Path

import first_class_verify as gate
import receipt_verify as baseline
from accounts import checked
from scripts import build_classroom62
from scripts.portal_update import lookup_release as current, receipt_install as prior
from scripts.qa_files import _read, _require

ROOT = Path(__file__).resolve().parents[3]
INPUT_PIN = "be450b76117ae9f7de46eff75d1378545bcec2b71a5907024e55cba5cf3d3494"
TOOLS = {
    "classroom": "b9d1df283c151c7703f51056d15fe7695da74b7b3037c02478034d12c1626541",
    "maintain": "d2b1c1fe260ee2302c92b277cdce730f0baf61c005ab159f98fc05deac9beeb1",
}


def guest(bootstrap):
    """The older disposable guest took its QA imports from a nested server kit."""
    changes = [
        (b'base=Autograde-Server-R10.49.61', b'base=Autograde-Compact-R10.49.62'),
        (b'unzip -p "media/$base/$base-standard-ubuntu-arm64.zip" Autograde-Compact-standard-ubuntu-arm64.zip > qa.zip',
         b'qa="media/$base/Autograde-Compact-standard-ubuntu-arm64.zip"'),
        (b'unzip -p qa.zip server.tar.gz', b'unzip -p "$qa" server.tar.gz'),
        (b'receipt_vm_update.py', b'lookup_vm_update.py'),
    ]
    for before, after in changes:
        _require(bootstrap.count(before) == 1, "Review the Ubuntu bootstrap")
        bootstrap = bootstrap.replace(before, after)
    return bootstrap


def inventory63(media, mode, original):
    _require(mode == "update", "The .63 VM accepts only the issued update")
    reference = sha256()
    for name, raw in original(media, "update", 62):
        reference.update(f"{sha256(raw).hexdigest()}  {name}\n".encode("ascii"))
        if name.startswith("media/") or name == "docs/testing/assets/compact61/SHA256SUMS":
            continue
        yield name, guest(raw) if name == "fast_update_trial" else raw
    _require(reference.hexdigest() == baseline.INPUTS["update"], "Review the .62 guest inventory")
    index = "docs/testing/assets/compact62/SHA256SUMS"
    listing = checked(ROOT / index, prior.SUMS_PIN, 4096)
    yield index, listing
    folder = "media/Autograde-Compact-" + prior.VERSION + "/"
    yield folder + "SHA256SUMS", listing
    for edition in gate.run.EDITION:
        name = f"Autograde-Compact-{edition}-ubuntu-arm64.zip"
        raw = build_classroom62.server_files(media, "ubuntu-arm64", edition)[name]
        _require(sha256(raw).hexdigest() == gate.base._compact(prior)[name], "Unexpected .62 server")
        yield folder + name, raw
    for name in ("scripts/portal_update/receipt_install.py", "scripts/portal_update/lookup_release.py",
                 "tests/isolated/lookup_vm_update.py"):
        yield name, _read(ROOT / name, 64 << 10)
    path = Path(current.UPDATE).stem + "/" + current.UPDATE
    yield "media/" + path, checked(media / path, current.DELIVERIES[current.UPDATE], 24 << 20)


def expected(edition):
    # Start from the complete prior contract, keeping MFA, authorization, exports and IDE history checks.
    result = baseline.expected(edition)
    result.update(gate.base._upgrade(edition, False, TOOLS, {}, {}, prior, current))
    result.update(cache_release=prior.VERSION, update_sha256=current.DELIVERIES[current.UPDATE],
                  offline_sha256=gate.base._compact(prior)[f"Autograde-Compact-{edition}-ubuntu-arm64.zip"],
                  interruption_recovery=True, missing_css_recovery=True)
    result["account_checks"]["starts"] = [
        dict(gate.startup(prior), release=spec.VERSION, wheel_sha256=spec.WHEEL, receipt_recovery_enabled=True,
             server_modules_checked=5, student_modules_checked=2, lookup_enabled=spec is current, lookup_modules_checked=4)
        for spec in (prior, prior, current, prior)
    ]
    readers = (prior, current, current, current, prior, prior)
    for record, reader in zip(result["restore_readers"], readers, strict=True):
        record["reader"] = reader.VERSION
    result["receipt_lookup"] = dict(confirmed=3, distinct_ide_uploads=2, missing_key_empty=True,
                                    unsupported_before_and_after=True, older_and_latest_distinguished=True,
                                    history_unchanged=True, rollback_original_ids_preserved=True)
    return result
