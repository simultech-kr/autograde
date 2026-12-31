"""Verify the raw Ubuntu receipts against the offline .55 pair, including account history."""
from hashlib import sha256
import json
import re

from practice import run
from scripts.delivery_signature.verify import _unique
from scripts.portal_update import account_release as current, fit_release as prior
from scripts.qa_files import _read, _require

fit = run.station.fit
base = fit.base
# Pin the exact offline inputs including QA scripts, independent of guest checks.
INPUTS = {
    "install": "6c12fc5dc31acff5ac080c151a4bfdc1b2ae79c298f50b54024cac295b107631",
    "update": "b45f886264dbc64213776dfe3430ae7a18ddf533242575e3c7bfcd94b3614969",
}
DEPLOY = {
    "R10.49.54": "208d5f1379116e2e7a620312c2636ad3d0e71730b2a3d71fd729ae23cc95956f",
    "R10.49.55": "4f616245aae07e7772bc79092f5ae5cb22b739549f3d73006d3790d40c790225",
}
TOOLS = {
    "classroom": "39f00a2407706fbde5feb6bbe66e6321a2bc27749e702ee0940e5644479b2d78",
    "maintain": "ab2828ff24c474003f6bd42f918e11501a0af358d38bae39af505cbab53e5042",
}


def startup(spec):
    split = spec is current
    return dict(release=spec.VERSION, deploy_sha256=DEPLOY[spec.VERSION], wheel_sha256=spec.WHEEL,
                installed_sources_matched=True,
                cookie=dict(path="/instructor/login" if split else "/", split=split,
                            strict=True, secure=True, http_only=True))


def expected(edition, mode):
    upgrade = mode == "update"
    stops = 4 if upgrade else 2
    kits = base._compact(current)
    if upgrade:
        name = f"Autograde-Compact-{edition}-ubuntu-arm64.zip"
        previous = base._compact(prior)[name]
        before = dict(release=prior.VERSION, kit_sha256=previous, operations_sha256=prior.OPERATIONS_PIN,
                      code="ready", routes_per_scope=8)
        after = dict(release=current.VERSION, kit_sha256=kits[name], operations_sha256=current.OPERATIONS_PIN,
                     code="ready", routes_per_scope=8, rejected_kit_sha256=previous, rejected_code="integrity")
        result = base._upgrade(edition, False, TOOLS, {}, {}, prior, current)
        result.update(cache_release=prior.VERSION, update_sha256=current.DELIVERIES[current.UPDATE],
                      offline_sha256=previous, interruption_recovery=True, missing_css_recovery=True,
                      operator_status=dict(upgraded=after, rolled_back=before))
        starts = (prior, prior, current, prior)
    else:
        result = base._fresh(edition, False, kits, {}, current)
        # .55 has two more checked files than .54 in each compact inventory.
        result.update(checked_files={"standard": 13813, "google": 14181}[edition])
        starts = (current, current)
    accounts = dict(starts=[startup(spec) for spec in starts], faculty_history_denied=403,
                    admin=dict(grant_from_backup=True, local_time_verified=True))
    endpoints = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                               "student_bootstrap", "student_portal", "web"), True)
    result.update(ok=True, synthetic=True, edition=edition, platform="linux", loopback=True, docker=True,
                  admin_readiness_checked=True, external_google_account_tested=False, production_approved=False,
                  previous_best=100, elapsed_seconds=base._elapsed, clean_stops=stops, account_checks=accounts,
                  routes=[dict(https=endpoints, internal=endpoints)] * stops,
                  navigation=fit._navigation(False, upgrade))
    return result


def collect(home, mode, listing):
    _require(sha256(listing).hexdigest() == INPUTS[mode] and
             _read(home / "staged.sha256", 16384) == listing, "VM inputs changed")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode("utf-8").splitlines()
    _require(any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in lines)
             and any(line.startswith("Linux ") and line.endswith(" aarch64") for line in lines)
             and "v26.15.1" in lines and any(line.startswith("Python 3.12.") for line in lines)
             and "VZ OK" in lines and lines[-1] == "STOP" and "HALT" not in lines
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Check offline guest, service cleanup and VM shutdown")
    disk = _read(home / "report.raw", run.DISK_SIZE)
    _require(len(disk) == run.DISK_SIZE and re.fullmatch(rb"\d{10}", disk[:10]), "Result disk")
    events = [path + ": OK" for path in base._sums(listing)]
    result = {}
    previous = 10
    for offset, edition in enumerate(run.EDITION, 1):
        position = offset << 20
        payload = disk[position:position + run.PAYLOAD_LIMIT].rstrip(b"\0")
        _require(not any(disk[previous:position]) and 0 < len(payload) < run.PAYLOAD_LIMIT, "Receipt slot")
        previous = position + len(payload)
        name = edition + ".json"
        events.extend(["START " + edition, sha256(payload).hexdigest() + "  " + name, "CLEAN " + edition])
        base._exact(json.loads(payload, object_pairs_hook=_unique), expected(edition, mode), name)
        result[name] = payload
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    _require(not any(disk[previous:]) and events == [
        line for line in lines if line in events or line.startswith(("START ", "CLEAN ", "[VM] trial result "))
        or line.endswith((": OK", "  standard.json", "  google.json"))
    ], "Guest checksum, edition order or stop")
    summary = dict(ok=True, mode=mode, release=current.VERSION, target="ubuntu-arm64", synthetic=True,
                   virtual_machine=True, browser_tested=False, production_approved=False,
                   external_google_account_tested=False, interruption_recovery_tested=mode == "update",
                   inputs_sha256=sha256(listing).hexdigest(), guest_log_sha256=sha256(log).hexdigest(),
                   receipts={key: sha256(value).hexdigest() for key, value in result.items()})
    result["verified.json"] = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode()
    return result


def verify(home, mode, listing, recheck):
    result = collect(home, mode, listing)
    for name, raw in result.items():
        if recheck:
            _require(_read(home / name, run.PAYLOAD_LIMIT) == raw, name + " differs from VM")
        else:
            with (home / name).open("xb") as stream:
                stream.write(raw)
    print(f"Verified both Ubuntu ARM64 {mode} receipts in {home}")
